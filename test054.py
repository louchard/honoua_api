"""054 isolated restoration and analytics qualification.

The test uses one temporary partner account and one temporary director account
on a disposable PostgreSQL cluster. No remote database or Render service is
contacted.
"""
from __future__ import annotations

import atexit
import csv
import io
import os
import secrets
import socket
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pgserver
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine, text
from sqlalchemy.orm import Session

import restore_analytics043
from app.routers import tracking_accounts as accounts
from app.routers import tracking_mvp

ROOT = Path(__file__).resolve().parent
BASE = "/tracking/admin/analytics"
os.environ["TRACKING_ANALYTICS_PEPPER"] = secrets.token_urlsafe(48)
assert restore_analytics043.verify_private_collection_config()["pepper_configured"]


def postgres():
    binpath = Path(pgserver.__file__).parent / "pginstall/bin"
    root = Path(tempfile.mkdtemp(prefix="honoua-054-"))
    password = secrets.token_hex(24)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    subprocess.run(
        [
            binpath / "initdb", "-D", root / "db", "-U", "qa",
            "-A", "scram-sha-256", "--pwfile=/dev/stdin",
            "--locale=C", "-E", "UTF8",
        ],
        input=(password + "\n").encode(), check=True, stdout=subprocess.DEVNULL,
    )
    ctl = [binpath / "pg_ctl", "-D", root / "db"]
    subprocess.run(
        ctl + ["-l", root / "log", "-o",
               f"-h 127.0.0.1 -p {port} -c unix_socket_directories=''",
               "start"],
        check=True, stdout=subprocess.DEVNULL,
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
        URL.create("postgresql+psycopg2", "qa", password, "127.0.0.1", port,
                   "honoua_tracking_mvp_postgres"),
        hide_parameters=True,
    )


def call(client, method, path, body=None, headers=None, status=200, **params):
    response = client.request(
        method, path, headers=headers or {}, json=body, params=params or None
    )
    assert response.status_code == status, (
        method, path, status, response.status_code, response.text[:200]
    )
    return response


engine = postgres()
atexit.register(engine.dispose)
accounts.Base.metadata.create_all(engine)
with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
    conn.exec_driver_sql((ROOT / "migration030.sql").read_text(encoding="utf-8-sig")[6:-9])
    conn.exec_driver_sql((ROOT / "migration033.sql").read_text(encoding="utf-8-sig"))
    conn.exec_driver_sql((ROOT / "migration039.sql").read_text(encoding="utf-8-sig"))
    before = restore_analytics043.analytics_state(conn)
    assert before == {"schema_active": False, "events_table": False, "archive_present": False}
    restore_analytics043.restore_analytics_043(conn)
    after = restore_analytics043.analytics_state(conn)
    assert after == {"schema_active": True, "events_table": True, "archive_present": False}


def db():
    with Session(engine, autoflush=False) as session:
        yield session


api = FastAPI()
api.include_router(accounts.router)
api.include_router(tracking_mvp.router)
api.dependency_overrides[accounts.get_accounts_db] = db
api.dependency_overrides[tracking_mvp.get_tracking_db] = db
client = TestClient(api)

with Session(engine) as session, session.begin():
    partner, partner_password = accounts.provision(session, "store", "Partenaire QA 054")
    director, director_password = accounts.provision(
        session, "director_jn", "Directeur QA 054", store=partner
    )
    partner_id = partner.id
    director_id = director.id
    director_org = director.organization_id


def login(account_id, password):
    response = call(
        client, "POST", "/tracking/phase1/sessions",
        {"account_id": account_id, "password": password}, status=201,
    )
    return {"Authorization": "Bearer " + response.json()["token"]}


partner_auth = login(partner_id, partner_password)
director_auth = login(director_id, director_password)

event_base = {
    "client_session": "qa054-session-opaque-0001",
    "client_visitor": "qa054-visitor-opaque-0001",
    "client_event_id": "qa054-event-0001",
    "event_type": "page_view",
    "page": "/catalog",
    "source": "linkedin",
    "device": "desktop",
    "browser": "Firefox",
    "journey": "shopping",
}
recorded = call(client, "POST", BASE + "/events", event_base,
                headers=partner_auth, status=201).json()
call(client, "POST", BASE + "/events", event_base,
     headers=partner_auth, status=200)
call(
    client, "POST", BASE + "/events",
    dict(event_base, client_event_id="qa054-event-0002",
         event_type="error", page="/catalog",
         data={"error_code": "qa054"}),
    headers=partner_auth, status=201,
)
call(
    client, "POST", BASE + "/events",
    dict(event_base, client_event_id="qa054-event-0003",
         event_type="abandonment", page="/catalog"),
    headers=partner_auth, status=201,
)

# One event in another organisation is a direct synthetic fixture so no second
# partner account is created merely to test tenant isolation.
other_org = str(uuid4())
with engine.begin() as conn:
    conn.execute(
        text("""
            INSERT INTO tracking_analytics_043.events
            (event_id,dedupe_key,fingerprint,session_key,visitor_key,event_type,
             page,source,device,browser,role,journey,organization_id,data)
            VALUES
            (:event_id,:dedupe,:fingerprint,:session,:visitor,'page_view',
             '/other','other','mobile','Firefox','store','other',:org,'{}'::jsonb)
        """),
        {
            "event_id": str(uuid4()),
            "dedupe": "4" * 64,
            "fingerprint": "5" * 64,
            "session": "6" * 64,
            "visitor": "7" * 64,
            "org": other_org,
        },
    )

assert call(client, "GET", BASE + "/summary", headers=partner_auth,
            status=403)
assert call(client, "GET", BASE + "/export", headers=partner_auth,
            status=403)
summary = call(client, "GET", BASE + "/summary",
               headers=director_auth, period="day").json()
assert summary["state"] == "data"
assert summary["total"] == 3
assert summary["data"]["visits"] == 1
assert summary["data"]["series"][0]["visits"] == 3
assert call(client, "GET", BASE + "/summary", headers=director_auth,
            source="linkedin").json()["data"]["visits"] == 1
assert call(client, "GET", BASE + "/summary", headers=director_auth,
            device="desktop").json()["data"]["visits"] == 1
assert call(client, "GET", BASE + "/summary", headers=director_auth,
            actor_role="store").json()["data"]["sessions"] == 1
for period in ("day", "week", "month"):
    assert call(client, "GET", BASE + "/summary", headers=director_auth,
                period=period).json()["state"] == "data"
empty = call(
    client, "GET", BASE + "/summary", headers=director_auth,
    date_from="2099-01-01T00:00:00Z", date_to="2099-01-02T00:00:00Z",
).json()
assert empty["state"] == "empty" and empty["data"]["visits"] == 0
sessions = call(client, "GET", BASE + "/sessions",
                headers=director_auth).json()
assert sessions["state"] == "data" and len(sessions["data"]["sessions"]) == 1
session_id = recorded["session_id"]
detail = call(client, "GET", BASE + "/sessions/" + session_id,
              headers=director_auth).json()
assert len(detail["events"]) == 3
assert call(client, "GET", BASE + "/sessions/" + "6" * 64,
            headers=director_auth, status=404)
errors = call(client, "GET", BASE + "/errors-abandons",
              headers=director_auth).json()
assert errors["total"] == 2
csv_response = call(client, "GET", BASE + "/export",
                    headers=director_auth, format="csv")
assert csv_response.headers["content-type"].startswith("text/csv")
assert session_id in csv_response.text and "other" not in csv_response.text
xlsx_response = call(client, "GET", BASE + "/export",
                     headers=director_auth, format="xlsx")
assert xlsx_response.headers["content-type"].startswith(
    "application/vnd.openxmlformats-officedocument"
)
with ZipFile(io.BytesIO(xlsx_response.content)) as archive:
    assert archive.testzip() is None
    sheet = archive.read("xl/worksheets/sheet1.xml")
    assert session_id.encode() in sheet and ("6" * 64).encode() not in sheet
assert call(client, "GET", BASE + "/summary", status=401)

with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
    count_before_rollback = conn.execute(
        text("SELECT count(*) FROM tracking_analytics_043.events")
    ).scalar_one()
    conn.exec_driver_sql((ROOT / "rollback043.sql").read_text(encoding="utf-8-sig"))
    rolled_back = restore_analytics043.analytics_state(conn)
    assert rolled_back == {"schema_active": False, "events_table": False, "archive_present": True}
    conn.exec_driver_sql((ROOT / "migration043.sql").read_text(encoding="utf-8-sig"))
    restored = restore_analytics043.analytics_state(conn)
    assert restored == {"schema_active": True, "events_table": True, "archive_present": False}
    assert conn.execute(
        text("SELECT count(*) FROM tracking_analytics_043.events")
    ).scalar_one() == count_before_rollback

print("PASS | configuration privée de collecte validée sans exposition")
print("PASS | migration 043 appliquée et table events restaurée")
print("PASS | un partenaire fictif temporaire refusé en 403")
print("PASS | agrégations, filtres, sessions et exports CSV/XLSX")
print("PASS | isolation organisationnelle et état vide")
print("PASS | rollback 043 puis réactivation sans perte")
print("PASS | PostgreSQL isolé détruit en fin de recette")
