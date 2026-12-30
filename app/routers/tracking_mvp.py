"""Tracking MVP API: direct producer -> store flow only."""
from __future__ import annotations

import json
import hashlib
from app.routers.tracking_accounts import permit, TrackingAccount


def replay(db, actor, payload, target=None):
    from sqlalchemy import text
    key = hashlib.sha256(json.dumps([actor, payload.idempotency_key]).encode()).hexdigest()
    data = [type(payload).__name__, target, payload.model_dump()]
    signature = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": int(key[:15], 16)})
    payload.idempotency_key = key + "." + signature
    event = db.scalar(select(TrackingEvent).where(
        TrackingEvent.actor_partner_id == actor,
        TrackingEvent.idempotency_key.startswith(key + ".")))
    if event and event.idempotency_key != payload.idempotency_key:
        raise HTTPException(409, "Clé déjà utilisée")
    return event


def owned(db, actor, product_id, family_id=None):
    if product_id:
        product = db.get(TrackingProduct, product_id)
        if not product or (family_id and product.family_id != family_id):
            raise HTTPException(403)
        family_id = product.family_id
    family = db.get(TrackingFamily, family_id) if family_id else None
    if not family or family.partner_id != actor:
        raise HTTPException(403)

import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.models.tracking_mvp import (
    TrackingEvent,
    TrackingFamily,
    TrackingPartner,
    TrackingProduct,
    TrackingQRUnit,
    TrackingShipment,
    TrackingShipmentQR,
    TrackingStockItem,
)

router = APIRouter(prefix="/tracking", tags=["tracking-mvp"])


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def get_tracking_db():
    # Delayed import avoids a circular import while app.main builds its router set.
    from app.main import SessionLocal
    if SessionLocal is None:
        raise HTTPException(status_code=503, detail="Tracking DB not configured")
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def require_partner(partner_id: str, db: Session, role: Optional[str] = None) -> TrackingPartner:
    partner = db.get(TrackingPartner, partner_id)
    if partner is None or (role is not None and partner.role != role):
        raise HTTPException(status_code=403, detail="Partenaire non habilité")
    return partner


def append_event(
    db: Session,
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: str,
    actor_partner_id: str,
    idempotency_key: str,
    payload: dict,
) -> TrackingEvent:
    previous = db.scalar(
        select(TrackingEvent).where(TrackingEvent.idempotency_key == idempotency_key)
    )
    if previous is not None:
        return previous
    event = TrackingEvent(
        id=str(uuid.uuid4()),
        event_type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        actor_partner_id=actor_partner_id,
        idempotency_key=idempotency_key,
        payload_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        occurred_at=utc_now(),
    )
    db.add(event)
    return event


class PartnerCreate(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, max_length=200)
    role: Literal["producer", "store"]
    store_id: Optional[str] = Field(default=None, max_length=100)


class FamilyCreate(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, max_length=200)
    category: Optional[str] = None
    season: Optional[str] = None
    idempotency_key: str = Field(min_length=8, max_length=180)


class ProductCreate(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, max_length=200)
    sku: Optional[str] = None
    idempotency_key: str = Field(min_length=8, max_length=180)


class QRCreate(BaseModel, extra="forbid"):
    qr_type: Literal["family", "palette", "cagette"]
    product_id: Optional[str] = None
    family_id: Optional[str] = None
    code: Optional[str] = Field(default=None, max_length=180)
    count: int = Field(default=1, ge=1, le=500)
    idempotency_key: str = Field(min_length=8, max_length=180)


class ShipmentCreate(BaseModel, extra="forbid"):
    destination_id: str
    product_id: str
    qr_codes: list[str] = Field(min_length=1, max_length=500)
    idempotency_key: str = Field(min_length=8, max_length=180)


class ReceiveRequest(BaseModel, extra="forbid"):
    qr_code: str = Field(min_length=1, max_length=180)
    idempotency_key: str = Field(min_length=8, max_length=180)


class ReceiveResponse(BaseModel, extra="forbid"):
    status: Literal["Ajouté", "Déjà présent", "Erreur"]
    shipment_id: Optional[str] = None
    qr_code: str
    product_id: Optional[str] = None
    detail: Optional[str] = None
    event_id: Optional[str] = None


def _event_response(event: TrackingEvent) -> ReceiveResponse:
    payload = json.loads(event.payload_json)
    return ReceiveResponse(
        status=payload["status"],
        shipment_id=payload.get("shipment_id"),
        qr_code=payload.get("qr_code", ""),
        product_id=payload.get("product_id"),
        detail=payload.get("detail"),
        event_id=event.id,
    )


@router.post("/partners/{partner_id}/families", status_code=status.HTTP_201_CREATED)
def create_family(
    partner_id: str,
    payload: FamilyCreate,
    x_partner_id: str = Depends(permit("family.create")),
    db: Session = Depends(get_tracking_db),
):
    if x_partner_id != partner_id:
        raise HTTPException(status_code=403, detail="Identité partenaire incohérente")
    require_partner(partner_id, db, "producer")
    previous = replay(db, x_partner_id, payload)
    if previous is not None:
        return {"id": previous.aggregate_id, "status": "Déjà présent", "event_id": previous.id}
    db.scalar(select(TrackingAccount.id).where(TrackingAccount.id == partner_id).with_for_update())
    if not payload.name.strip() or len(payload.category or "") > 120 or len(payload.season or "") > 80:
        raise HTTPException(422)
    if db.scalar(select(TrackingFamily.id).where(TrackingFamily.partner_id == partner_id,
            func.lower(func.trim(TrackingFamily.name)) == func.lower(payload.name.strip()))):
        raise HTTPException(409, "Famille existante")
    family = TrackingFamily(
        id=str(uuid.uuid4()), partner_id=partner_id, name=payload.name.strip(),
        category=payload.category, season=payload.season,
    )
    db.add(family)
    event = append_event(
        db, event_type="FAMILY_CREATED", aggregate_type="family", aggregate_id=family.id,
        actor_partner_id=partner_id, idempotency_key=payload.idempotency_key,
        payload={"family_id": family.id, "name": family.name},
    )
    db.commit()
    return {"id": family.id, "status": "Ajouté", "event_id": event.id}


@router.post("/families/{family_id}/products", status_code=status.HTTP_201_CREATED)
def create_product(
    family_id: str,
    payload: ProductCreate,
    x_partner_id: str = Depends(permit("product.create")),
    db: Session = Depends(get_tracking_db),
):
    family = db.get(TrackingFamily, family_id)
    if family is None:
        raise HTTPException(status_code=404, detail="Famille inconnue")
    if x_partner_id != family.partner_id:
        raise HTTPException(status_code=403, detail="Famille non habilitée")
    require_partner(x_partner_id, db, "producer")
    previous = replay(db, x_partner_id, payload, family_id)
    if previous is not None:
        return {"id": previous.aggregate_id, "status": "Déjà présent", "event_id": previous.id}
    db.scalar(select(TrackingAccount.id).where(TrackingAccount.id == x_partner_id).with_for_update())
    if not payload.name.strip() or len(payload.sku or "") > 120:
        raise HTTPException(422)
    if db.scalar(select(TrackingProduct.id).where(TrackingProduct.family_id == family_id,
            func.lower(func.trim(TrackingProduct.name)) == func.lower(payload.name.strip()))):
        raise HTTPException(409, "Produit existant")
    product = TrackingProduct(
        id=str(uuid.uuid4()), family_id=family_id, name=payload.name.strip(), sku=payload.sku,
    )
    db.add(product)
    event = append_event(
        db, event_type="PRODUCT_CREATED", aggregate_type="product", aggregate_id=product.id,
        actor_partner_id=x_partner_id, idempotency_key=payload.idempotency_key,
        payload={"product_id": product.id, "family_id": family_id, "name": product.name},
    )
    db.commit()
    return {"id": product.id, "status": "Ajouté", "event_id": event.id}


@router.post("/partners/{partner_id}/qr-units", status_code=status.HTTP_201_CREATED)
def create_qr_units(
    partner_id: str,
    payload: QRCreate,
    x_partner_id: str = Depends(permit("qr.create")),
    db: Session = Depends(get_tracking_db),
):
    if x_partner_id != partner_id:
        raise HTTPException(status_code=403, detail="Identité partenaire incohérente")
    require_partner(partner_id, db, "producer")
    owned(db, partner_id, payload.product_id, payload.family_id)
    if payload.product_id is not None and db.get(TrackingProduct, payload.product_id) is None:
        raise HTTPException(status_code=404, detail="Produit inconnu")
    if payload.family_id is not None and db.get(TrackingFamily, payload.family_id) is None:
        raise HTTPException(status_code=404, detail="Famille inconnue")
    previous = replay(db, x_partner_id, payload)
    if previous is not None:
        return {"codes": json.loads(previous.payload_json)["codes"], "status": "Déjà présent", "event_id": previous.id}
    codes = []
    for index in range(payload.count):
        code = payload.code if payload.count == 1 and payload.code else f"TRK-{uuid.uuid4()}"
        if db.scalar(select(TrackingQRUnit).where(TrackingQRUnit.code == code)) is not None:
            raise HTTPException(status_code=409, detail="QR déjà présent")
        unit = TrackingQRUnit(
            id=str(uuid.uuid4()), code=code, qr_type=payload.qr_type,
            product_id=payload.product_id, family_id=payload.family_id,
            created_by=partner_id, status="available",
        )
        db.add(unit)
        codes.append(code)
    event = append_event(
        db, event_type="QR_UNITS_CREATED", aggregate_type="partner", aggregate_id=partner_id,
        actor_partner_id=partner_id, idempotency_key=payload.idempotency_key,
        payload={"codes": codes, "qr_type": payload.qr_type},
    )
    db.commit()
    return {"codes": codes, "status": "Ajouté", "event_id": event.id}


@router.post("/partners/{partner_id}/shipments", status_code=status.HTTP_201_CREATED)
def create_shipment(
    partner_id: str,
    payload: ShipmentCreate,
    x_partner_id: str = Depends(permit("shipment.create")),
    db: Session = Depends(get_tracking_db),
):
    if x_partner_id != partner_id:
        raise HTTPException(status_code=403, detail="Identité partenaire incohérente")
    require_partner(partner_id, db, "producer")
    owned(db, partner_id, payload.product_id)
    recipient = db.get(TrackingAccount, payload.destination_id)
    if not recipient or not recipient.active or recipient.role not in ("store","restaurateur","transformer","wholesaler"):
        raise HTTPException(403)
    store = require_partner(recipient.id, db, recipient.role)
    product = db.get(TrackingProduct, payload.product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Produit inconnu")
    previous = replay(db, x_partner_id, payload)
    if previous is not None:
        return {"id": previous.aggregate_id, "status": "Déjà présent", "expected_count": len(payload.qr_codes), "event_id": previous.id}
    codes = list(dict.fromkeys(payload.qr_codes))
    if len(codes) != len(payload.qr_codes):
        raise HTTPException(status_code=409, detail="QR dupliqué dans l'expédition")
    units = [db.scalar(select(TrackingQRUnit).where(TrackingQRUnit.code == code)) for code in codes]
    if any(unit is None for unit in units):
        raise HTTPException(status_code=422, detail="QR inconnu")
    if any(unit.created_by != partner_id or (unit.family_id and unit.family_id != product.family_id) for unit in units):
        raise HTTPException(403)
    if any(unit.product_id not in (None, payload.product_id) for unit in units):
        raise HTTPException(status_code=422, detail="QR rattaché à un autre produit")
    shipment = TrackingShipment(
        id=str(uuid.uuid4()), producer_id=partner_id, store_id=store.id,
        product_id=product.id, expected_count=len(codes), status="expédié",
    )
    db.add(shipment)
    for code in codes:
        db.add(TrackingShipmentQR(id=str(uuid.uuid4()), shipment_id=shipment.id, qr_code=code))
    event = append_event(
        db, event_type="SHIPMENT_CREATED", aggregate_type="shipment", aggregate_id=shipment.id,
        actor_partner_id=partner_id, idempotency_key=payload.idempotency_key,
        payload={"shipment_id": shipment.id, "store_id": store.id, "product_id": product.id, "qr_codes": codes},
    )
    db.commit()
    return {"id": shipment.id, "status": "Ajouté", "expected_count": shipment.expected_count, "event_id": event.id}


@router.post("/stores/{store_id}/receive", response_model=ReceiveResponse)
def receive_qr(
    store_id: str,
    payload: ReceiveRequest,
    x_partner_id: str = Depends(permit("shipment.receive")),
    db: Session = Depends(get_tracking_db),
):
    if x_partner_id != store_id:
        raise HTTPException(status_code=403, detail="Identité magasin incohérente")
    require_partner(store_id, db)
    previous = replay(db, x_partner_id, payload)
    if previous is not None:
        return _event_response(previous)
    unit = db.scalar(select(TrackingQRUnit).where(TrackingQRUnit.code == payload.qr_code))
    shipment_qr = db.scalar(select(TrackingShipmentQR).where(TrackingShipmentQR.qr_code == payload.qr_code))
    shipment = db.get(TrackingShipment, shipment_qr.shipment_id) if shipment_qr else None
    if unit is None or shipment is None or shipment.store_id != store_id:
        event = append_event(
            db, event_type="RECEIPT_ERROR", aggregate_type="store", aggregate_id=store_id,
            actor_partner_id=store_id, idempotency_key=payload.idempotency_key,
            payload={"status": "Erreur", "qr_code": payload.qr_code, "detail": "QR inconnu ou expédition non destinée à ce magasin"},
        )
        db.commit()
        return _event_response(event)
    existing = db.scalar(
        select(TrackingStockItem).where(
            TrackingStockItem.store_id == store_id,
            TrackingStockItem.qr_code == payload.qr_code,
        )
    )
    if existing is not None:
        event = append_event(
            db, event_type="RECEIPT_DUPLICATE", aggregate_type="shipment", aggregate_id=shipment.id,
            actor_partner_id=store_id, idempotency_key=payload.idempotency_key,
            payload={"status": "Déjà présent", "shipment_id": shipment.id, "qr_code": payload.qr_code, "product_id": shipment.product_id},
        )
        db.commit()
        return _event_response(event)
    db.add(TrackingStockItem(
        id=str(uuid.uuid4()), store_id=store_id, product_id=shipment.product_id,
        qr_code=payload.qr_code, received_at=utc_now(),
    ))
    shipment_qr.received_at = utc_now()
    received_count = len(
        db.scalars(
            select(TrackingShipmentQR).where(
                TrackingShipmentQR.shipment_id == shipment.id,
                TrackingShipmentQR.received_at.is_not(None),
            )
        ).all()
    )
    shipment.status = "réceptionné" if received_count >= shipment.expected_count else "réception_partielle"
    event = append_event(
        db, event_type="RECEIPT_ADDED", aggregate_type="shipment", aggregate_id=shipment.id,
        actor_partner_id=store_id, idempotency_key=payload.idempotency_key,
        payload={"status": "Ajouté", "shipment_id": shipment.id, "qr_code": payload.qr_code, "product_id": shipment.product_id},
    )
    db.commit()
    return _event_response(event)


@router.get("/shipments/{shipment_id}/events")
def shipment_events(
    shipment_id: str,
    x_partner_id: str = Depends(permit("tracking.read")),
    db: Session = Depends(get_tracking_db),
):
    shipment = db.get(TrackingShipment, shipment_id)
    if shipment is None:
        raise HTTPException(status_code=404, detail="Expédition inconnue")
    if x_partner_id not in (shipment.producer_id, shipment.store_id):
        raise HTTPException(status_code=403, detail="Expédition non habilitée")
    events = db.scalars(
        select(TrackingEvent)
        .where(TrackingEvent.aggregate_type == "shipment", TrackingEvent.aggregate_id == shipment_id)
        .order_by(TrackingEvent.occurred_at, TrackingEvent.id)
    ).all()
    return [
        {
            "id": event.id,
            "event_type": event.event_type,
            "actor_partner_id": event.actor_partner_id,
            "idempotency_key": event.idempotency_key,
            "payload": json.loads(event.payload_json),
            "occurred_at": event.occurred_at,
        }
        for event in events
    ]


@router.get("/stores/{store_id}/stock")
def store_stock(
    store_id: str,
    x_partner_id: str = Depends(permit("stock.read")),
    db: Session = Depends(get_tracking_db),
):
    if x_partner_id != store_id:
        raise HTTPException(status_code=403, detail="Identité magasin incohérente")
    require_partner(store_id, db)
    items = db.scalars(
        select(TrackingStockItem).where(TrackingStockItem.store_id == store_id).order_by(TrackingStockItem.received_at)
    ).all()
    return [
        {"id": item.id, "product_id": item.product_id, "qr_code": item.qr_code, "received_at": item.received_at}
        for item in items
    ]


# Mounted by the existing Tracking router. No dependency on JN.
from app.routers.tracking_professional import router as professional_router
from app.routers.tracking_registration import router as registration_router
from app.routers.tracking_analytics043 import router as analytics_router

router.include_router(professional_router)
router.include_router(registration_router)
router.include_router(analytics_router)
