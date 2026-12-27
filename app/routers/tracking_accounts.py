"""Phase 1 Tracking accounts, sessions and server-side permissions.

Provisioning and session issuance are deliberately test-only: they require
TRACKING_PHASE1_PROVISIONING_KEY and are not an identity-provider integration.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import uuid
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tracking_accounts import (
    TrackingAccount,
    TrackingOrganization,
    TrackingSession,
    utc_now,
)

router = APIRouter(prefix="/tracking/phase1", tags=["tracking-phase1-accounts"])

Roles = Literal[
    "producer",
    "transformer",
    "wholesaler",
    "store",
    "restaurateur",
    "director_jn",
]

ROLE_ACTIONS: dict[str, set[str]] = {
    "producer": {"harvest.create", "qr.create", "shipment.create", "tracking.read"},
    "transformer": {
        "shipment.receive",
        "stock.read",
        "transformation.receive",
        "transformation.create",
        "qr.create_after_reconditioning",
        "tracking.read",
    },
    "wholesaler": {"shipment.receive", "stock.read", "tracking.read"},
    "store": {"shipment.receive", "stock.read", "tracking.read"},
    "restaurateur": {"shipment.receive", "stock.read", "tracking.read"},
    "director_jn": {"tracking.read"},
}


def get_accounts_db():
    from app.main import SessionLocal

    if SessionLocal is None:
        raise HTTPException(status_code=503, detail="Tracking DB not configured")
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def require_provisioning_key(x_phase1_provisioning_key: str | None) -> None:
    expected = os.getenv("TRACKING_PHASE1_PROVISIONING_KEY", "").strip()
    if not expected or x_phase1_provisioning_key != expected:
        raise HTTPException(status_code=403, detail="Provisioning phase 1 non autorisé")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def current_account(
    authorization: str | None,
    db: Session,
) -> TrackingAccount:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Session Bearer requise")
    token = authorization[7:].strip()
    session = db.scalar(
        select(TrackingSession).where(TrackingSession.token_hash == hash_token(token))
    )
    now = utc_now()
    if session is None or session.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Session invalide ou expirée")
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=now.tzinfo)
    if expires_at <= now:
        raise HTTPException(status_code=401, detail="Session invalide ou expirée")
    account = db.get(TrackingAccount, session.account_id)
    if account is None or not account.active:
        raise HTTPException(status_code=403, detail="Compte inactif ou inconnu")
    return account


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    organization_type: str = Field(min_length=1, max_length=40)


class AccountCreate(BaseModel):
    organization_id: str
    display_name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    role: Roles
    store_id: str | None = Field(default=None, max_length=100)


class SessionCreate(BaseModel):
    account_id: str
    ttl_minutes: int = Field(default=60, ge=5, le=1440)


class PermissionCheck(BaseModel):
    action: str = Field(min_length=3, max_length=100)
    store_id: str | None = Field(default=None, max_length=100)
    reconditioned: bool = False


@router.post("/organizations", status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreate,
    x_phase1_provisioning_key: str | None = Header(default=None, alias="X-Phase1-Provisioning-Key"),
    db: Session = Depends(get_accounts_db),
):
    require_provisioning_key(x_phase1_provisioning_key)
    organization = TrackingOrganization(
        id=str(uuid.uuid4()),
        name=payload.name,
        organization_type=payload.organization_type,
    )
    db.add(organization)
    db.commit()
    return {
        "id": organization.id,
        "name": organization.name,
        "organization_type": organization.organization_type,
    }


@router.post("/accounts", status_code=status.HTTP_201_CREATED)
def create_account(
    payload: AccountCreate,
    x_phase1_provisioning_key: str | None = Header(default=None, alias="X-Phase1-Provisioning-Key"),
    db: Session = Depends(get_accounts_db),
):
    require_provisioning_key(x_phase1_provisioning_key)
    organization = db.get(TrackingOrganization, payload.organization_id)
    if organization is None:
        raise HTTPException(status_code=404, detail="Organisation inconnue")
    if payload.role == "store" and not payload.store_id:
        raise HTTPException(status_code=422, detail="store_id requis pour un magasin")
    account = TrackingAccount(
        id=str(uuid.uuid4()),
        organization_id=payload.organization_id,
        display_name=payload.display_name,
        email=payload.email,
        role=payload.role,
        store_id=payload.store_id,
    )
    db.add(account)
    db.commit()
    return {
        "id": account.id,
        "organization_id": account.organization_id,
        "display_name": account.display_name,
        "role": account.role,
        "store_id": account.store_id,
    }


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def create_session(
    payload: SessionCreate,
    x_phase1_provisioning_key: str | None = Header(default=None, alias="X-Phase1-Provisioning-Key"),
    db: Session = Depends(get_accounts_db),
):
    require_provisioning_key(x_phase1_provisioning_key)
    account = db.get(TrackingAccount, payload.account_id)
    if account is None or not account.active:
        raise HTTPException(status_code=404, detail="Compte inconnu ou inactif")
    raw_token = secrets.token_urlsafe(32)
    session = TrackingSession(
        id=str(uuid.uuid4()),
        account_id=account.id,
        token_hash=hash_token(raw_token),
        expires_at=utc_now() + timedelta(minutes=payload.ttl_minutes),
    )
    db.add(session)
    db.commit()
    return {"session_id": session.id, "account_id": account.id, "token": raw_token}


@router.get("/me")
def get_me(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_accounts_db),
):
    account = current_account(authorization, db)
    return {
        "id": account.id,
        "organization_id": account.organization_id,
        "display_name": account.display_name,
        "role": account.role,
        "store_id": account.store_id,
    }


@router.post("/permissions/check")
def check_permission(
    payload: PermissionCheck,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_accounts_db),
):
    account = current_account(authorization, db)
    if payload.store_id is not None and account.store_id not in (None, payload.store_id):
        raise HTTPException(status_code=403, detail="Isolation store_id refusée")
    if payload.action == "qr.create_after_reconditioning" and not payload.reconditioned:
        raise HTTPException(status_code=403, detail="Nouveau QR requis seulement après reconditionnement")
    if payload.action not in ROLE_ACTIONS.get(account.role, set()):
        raise HTTPException(status_code=403, detail="Action interdite pour ce rôle")
    return {"allowed": True, "role": account.role, "action": payload.action}
