"""Repeatable PostgreSQL verification for CONSOMMATEURS-A01.

Run only against a disposable database named honoua_a01_test on loopback.
The connection URL is read from A01_POSTGRES_URL and is never printed.
"""

from __future__ import annotations

import hashlib
import importlib
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text


DATABASE_URL = os.environ.get("A01_POSTGRES_URL", "")
database_name = urlparse(DATABASE_URL).path.lstrip("/")
url = urlparse(DATABASE_URL)
if (database_name != "honoua_a01_test" or url.hostname != "127.0.0.1" or url.query
        or url.scheme not in {"postgresql", "postgresql+psycopg2"}):
    raise SystemExit("REFUSED: A01_POSTGRES_URL must target 127.0.0.1/honoua_a01_test")

os.environ["DATABASE_URL"] = DATABASE_URL
cart_history = importlib.import_module("app.routers.cart_history")

app = FastAPI()
app.include_router(cart_history.router)
engine = create_engine(DATABASE_URL, future=True)

PAYLOAD = {
    "total_co2_g": 1234,
    "nb_articles": 3,
    "nb_distinct_products": 2,
    "total_distance_km": 14.5,
    "days_captured_by_tree": 1.2,
    "tree_equivalent": 0.4,
}


def auth(token: str, key: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if key:
        headers["Idempotency-Key"] = key
    return headers


def code(response) -> str:
    return response.json()["detail"]["code"]


def issue(client: TestClient) -> str:
    response = client.post("/api/anonymous-sessions")
    assert response.status_code == 201
    return response.json()["token"]


def insert_token(expires_at: datetime, revoked_at: datetime | None = None) -> str:
    subject_id = str(uuid4())
    raw_token = f"verification-{uuid4()}-{uuid4()}"
    now = datetime.now(timezone.utc)
    created_at = min(now - timedelta(seconds=1), expires_at - timedelta(seconds=1))
    if revoked_at is not None:
        created_at = min(created_at, revoked_at - timedelta(seconds=1))
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO honou.anonymous_subjects (id, created_at) VALUES (:id, :now)"),
            {"id": subject_id, "now": now},
        )
        conn.execute(
            text(
                """
                INSERT INTO honou.anonymous_session_tokens
                    (id, subject_id, token_hash, created_at, expires_at, revoked_at)
                VALUES
                    (:id, :subject_id, :token_hash, :now, :expires_at, :revoked_at)
                """
            ),
            {
                "id": str(uuid4()),
                "subject_id": subject_id,
                "token_hash": hashlib.sha256(raw_token.encode()).hexdigest(),
                "now": created_at,
                "expires_at": expires_at,
                "revoked_at": revoked_at,
            },
        )
    return raw_token


with engine.begin() as conn:
    for table in ("co2_cart_history", "anonymous_session_tokens", "anonymous_subjects"):
        if conn.scalar(text(f"SELECT EXISTS(SELECT FROM honou.{table})")):
            raise SystemExit("REFUSED: fresh empty A01 tables required")

checks: list[str] = []
with TestClient(app) as client:
    missing = client.get("/api/cart/history")
    invalid = client.get("/api/cart/history", headers=auth("invalid"))
    expired_token = insert_token(datetime.now(timezone.utc) - timedelta(seconds=1))
    expired = client.get("/api/cart/history", headers=auth(expired_token))
    revoked_token = insert_token(
        datetime.now(timezone.utc) + timedelta(days=1),
        datetime.now(timezone.utc),
    )
    revoked = client.get("/api/cart/history", headers=auth(revoked_token))
    assert (missing.status_code, code(missing)) == (401, "TOKEN_MISSING")
    assert (invalid.status_code, code(invalid)) == (401, "TOKEN_INVALID")
    assert (expired.status_code, code(expired)) == (401, "TOKEN_EXPIRED")
    assert (revoked.status_code, code(revoked)) == (401, "TOKEN_REVOKED")
    checks.append("token_states")

    token_a = issue(client)
    token_b = issue(client)
    forbidden = client.get(
        "/api/cart/history",
        headers={**auth(token_a), "X-Honoua-User-Id": "900000001"},
    )
    assert (forbidden.status_code, code(forbidden)) == (400, "USER_ID_FORBIDDEN")
    checks.append("direct_user_refused")

    headers = auth(token_a, "postgres-cart-0001")
    first = client.post("/api/cart/history", json=PAYLOAD, headers=headers)
    replay = client.post("/api/cart/history", json=PAYLOAD, headers=headers)
    assert first.status_code == replay.status_code == 200
    assert first.json()["id"] == replay.json()["id"]
    assert replay.json()["idempotent_replay"] is True
    checks.append("sequential_idempotency")

    changed = client.post(
        "/api/cart/history",
        json={**PAYLOAD, "total_co2_g": 1235},
        headers=headers,
    )
    assert (changed.status_code, code(changed)) == (409, "IDEMPOTENCY_CONFLICT")
    checks.append("idempotency_conflict")

    assert len(client.get("/api/cart/history", headers=auth(token_a)).json()) == 1
    assert client.get("/api/cart/history", headers=auth(token_b)).json() == []
    checks.append("subject_isolation")

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO honou.co2_cart_history (
                    user_id, period_type, period_label, total_co2_g, nb_articles,
                    nb_distinct_products, total_distance_km, days_captured_by_tree,
                    tree_equivalent, created_at
                ) VALUES (
                    900000001, 'month', '2026-12', 999, 1, 1, 1, 1, 1, NOW()
                )
                """
            )
        )
    assert len(client.get("/api/cart/history", headers=auth(token_a)).json()) == 1
    with engine.connect() as conn:
        assert conn.execute(
            text("SELECT COUNT(*) FROM honou.co2_cart_history WHERE user_id = 900000001 AND anonymous_subject_id IS NULL")
        ).scalar_one() == 1
    checks.append("legacy_preserved_unattached")

    concurrent_headers = auth(token_a, "postgres-concurrent-0001")

    def submit():
        with TestClient(app) as parallel_client:
            return parallel_client.post("/api/cart/history", json=PAYLOAD, headers=concurrent_headers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: submit(), range(2)))
    assert all(response.status_code == 200 for response in responses)
    assert responses[0].json()["id"] == responses[1].json()["id"]
    with engine.connect() as conn:
        assert conn.execute(
            text("SELECT COUNT(*) FROM honou.co2_cart_history WHERE idempotency_key = 'postgres-concurrent-0001'")
        ).scalar_one() == 1
    checks.append("concurrent_idempotency")

    revoked_response = client.delete("/api/anonymous-sessions/current", headers=auth(token_b))
    assert revoked_response.status_code == 204
    refused = client.get("/api/cart/history", headers=auth(token_b))
    assert (refused.status_code, code(refused)) == (401, "TOKEN_REVOKED")
    checks.append("revocation")

    with engine.connect() as conn:
        stored_hashes = conn.execute(
            text("SELECT token_hash FROM honou.anonymous_session_tokens")
        ).scalars().all()
    assert token_a not in stored_hashes
    assert hashlib.sha256(token_a.encode()).hexdigest() in stored_hashes
    checks.append("token_hash_only")

    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE honou.co2_cart_history RENAME TO co2_cart_history_unavailable"))
    try:
        failed = client.post(
            "/api/cart/history",
            json=PAYLOAD,
            headers=auth(token_a, "postgres-failure-0001"),
        )
        assert (failed.status_code, code(failed)) == (500, "CART_HISTORY_WRITE_FAILED")
    finally:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE honou.co2_cart_history_unavailable RENAME TO co2_cart_history"))
    checks.append("explicit_write_failure")

print(f"PASS {len(checks)}/{len(checks)}: " + ", ".join(checks))
