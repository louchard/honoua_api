"""056 isolated telemetry collection qualification for three public surfaces."""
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
from unittest.mock import patch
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
ORIGINS = {
    "app_honoua": "https://app.honoua.com",
    "jn_m9": "https://honoua-m9-frontend.onrender.com",
    "jn_m015": "https://honoua-m015-frontend.onrender.com",
}
os.environ.update(
    TRACKING_ANALYTICS_PEPPER=secrets.token_urlsafe(48),
    TRACKING_ANALYTICS_ALLOWED_ORIGINS=",".join(ORIGINS.values()),
)
assert restore_analytics043.verify_private_collection_config()["pepper_configured"]


def postgres():
    binpath = Path(pgserver.__file__).parent / "pginstall/bin"
    root = Path(tempfile.mkdtemp(prefix="honoua-056-"))
    password = secrets.token_hex(24)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    subprocess.run(
        [binpath / "initdb", "-D", root / "db", "-U", "qa", "-A", "scram-sha-256",
         "--pwfile=/dev/stdin", "--locale=C", "-E", "UTF8"],
        input=(password + "\n").encode(), check=True, stdout=subprocess.DEVNULL,
    )
    ctl = [binpath / "pg_ctl", "-D", root / "db"]
    subprocess.run(
        ctl + ["-l", root / "log", "-o",
               f"-h 127.0.0.1 -p {port} -c unix_socket_directories=''", "start"],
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
    conn.exec_driver_sql((ROOT / "migration043.sql").read_text(encoding="utf-8-sig"))
    conn.exec_driver_sql((ROOT / "migration056.sql").read_text(encoding="utf-8-sig"))
    assert conn.execute(text("""
        SELECT to_regclass('tracking_analytics_043.events') IS NOT NULL
        AND EXISTS (
          SELECT 1 FROM information_schema.columns
          WHERE table_schema='tracking_analytics_043'
          AND table_name='events' AND column_name='surface'
        )
    """)).scalar_one()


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
    partner, partner_password = accounts.provision(session, "store", "Partenaire QA 056")
    director, director_password = accounts.provision(
        session, "director_jn", "Directeur QA 056", store=partner
    )
    partner_id = partner.id
    director_id = director.id


def login(account_id, password):
    result = call(
        client, "POST", "/tracking/phase1/sessions",
        {"account_id": account_id, "password": password}, status=201,
    )
    return {"Authorization": "Bearer " + result.json()["token"]}


partner_auth = login(partner_id, partner_password)
director_auth = login(director_id, director_password)

events = []
for index, (surface, origin) in enumerate(ORIGINS.items()):
    event = {
        "client_session": f"qa056-session-{index:02d}-opaque",
        "client_visitor": f"qa056-visitor-{index:02d}-opaque",
        "client_event_id": f"qa056-event-{index:02d}-0001",
        "event_type": "page_view",
        "page": ("home", "catalogue", "product")[index],
        "source": "linkedin" if index == 0 else "direct",
        "device": "desktop" if index < 2 else "mobile",
        "browser": "Firefox",
        "journey": "shopping" if index < 2 else "discovery",
        "surface": surface,
    }
    response = call(client, "POST", BASE + "/events", event,
                    headers={"Origin": origin}, status=201)
    events.append((event, response.json()["session_id"]))

authenticated = dict(
    events[1][0], client_event_id="qa056-authenticated-0001",
    event_type="guidance_start", page="guidance", surface="jn_m9",
)
call(client, "POST", BASE + "/events", authenticated,
     headers={**partner_auth, "Origin": ORIGINS["jn_m9"]}, status=201)

# Idempotence and rejection checks.
call(client, "POST", BASE + "/events", events[0][0],
     headers={"Origin": ORIGINS["app_honoua"]}, status=200)
call(client, "POST", BASE + "/events",
     dict(events[0][0], page="product"),
     headers={"Origin": ORIGINS["app_honoua"]}, status=409)
call(client, "POST", BASE + "/events", events[0][0],
     headers={"Origin": "https://evil.example"}, status=403)
call(client, "POST", BASE + "/events",
     dict(events[0][0], surface="jn_m015"),
     headers={"Origin": ORIGINS["app_honoua"]}, status=422)
call(client, "POST", BASE + "/events",
     dict(events[0][0], client_event_id="qa056-bad-0001",
          client_session="short"), headers={"Origin": ORIGINS["app_honoua"]}, status=422)
call(client, "POST", BASE + "/events",
     dict(events[0][0], client_event_id="qa056-bad-0002",
          browser="Mozilla/5.0"), headers={"Origin": ORIGINS["app_honoua"]}, status=422)
call(client, "POST", BASE + "/events",
     dict(events[0][0], client_event_id="qa056-bad-0003",
          page="admin"), headers={"Origin": ORIGINS["app_honoua"]}, status=422)
with patch.dict(os.environ, TRACKING_ANALYTICS_ALLOWED_ORIGINS="*"):
    call(client, "POST", BASE + "/events",
         dict(events[0][0], client_event_id="qa056-bad-0004"),
         headers={"Origin": ORIGINS["app_honoua"]}, status=503)
with patch.dict(os.environ, TRACKING_ANALYTICS_ALLOWED_ORIGINS=""):
    call(client, "POST", BASE + "/events",
         dict(events[0][0], client_event_id="qa056-bad-0005"),
         headers={"Origin": ORIGINS["app_honoua"]}, status=503)

summary = call(client, "GET", BASE + "/summary",
               headers=director_auth, period="day").json()
assert summary["state"] == "data"
assert summary["data"]["visits"] == 3
assert call(client, "GET", BASE + "/summary", headers=director_auth,
            surface="app_honoua").json()["data"]["visits"] == 1
assert call(client, "GET", BASE + "/summary", headers=director_auth,
            surface="jn_m9", page="guidance").json()["data"]["sessions"] == 1
assert call(client, "GET", BASE + "/summary", headers=director_auth,
            device="mobile").json()["data"]["visits"] == 1
assert call(client, "GET", BASE + "/summary", headers=director_auth,
            source="linkedin").json()["data"]["visits"] == 1
assert call(client, "GET", BASE + "/summary", headers=director_auth,
            date_from="2099-01-01T00:00:00Z",
            date_to="2099-01-02T00:00:00Z").json()["state"] == "empty"
for period in ("day", "week", "month"):
    assert call(client, "GET", BASE + "/summary", headers=director_auth,
                period=period).json()["state"] == "data"
sessions = call(client, "GET", BASE + "/sessions", headers=director_auth).json()
assert sessions["state"] == "data" and len(sessions["data"]["sessions"]) == 3
assert {row["surface"] for row in sessions["data"]["sessions"]} == set(ORIGINS)
detail = call(client, "GET", BASE + "/sessions/" + events[1][1],
              headers=director_auth).json()
assert all(events[1][0]["client_session"] not in str(item) for item in detail["events"])
errors = dict(events[0][0], client_event_id="qa056-error-0001",
              event_type="error", data={"error_code": "qa056"})
abandon = dict(events[0][0], client_event_id="qa056-abandon-0001",
               event_type="abandonment")
call(client, "POST", BASE + "/events", errors,
     headers={"Origin": ORIGINS["app_honoua"]}, status=201)
call(client, "POST", BASE + "/events", abandon,
     headers={"Origin": ORIGINS["app_honoua"]}, status=201)
assert call(client, "GET", BASE + "/errors-abandons",
            headers=director_auth).json()["total"] == 2
csv_response = call(client, "GET", BASE + "/export",
                    headers=director_auth, format="csv")
assert "surface" in csv_response.text and "app_honoua" in csv_response.text
xlsx_response = call(client, "GET", BASE + "/export",
                     headers=director_auth, format="xlsx")
with ZipFile(io.BytesIO(xlsx_response.content)) as archive:
    assert archive.testzip() is None
    assert b"surface" in archive.read("xl/worksheets/sheet1.xml")

for route in ("/summary", "/sessions", "/errors-abandons", "/export"):
    call(client, "GET", BASE + route, status=401)
    call(client, "GET", BASE + route, headers=partner_auth, status=403)

with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
    count_before = conn.execute(
        text("SELECT count(*) FROM tracking_analytics_043.events")
    ).scalar_one()
    conn.exec_driver_sql((ROOT / "rollback056.sql").read_text(encoding="utf-8-sig"))
    assert conn.execute(text("""
        SELECT count(*) FROM tracking_analytics_043.events
    """)).scalar_one() == count_before
    assert conn.execute(text("""
        SELECT 1 FROM information_schema.columns
        WHERE table_schema='tracking_analytics_043'
        AND table_name='events' AND column_name='surface'
    """)).first() is None
    conn.exec_driver_sql((ROOT / "migration056.sql").read_text(encoding="utf-8-sig"))
    assert conn.execute(text("""
        SELECT count(*) FROM tracking_analytics_043.events
    """)).scalar_one() == count_before

print("PASS | trois origines strictes et surfaces distinctes")
print("PASS | événements publics et authentifiés avec rôle serveur")
print("PASS | pseudonymes, idempotence et rejeu")
print("PASS | agrégations, filtres page/source/appareil/parcours")
print("PASS | sessions, erreurs, abandons, CSV et XLSX")
print("PASS | payloads invalides et parcours administration refusés")
print("PASS | partenaire fictif 403 et routes admin protégées")
print("PASS | rollback 056 puis réapplication sans perte de lignes")
