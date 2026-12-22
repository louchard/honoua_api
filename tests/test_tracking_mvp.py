import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base_class import Base
from app.models.tracking_mvp import TrackingEvent
from app.routers.tracking_mvp import get_tracking_db, router


@pytest.fixture()
def client():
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
    app.dependency_overrides[get_tracking_db] = override_db
    return TestClient(app), Session


def test_direct_producer_store_qr_receive_is_idempotent(client):
    c, Session = client
    producer = c.post("/tracking/partners", json={"name": "Ferme test", "role": "producer"}).json()
    store = c.post(
        "/tracking/partners",
        json={"name": "Magasin test", "role": "store", "store_id": "STORE-1"},
    ).json()
    headers = {"X-Partner-Id": producer["id"]}

    family = c.post(
        f"/tracking/partners/{producer['id']}/families",
        headers=headers,
        json={"name": "Pommes", "category": "Fruits", "season": "2026", "idempotency_key": "family-001"},
    ).json()
    product = c.post(
        f"/tracking/families/{family['id']}/products",
        headers=headers,
        json={"name": "Pommes fraîches", "sku": "POM-001", "idempotency_key": "product-001"},
    ).json()
    qr = c.post(
        f"/tracking/partners/{producer['id']}/qr-units",
        headers=headers,
        json={
            "qr_type": "cagette",
            "product_id": product["id"],
            "family_id": family["id"],
            "count": 2,
            "idempotency_key": "qr-001-key",
        },
    ).json()
    shipment = c.post(
        f"/tracking/partners/{producer['id']}/shipments",
        headers=headers,
        json={
            "store_id": store["id"],
            "product_id": product["id"],
            "qr_codes": qr["codes"],
            "idempotency_key": "shipment-001",
        },
    ).json()

    store_headers = {"X-Partner-Id": store["id"]}
    first = c.post(
        f"/tracking/stores/{store['id']}/receive",
        headers=store_headers,
        json={"qr_code": qr["codes"][0], "idempotency_key": "receive-001"},
    )
    assert first.status_code == 200
    assert first.json()["status"] == "Ajouté"

    retry = c.post(
        f"/tracking/stores/{store['id']}/receive",
        headers=store_headers,
        json={"qr_code": qr["codes"][0], "idempotency_key": "receive-001"},
    )
    assert retry.json()["status"] == "Ajouté"

    duplicate = c.post(
        f"/tracking/stores/{store['id']}/receive",
        headers=store_headers,
        json={"qr_code": qr["codes"][0], "idempotency_key": "receive-002"},
    )
    assert duplicate.json()["status"] == "Déjà présent"

    second = c.post(
        f"/tracking/stores/{store['id']}/receive",
        headers=store_headers,
        json={"qr_code": qr["codes"][1], "idempotency_key": "receive-003"},
    )
    assert second.json()["status"] == "Ajouté"

    stock = c.get(f"/tracking/stores/{store['id']}/stock", headers=store_headers)
    assert stock.status_code == 200
    assert len(stock.json()) == 2

    events = c.get(f"/tracking/shipments/{shipment['id']}/events", headers=store_headers)
    assert events.status_code == 200
    assert [e["event_type"] for e in events.json()] == [
        "SHIPMENT_CREATED",
        "RECEIPT_ADDED",
        "RECEIPT_DUPLICATE",
        "RECEIPT_ADDED",
    ]

    with Session() as db:
        assert db.scalar(select(TrackingEvent).where(TrackingEvent.idempotency_key == "receive-001")) is not None


def test_unknown_qr_is_explicit_error(client):
    c, _ = client
    store = c.post(
        "/tracking/partners",
        json={"name": "Magasin test", "role": "store", "store_id": "STORE-2"},
    ).json()
    result = c.post(
        f"/tracking/stores/{store['id']}/receive",
        headers={"X-Partner-Id": store["id"]},
        json={"qr_code": "UNKNOWN", "idempotency_key": "receive-error-001"},
    )
    assert result.status_code == 200
    assert result.json()["status"] == "Erreur"
