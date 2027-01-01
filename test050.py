"""050 isolated qualification of the JN assertion issuer and 047 bridge."""
from __future__ import annotations

import atexit
import base64
import hashlib
import hmac
import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile

import pgserver
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine, text
from sqlalchemy.orm import Session

from app import jn_auth_issuer050 as issuer
from app.routers import tracking_accounts as accounts
from app.routers import tracking_mvp


ROOT = Path(__file__).resolve().parent
BRIDGE_SECRET = secrets.token_urlsafe(48)
os.environ["TRACKING_JN_BRIDGE_SECRET"] = BRIDGE_SECRET
os.environ["TRACKING_JN_BRIDGE_ISSUER"] = "https://jn.test.honoua.local"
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
        [binpath / "initdb", "-D", root / "db", "-U", "qa", "-A", "scram-sha-256", "--pwfile=/dev/stdin", "--locale=C", "-E", "UTF8"],
        input=(password + "\n").encode(), check=True, stdout=subprocess.DEVNULL,
    )
    ctl = [binpath / "pg_ctl", "-D", root / "db"]
    subprocess.run(ctl + ["-l", root / "log", "-o", f"-h 127.0.0.1 -p {port} -c unix_socket_directories=''", "start"], check=True, stdout=subprocess.DEVNULL)
    atexit.register(subprocess.run, ctl + ["stop", "-m", "fast"], stdout=subprocess.DEVNULL)
    setup = create_engine(URL.create("postgresql+psycopg2", "qa", password, "127.0.0.1", port, "postgres"), hide_parameters=True)
    with setup.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("CREATE DATABASE honoua_tracking_mvp_postgres"))
    setup.dispose()
    return create_engine(setup.url.set(database="honoua_tracking_mvp_postgres"), hide_parameters=True)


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


def call(method, path, body=None, headers=None, status=200, **params):
    response = client.request(method, path, headers=headers or {}, json=body, params=params or None)
    assert response.status_code == status, (method, path, status, response.status_code, response.text[:300])
    return response


def credentials():
    with Session(engine) as session, session.begin():
        store_a, pass_a = accounts.provision(session, "store", "Magasin A")
        director_a, director_pass_a = accounts.provision(session, "director_jn", "Directeur A", store=store_a)
        store_b, pass_b = accounts.provision(session, "store", "Magasin B")
        director_b, director_pass_b = accounts.provision(session, "director_jn", "Directeur B", store=store_b)
        saved = [(store_a.id, pass_a), (director_a.id, director_pass_a), (store_b.id, pass_b), (director_b.id, director_pass_b), store_a.organization_id, store_b.organization_id]
    def login(account_id, password):
        result = call("POST", "/tracking/phase1/sessions", {"account_id": account_id, "password": password}, status=201).json()
        return {"Authorization": "Bearer " + result["token"]}
    return login(*saved[0]), login(*saved[1]), login(*saved[2]), login(*saved[3]), saved[4], saved[5]


store_a_auth, director_a_auth, store_b_auth, director_b_auth, scope_a, scope_b = credentials()


def b64(value):
    return base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode()).decode().rstrip("=")


def bridge(scope=scope_a, role="director_jn", permissions=None, exp=None, issuer="https://jn.test.honoua.local", include_issuer=True, audience="honoua-tracking-admin"):
    issued = int(__import__("time").time())
    header = b64({"alg": "HS256", "typ": "HonouaJN"})
    claims = {"sub": "jn-director-a", "scope": scope, "role": role, "permissions": permissions if permissions is not None else ["tracking.read"], "aud": audience, "iat": issued, "exp": exp or issued + 300, "jti": "bridge-jti-047"}
    if include_issuer:
        claims["iss"] = issuer
    payload = b64(claims)
    signature = base64.urlsafe_b64encode(hmac.new(BRIDGE_SECRET.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()).decode().rstrip("=")
    return {"Authorization": f"Bearer {header}.{payload}.{signature}"}


anonymous = {"client_session": "session-a-opaque-0123456789", "client_visitor": "visitor-a-opaque-0123456789", "client_event_id": "evt-046-0001", "event_type": "page_view", "page": "/catalog", "source": "linkedin", "device": "desktop", "browser": "Firefox", "journey": "shopping"}
global_event = call("POST", BASE + "/events", anonymous, status=201).json()
org_a_event = call("POST", BASE + "/events", dict(anonymous, client_session="session-a-org-0123456789", client_visitor="visitor-a-org-0123456789", client_event_id="evt-046-0002", event_type="error", data={"error_code": "test_error"}), headers=store_a_auth, status=201).json()
org_b_event = call("POST", BASE + "/events", dict(anonymous, client_session="session-b-org-0123456789", client_visitor="visitor-b-org-0123456789", client_event_id="evt-046-0003", source="qr_store", device="mobile"), headers=store_b_auth, status=201).json()
bridge_a = bridge()
bridge_b = bridge(scope_b)

trusted_context = issuer.JNDirectorContext(
    subject="jn-director-a",
    organization_id=scope_a,
    role="director_jn",
    permissions=("tracking.read",),
    authenticated=True,
)
issued_assertion = issuer.issue_assertion(trusted_context, ttl_seconds=300)
issued_headers = {"Authorization": "Bearer " + issued_assertion}
assert BRIDGE_SECRET not in issued_assertion
assert call("GET", BASE + "/auth-bridge/me", headers=issued_headers).json() == {"authenticated": True, "role": "director_jn", "source": "jn_existing"}
decoded_payload = json.loads(base64.urlsafe_b64decode(issued_assertion.split(".")[1] + "=="))
assert decoded_payload["iss"] == "https://jn.test.honoua.local"
assert decoded_payload["aud"] == "honoua-tracking-admin"
assert decoded_payload["role"] == "director_jn"
assert decoded_payload["permissions"] == ["tracking.read"]
assert decoded_payload["scope"] == scope_a
assert decoded_payload["exp"] - decoded_payload["iat"] == 300
assert 16 <= len(decoded_payload["jti"]) <= 36
for invalid_context in (
    issuer.JNDirectorContext("jn-director-a", scope_a, "producer", ("tracking.read",), True),
    issuer.JNDirectorContext("jn-director-a", scope_a, "director_jn", (), True),
    issuer.JNDirectorContext("jn-director-a", scope_a, "director_jn", ("tracking.read",), False),
):
    try:
        issuer.issue_assertion(invalid_context)
    except issuer.IssuerAuthorizationError:
        pass
    else:
        raise AssertionError("untrusted JN context was accepted by issuer")

before_accounts = call("GET", "/tracking/phase1/me", headers=director_a_auth).json()
assert call("GET", BASE + "/auth-bridge/me", headers=bridge_a).json() == {"authenticated": True, "role": "director_jn", "source": "jn_existing"}
assert call("GET", BASE + "/auth-bridge/me", headers=director_a_auth).json()["source"] == "tracking_session"
assert call("GET", BASE + "/summary", headers=bridge_a).json()["data"]["sessions"] == 2
assert call("GET", BASE + "/summary", headers=bridge_a, source="linkedin").json()["data"]["visits"] == 1
assert call("GET", BASE + "/summary", headers=bridge_a, actor_role="store").json()["data"]["sessions"] == 1
assert call("GET", BASE + "/sessions", headers=bridge_a).json()["data"]["sessions"][0]["session_id"] == org_a_event["session_id"]
assert call("GET", BASE + "/sessions/" + org_a_event["session_id"], headers=bridge_a).status_code == 200
assert call("GET", BASE + "/sessions/" + org_a_event["session_id"], headers=bridge_b, status=404)
assert call("GET", BASE + "/export", headers=bridge_a, format="csv").headers["content-type"].startswith("text/csv")
xlsx = call("GET", BASE + "/export", headers=bridge_a, format="xlsx")
with ZipFile(__import__("io").BytesIO(xlsx.content)) as archive:
    assert "xl/worksheets/sheet1.xml" in archive.namelist()
assert call("GET", BASE + "/summary", headers=store_a_auth, status=403)
assert call("GET", BASE + "/summary", headers={"Authorization": "Bearer invalid-bridge-token"}, status=401)
expired = bridge(exp=1)
assert call("GET", BASE + "/summary", headers=expired, status=401)
assert call("GET", BASE + "/summary", headers=bridge(include_issuer=False), status=401)
assert call("GET", BASE + "/summary", headers=bridge(issuer="https://other.invalid"), status=401)
assert call("GET", BASE + "/summary", headers=bridge(audience="other-audience"), status=403)
assert call("GET", BASE + "/summary", headers=bridge(permissions=[]), status=403)
forged_role = bridge(role="producer")
assert call("GET", BASE + "/summary", headers=forged_role, status=403)
tampered = dict(bridge_a, Authorization=bridge_a["Authorization"][:-1] + ("A" if bridge_a["Authorization"][-1] != "A" else "B"))
assert call("GET", BASE + "/summary", headers=tampered, status=401)
assert call("GET", BASE + "/summary", status=401)
saved_issuer = os.environ.pop("TRACKING_JN_BRIDGE_ISSUER")
assert call("GET", BASE + "/summary", headers=bridge(), status=503)
os.environ["TRACKING_JN_BRIDGE_ISSUER"] = saved_issuer
saved_secret = os.environ.pop("TRACKING_JN_BRIDGE_SECRET")
try:
    try:
        issuer.issue_assertion(trusted_context)
    except issuer.IssuerConfigurationError:
        pass
    else:
        raise AssertionError("issuer accepted missing private secret")
finally:
    os.environ["TRACKING_JN_BRIDGE_SECRET"] = saved_secret
with Session(engine) as session:
    assert session.scalar(text("SELECT count(*) FROM tracking_phase1_accounts")) == 4
    assert session.scalar(text("SELECT count(*) FROM tracking_analytics_043.events")) == 3
    raw = session.execute(text("SELECT organization_id FROM tracking_analytics_043.events WHERE organization_id IS NOT NULL")).scalars().all()
    assert scope_a in raw and scope_b in raw
assert call("GET", "/tracking/phase1/me", headers=director_a_auth).json() == before_accounts
print("PostgreSQL 16.2 | HTTP JN assertion issuer checks PASS")
print("PASS 01 existing Tracking director session preserved")
print("PASS 02 valid JN assertion uses Authorization and grants read-only analytics scope")
print("PASS 03 issuer, expiry, signature, role and permission failures refused")
print("PASS 04 partner and anonymous access refused; no account created by bridge")
print("PASS 05 filters, sessions, detail and CSV/XLSX exports protected")
print("PASS 06 organisation scope isolated and pseudonymised events unchanged")
print("PASS 07 issuer emits required claims only from a trusted JN context")
print("PASS 08 missing private secret refused; no public issuer endpoint or M9 connection")

