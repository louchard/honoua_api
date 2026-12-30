"""043 isolated PostgreSQL/HTTP qualification with synthetic analytics events."""
from __future__ import annotations

import atexit
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pgserver
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine, text
from sqlalchemy.orm import Session

import invite033
from app.routers import tracking_accounts as accounts
from app.routers import tracking_mvp


ROOT = Path(__file__).resolve().parent
os.environ["TRACKING_ANALYTICS_PEPPER"] = secrets.token_urlsafe(48)


def postgres():
    binpath = Path(pgserver.__file__).parent / "pginstall/bin"
    root = Path(tempfile.mkdtemp())
    atexit.register(shutil.rmtree, root)
    password = secrets.token_hex(24)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    subprocess.run(
        [
            binpath / "initdb",
            "-D",
            root / "db",
            "-U",
            "qa",
            "-A",
            "scram-sha-256",
            "--pwfile=/dev/stdin",
            "--locale=C",
            "-E",
            "UTF8",
        ],
        input=(password + "\n").encode(),
        check=True,
        stdout=subprocess.DEVNULL,
    )
    ctl = [binpath / "pg_ctl", "-D", root / "db"]
    subprocess.run(
        ctl
        + [
            "-l",
            root / "log",
            "-o",
            f"-h 127.0.0.1 -p {port} -c unix_socket_directories=''",
            "start",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    atexit.register(subprocess.run, ctl + ["stop", "-m", "fast"], stdout=subprocess.DEVNULL)
    setup = create_engine(
        URL.create("postgresql+psycopg2", "qa", password, "127.0.0.1", port, "postgres"),
        hide_parameters=True,
    )
    with setup.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("CREATE DATABASE honoua_tracking_mvp_postgres"))
    setup.dispose()
    return create_engine(
        setup.url.set(database="honoua_tracking_mvp_postgres"), hide_parameters=True
    )


engine = postgres()
atexit.register(engine.dispose)
accounts.Base.metadata.create_all(engine)
with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
    conn.exec_driver_sql((ROOT / "migration030.sql").read_text()[6:-9])
    conn.exec_driver_sql((ROOT / "migration033.sql").read_text())
    conn.exec_driver_sql((ROOT / "migration039.sql").read_text())
    conn.exec_driver_sql((ROOT / "migration043.sql").read_text())


def db():
    with Session(engine, autoflush=False) as session:
        yield session


api = FastAPI()
api.include_router(accounts.router)
api.include_router(tracking_mvp.router)
api.dependency_overrides[accounts.get_accounts_db] = db
api.dependency_overrides[tracking_mvp.get_tracking_db] = db
client = TestClient(api)
BASE = "/tracking/admin/analytics"
COUNTS = Counter()
passed = []


def call(method, path, body=None, headers=None, status=200, **params):
    response = client.request(
        method, path, headers=headers or {}, json=body, params=params or None
    )
    assert response.status_code == status, (
        method,
        path,
        status,
        response.status_code,
        response.text[:300],
    )
    COUNTS[response.status_code] += 1
    return response


def issue_accounts():
    with Session(engine) as session, session.begin():
        store, store_password = accounts.provision(session, "store", "Magasin A")
        director, director_password = accounts.provision(
            session, "director_jn", "Directeur JN", store=store
        )
        other_store, _ = accounts.provision(session, "store", "Magasin B")
        other_director, other_password = accounts.provision(
            session, "director_jn", "Directeur JN B", store=other_store
        )
        credentials = [
            (store.id, store_password),
            (director.id, director_password),
            (other_director.id, other_password),
        ]
    def login(account, password):
        response = call(
            "POST",
            "/tracking/phase1/sessions",
            {"account_id": account, "password": password},
            status=201,
        )
        return {"Authorization": "Bearer " + response.json()["token"]}
    return [login(account, password) for account, password in credentials]


store_auth, director_auth, other_director_auth = issue_accounts()

event_base = {
    "client_session": "session-a-opaque-0123456789",
    "client_visitor": "visitor-a-opaque-0123456789",
    "client_event_id": "evt-00000001",
    "event_type": "session_start",
    "page": "/",
    "source": "linkedin",
    "device": "desktop",
    "browser": "Firefox",
    "journey": "shopping",
}
recorded = call("POST", BASE + "/events", event_base, headers=store_auth, status=201).json()
session_id = recorded["session_id"]
assert len(session_id) == 64 and event_base["client_session"] not in recorded.values()
duplicate = call("POST", BASE + "/events", event_base, headers=store_auth, status=200).json()
assert duplicate["status"] == "duplicate" and duplicate["event_id"] == recorded["event_id"]
changed = dict(event_base, page="/autre")
call("POST", BASE + "/events", changed, headers=store_auth, status=409)
call("POST", BASE + "/events", dict(event_base, role="director_jn"), headers=store_auth, status=422)
call("POST", BASE + "/events", dict(event_base, client_session="short"), status=422)
call("POST", BASE + "/events", dict(event_base, page="https://example.test/?secret=1"), status=422)
call("POST", BASE + "/events", dict(event_base, data={"ip_address": "127.0.0.1"}), status=422)
call(
    "POST",
    BASE + "/events",
    dict(event_base, client_event_id="evt-00000002", event_type="product_view", data={"product_ref": "SKU-FAKE"}),
    headers=store_auth,
    status=201,
)
sequence = [
    ("page_view", "/catalog"),
    ("navigation", "/catalog", "/product"),
    ("product_search", "/search"),
    ("product_view", "/product"),
    ("qr_scan", "/scan"),
    ("cart_add", "/cart"),
    ("guidance_start", "/guide"),
    ("error", "/guide"),
    ("abandonment", "/guide"),
    ("session_end", "/guide"),
]
for index, event_type in enumerate(sequence, 3):
    body = dict(
        event_base,
        client_event_id=f"evt-{index:08d}",
        event_type=event_type[0],
        page=event_type[1],
        from_screen=event_type[1] if len(event_type) > 2 else None,
        to_screen=event_type[2] if len(event_type) > 2 else None,
        data={"error_code": "route_timeout"} if event_type[0] == "error" else {},
    )
    call("POST", BASE + "/events", body, headers=store_auth, status=201)
second = dict(event_base, client_session="session-b-opaque-0123456789", client_visitor="visitor-b-opaque-0123456789", client_event_id="evt-b-0000001", event_type="page_view", source="qr_store", device="mobile", journey="scan")
call("POST", BASE + "/events", second, headers=store_auth, status=201)
other = dict(event_base, client_session="session-c-opaque-0123456789", client_visitor="visitor-c-opaque-0123456789", client_event_id="evt-c-0000001", event_type="page_view", source="direct", journey="other")
call("POST", BASE + "/events", other, headers=other_director_auth, status=201)

summary = call("GET", BASE + "/summary", headers=director_auth, period="day").json()
assert summary["state"] == "data"
assert summary["data"]["visitors_unique"] == 2
assert summary["data"]["scans_qr"] == 1
assert summary["data"]["origins"][0]["source"] == "linkedin"
assert call("GET", BASE + "/summary", headers=director_auth, source="qr_store").json()["data"]["visits"] == 1
assert call("GET", BASE + "/summary", headers=director_auth, device="mobile").json()["data"]["visits"] == 1
assert call("GET", BASE + "/summary", headers=director_auth, actor_role="store").json()["data"]["sessions"] == 2
assert call("GET", BASE + "/summary", headers=director_auth, period="week").json()["state"] == "data"
assert call("GET", BASE + "/summary", headers=director_auth, period="month").json()["state"] == "data"
empty = call("GET", BASE + "/summary", headers=director_auth, date_from="2099-01-01T00:00:00Z", date_to="2099-01-02T00:00:00Z").json()
assert empty["state"] == "empty" and empty["data"]["visits"] == 0
sessions = call("GET", BASE + "/sessions", headers=director_auth).json()
assert sessions["state"] == "data" and len(sessions["data"]["sessions"]) == 2
detail = call("GET", BASE + "/sessions/" + session_id, headers=director_auth).json()
assert len(detail["events"]) == 12 and detail["events"][0]["event_type"] == "session_start"
assert call("GET", BASE + "/sessions/" + "0" * 64, headers=director_auth, status=404)
errors = call("GET", BASE + "/errors-abandons", headers=director_auth).json()
assert errors["total"] == 2 and {item["event_type"] for item in errors["data"]["items"]} == {"error", "abandonment"}
csv_response = call("GET", BASE + "/export", headers=director_auth, format="csv")
assert csv_response.headers["content-type"].startswith("text/csv") and "session_id" in csv_response.text
xlsx_response = call("GET", BASE + "/export", headers=director_auth, format="xlsx")
assert xlsx_response.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument")
with ZipFile(__import__("io").BytesIO(xlsx_response.content)) as archive:
    assert "xl/worksheets/sheet1.xml" in archive.namelist()

for path in [BASE + "/summary", BASE + "/sessions", BASE + "/errors-abandons", BASE + "/export"]:
    call("GET", path, headers=store_auth, status=403)
call("GET", BASE + "/summary", status=401)
call("GET", BASE + "/sessions/" + session_id, headers=other_director_auth, status=404)
with Session(engine) as session:
    assert session.scalar(text("SELECT count(*) FROM tracking_analytics_043.events")) == 14
    raw = session.execute(text("SELECT session_key,visitor_key,data::text FROM tracking_analytics_043.events")).all()
    assert all(event_base["client_session"] not in str(row) and "127.0.0.1" not in str(row) for row in raw)
passed.extend([
    "ingestion pseudonymisée et rejeu idempotent",
    "agrégations période/source/appareil/rôle/parcours",
    "détail session, erreurs, abandons, CSV et Excel",
    "Directeur JN uniquement et isolation entre organisations",
    "état vide et absence d’adresse IP ou secret",
])

with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
    conn.exec_driver_sql((ROOT / "rollback043.sql").read_text())
    assert conn.execute(text("SELECT to_regnamespace('tracking_analytics_043')")).scalar() is None
    assert conn.execute(text("SELECT to_regnamespace('tracking_analytics_043_archive')")).scalar() is not None
    conn.exec_driver_sql((ROOT / "migration043.sql").read_text())
    assert conn.execute(text("SELECT count(*) FROM tracking_analytics_043.events")).scalar() == 14
passed.append("rollback 043 puis réactivation sans perte")

print("PostgreSQL 16.2 | HTTP", sum(COUNTS.values()), dict(sorted(COUNTS.items())))
print("PASS", len(passed), "groupes")
for index, label in enumerate(passed, 1):
    print(f"PASS {index:02} {label}")
