import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base_class import Base
from app.routers.tracking_accounts import get_accounts_db, router


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("TRACKING_PHASE1_PROVISIONING_KEY", "phase1-test-key")
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_accounts_db] = override_db
    return TestClient(app)


def provision(client, role, name, store_id=None):
    headers = {"X-Phase1-Provisioning-Key": "phase1-test-key"}
    org = client.post(
        "/tracking/phase1/organizations",
        headers=headers,
        json={"name": f"Org {name}", "organization_type": "partner"},
    ).json()
    account = client.post(
        "/tracking/phase1/accounts",
        headers=headers,
        json={
            "organization_id": org["id"],
            "display_name": name,
            "role": role,
            "store_id": store_id,
        },
    ).json()
    session = client.post(
        "/tracking/phase1/sessions",
        headers=headers,
        json={"account_id": account["id"]},
    ).json()
    return account, {"Authorization": f"Bearer {session['token']}"}


def check(client, headers, action, store_id=None, reconditioned=False):
    return client.post(
        "/tracking/phase1/permissions/check",
        headers=headers,
        json={
            "action": action,
            "store_id": store_id,
            "reconditioned": reconditioned,
        },
    )


def test_provisioning_is_closed_without_key(client):
    result = client.post(
        "/tracking/phase1/organizations",
        json={"name": "No access", "organization_type": "partner"},
    )
    assert result.status_code == 403


def test_roles_sessions_permissions_and_isolation(client):
    producer, producer_auth = provision(client, "producer", "Producer")
    transformer, transformer_auth = provision(client, "transformer", "Transformer")
    wholesaler, wholesaler_auth = provision(client, "wholesaler", "Wholesaler")
    store_a, store_a_auth = provision(client, "store", "Store A", "STORE-A")
    restaurateur, restaurateur_auth = provision(client, "restaurateur", "Restaurateur")
    director, director_auth = provision(client, "director_jn", "Director JN")

    assert client.get("/tracking/phase1/me", headers=producer_auth).json()["role"] == "producer"
    assert check(client, producer_auth, "harvest.create").status_code == 200
    assert check(client, producer_auth, "qr.create").status_code == 200
    assert check(client, producer_auth, "shipment.receive").status_code == 403

    assert check(client, wholesaler_auth, "shipment.receive").status_code == 200
    assert check(client, wholesaler_auth, "stock.read").status_code == 200
    assert check(client, wholesaler_auth, "qr.create").status_code == 403

    assert check(client, transformer_auth, "transformation.receive").status_code == 200
    assert check(client, transformer_auth, "qr.create").status_code == 403
    assert check(
        client, transformer_auth, "qr.create_after_reconditioning", reconditioned=False
    ).status_code == 403
    assert check(
        client, transformer_auth, "qr.create_after_reconditioning", reconditioned=True
    ).status_code == 200

    assert check(client, store_a_auth, "shipment.receive", "STORE-A").status_code == 200
    assert check(client, store_a_auth, "stock.read", "STORE-A").status_code == 200
    assert check(client, store_a_auth, "stock.read", "STORE-B").status_code == 403

    assert check(client, restaurateur_auth, "shipment.receive").status_code == 200
    assert check(client, restaurateur_auth, "stock.read").status_code == 200

    assert check(client, director_auth, "tracking.read").status_code == 200
    assert check(client, director_auth, "stock.read").status_code == 403

    invalid = client.get(
        "/tracking/phase1/me",
        headers={"Authorization": "Bearer invalid-token"},
    )
    assert invalid.status_code == 401


def test_account_role_constraints(client):
    headers = {"X-Phase1-Provisioning-Key": "phase1-test-key"}
    org = client.post(
        "/tracking/phase1/organizations",
        headers=headers,
        json={"name": "Constraint org", "organization_type": "partner"},
    ).json()
    missing_store = client.post(
        "/tracking/phase1/accounts",
        headers=headers,
        json={
            "organization_id": org["id"],
            "display_name": "Store without isolation",
            "role": "store",
        },
    )
    assert missing_store.status_code == 422
