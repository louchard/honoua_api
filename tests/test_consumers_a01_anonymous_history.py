from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from app.routers import cart_history


PAYLOAD = {
    "total_co2_g": 1234,
    "nb_articles": 3,
    "nb_distinct_products": 2,
    "total_distance_km": 14.5,
    "days_captured_by_tree": 1.2,
    "tree_equivalent": 0.4,
}


@pytest.fixture(scope="module", autouse=True)
def isolated_a01_schema():
    with cart_history.engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS co2_cart_history"))
        conn.execute(text("DROP TABLE IF EXISTS anonymous_session_tokens"))
        conn.execute(text("DROP TABLE IF EXISTS anonymous_subjects"))
        conn.execute(
            text(
                """
                CREATE TABLE anonymous_subjects (
                    id TEXT PRIMARY KEY,
                    created_at TIMESTAMP NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE anonymous_session_tokens (
                    id TEXT PRIMARY KEY,
                    subject_id TEXT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    created_at TIMESTAMP NOT NULL,
                    expires_at TIMESTAMP NOT NULL,
                    revoked_at TIMESTAMP NULL,
                    last_used_at TIMESTAMP NULL,
                    FOREIGN KEY(subject_id) REFERENCES anonymous_subjects(id)
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE co2_cart_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NULL,
                    anonymous_subject_id TEXT NULL,
                    idempotency_key TEXT NULL,
                    request_fingerprint TEXT NULL,
                    period_type TEXT NOT NULL,
                    period_label TEXT NOT NULL,
                    total_co2_g INTEGER NOT NULL,
                    nb_articles INTEGER NOT NULL,
                    nb_distinct_products INTEGER NOT NULL,
                    total_distance_km REAL NOT NULL,
                    days_captured_by_tree REAL NOT NULL,
                    tree_equivalent REAL NOT NULL,
                    created_at TIMESTAMP NOT NULL,
                    UNIQUE(anonymous_subject_id, idempotency_key)
                )
                """
            )
        )
    yield


@pytest.fixture(autouse=True)
def clean_a01_rows():
    with cart_history.engine.begin() as conn:
        conn.execute(text("DELETE FROM co2_cart_history"))
        conn.execute(text("DELETE FROM anonymous_session_tokens"))
        conn.execute(text("DELETE FROM anonymous_subjects"))


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def issue(client: TestClient) -> str:
    response = client.post("/api/anonymous-sessions")
    assert response.status_code == 201
    return response.json()["token"]


def auth(token: str, key: str | None = None):
    headers = {"Authorization": f"Bearer {token}"}
    if key:
        headers["Idempotency-Key"] = key
    return headers


def error_code(response) -> str:
    return response.json()["detail"]["code"]


def insert_token(*, expires_at: datetime, revoked_at: datetime | None = None) -> str:
    subject_id = str(uuid4())
    raw_token = f"test-{uuid4()}-{uuid4()}"
    now = datetime.now(timezone.utc)
    with cart_history.engine.begin() as conn:
        conn.execute(
            text("INSERT INTO anonymous_subjects (id, created_at) VALUES (:id, :now)"),
            {"id": subject_id, "now": now},
        )
        conn.execute(
            text(
                """
                INSERT INTO anonymous_session_tokens
                    (id, subject_id, token_hash, created_at, expires_at, revoked_at)
                VALUES
                    (:id, :subject_id, :token_hash, :now, :expires_at, :revoked_at)
                """
            ),
            {
                "id": str(uuid4()),
                "subject_id": subject_id,
                "token_hash": hashlib.sha256(raw_token.encode()).hexdigest(),
                "now": now,
                "expires_at": expires_at,
                "revoked_at": revoked_at,
            },
        )
    return raw_token


def test_missing_invalid_expired_and_revoked_tokens_are_refused(client):
    missing = client.get("/api/cart/history")
    invalid = client.get("/api/cart/history", headers=auth("invalid-token"))
    expired_token = insert_token(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    expired = client.get("/api/cart/history", headers=auth(expired_token))
    revoked_token = insert_token(
        expires_at=datetime.now(timezone.utc) + timedelta(days=1),
        revoked_at=datetime.now(timezone.utc),
    )
    revoked = client.get("/api/cart/history", headers=auth(revoked_token))

    assert (missing.status_code, error_code(missing)) == (401, "TOKEN_MISSING")
    assert (invalid.status_code, error_code(invalid)) == (401, "TOKEN_INVALID")
    assert (expired.status_code, error_code(expired)) == (401, "TOKEN_EXPIRED")
    assert (revoked.status_code, error_code(revoked)) == (401, "TOKEN_REVOKED")


def test_direct_user_selection_is_refused(client):
    token = issue(client)
    response = client.get(
        "/api/cart/history",
        headers={**auth(token), "X-Honoua-User-Id": "123"},
    )
    assert response.status_code == 400
    assert error_code(response) == "USER_ID_FORBIDDEN"


def test_cart_is_written_once_and_read_back_identically(client):
    token = issue(client)
    headers = auth(token, "cart-20261213-0001")
    first = client.post("/api/cart/history", json=PAYLOAD, headers=headers)
    replay = client.post("/api/cart/history", json=PAYLOAD, headers=headers)
    history = client.get("/api/cart/history", headers=auth(token))

    assert first.status_code == 200
    assert replay.status_code == 200
    assert first.json()["id"] == replay.json()["id"]
    assert first.json()["idempotent_replay"] is False
    assert replay.json()["idempotent_replay"] is True
    assert len(history.json()) == 1
    item = history.json()[0]
    for field in PAYLOAD:
        assert item[field] == PAYLOAD[field]


def test_same_key_with_different_content_is_refused(client):
    token = issue(client)
    headers = auth(token, "cart-20261213-0002")
    assert client.post("/api/cart/history", json=PAYLOAD, headers=headers).status_code == 200
    changed = {**PAYLOAD, "total_co2_g": PAYLOAD["total_co2_g"] + 1}
    response = client.post("/api/cart/history", json=changed, headers=headers)
    assert response.status_code == 409
    assert error_code(response) == "IDEMPOTENCY_CONFLICT"


def test_histories_are_isolated_between_anonymous_subjects(client):
    token_a = issue(client)
    token_b = issue(client)
    assert client.post(
        "/api/cart/history",
        json=PAYLOAD,
        headers=auth(token_a, "cart-subject-a-01"),
    ).status_code == 200

    history_a = client.get("/api/cart/history", headers=auth(token_a))
    history_b = client.get("/api/cart/history", headers=auth(token_b))
    assert len(history_a.json()) == 1
    assert history_b.json() == []


def test_revocation_immediately_blocks_history(client):
    token = issue(client)
    revoked = client.delete("/api/anonymous-sessions/current", headers=auth(token))
    refused = client.get("/api/cart/history", headers=auth(token))
    assert revoked.status_code == 204
    assert (refused.status_code, error_code(refused)) == (401, "TOKEN_REVOKED")


def test_legacy_history_is_preserved_but_not_automatically_attached(client):
    token = issue(client)
    now = datetime.now(timezone.utc)
    with cart_history.engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO co2_cart_history (
                    user_id, anonymous_subject_id, idempotency_key, request_fingerprint,
                    period_type, period_label, total_co2_g, nb_articles,
                    nb_distinct_products, total_distance_km,
                    days_captured_by_tree, tree_equivalent, created_at
                ) VALUES (
                    900000001, NULL, NULL, NULL, 'month', '2026-12', 999, 1,
                    1, 1.0, 1.0, 1.0, :now
                )
                """
            ),
            {"now": now},
        )

    history = client.get("/api/cart/history", headers=auth(token))
    with cart_history.engine.connect() as conn:
        legacy_count = conn.execute(
            text("SELECT COUNT(*) FROM co2_cart_history WHERE user_id = 900000001")
        ).scalar_one()
    assert history.json() == []
    assert legacy_count == 1


def test_simultaneous_repetition_creates_one_row(client):
    token = issue(client)
    headers = auth(token, "cart-concurrent-0001")

    def submit():
        with TestClient(app) as parallel_client:
            return parallel_client.post("/api/cart/history", json=PAYLOAD, headers=headers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: submit(), range(2)))

    assert all(response.status_code == 200 for response in responses)
    assert responses[0].json()["id"] == responses[1].json()["id"]
    with cart_history.engine.connect() as conn:
        count = conn.execute(
            text(
                """
                SELECT COUNT(*) FROM co2_cart_history
                WHERE idempotency_key = 'cart-concurrent-0001'
                """
            )
        ).scalar_one()
    assert count == 1


def test_raw_token_is_never_stored(client):
    token = issue(client)
    with cart_history.engine.connect() as conn:
        stored = conn.execute(
            text("SELECT token_hash FROM anonymous_session_tokens")
        ).scalar_one()
    assert stored != token
    assert stored == hashlib.sha256(token.encode()).hexdigest()


def test_write_failure_is_explicit(client):
    token = issue(client)
    with cart_history.engine.begin() as conn:
        conn.execute(text("ALTER TABLE co2_cart_history RENAME TO co2_cart_history_unavailable"))
    try:
        response = client.post(
            "/api/cart/history",
            json=PAYLOAD,
            headers=auth(token, "cart-write-failure-0001"),
        )
        assert response.status_code == 500
        assert error_code(response) == "CART_HISTORY_WRITE_FAILED"
    finally:
        with cart_history.engine.begin() as conn:
            conn.execute(text("ALTER TABLE co2_cart_history_unavailable RENAME TO co2_cart_history"))


def test_direct_selection_and_cache_policy():
    with TestClient(app) as client:
        res = client.post("/api/anonymous-sessions")
        assert res.headers["cache-control"] == "no-store"
        headers = {"Authorization": "Bearer " + res.json()["token"], "Idempotency-Key": str(uuid4())}
        assert client.get("/api/cart/history?user_id=2", headers=headers).status_code == 400
        assert client.post("/api/cart/history", headers=headers, json=dict(PAYLOAD, user_id=2)).status_code == 422
