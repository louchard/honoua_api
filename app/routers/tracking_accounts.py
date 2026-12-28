"""Tracking isolated account sessions."""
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
    "producer": {"family.create", "product.create", "lot.create", "harvest.create", "qr.create", "shipment.create", "tracking.read"},
    "transformer": {
        "shipment.receive",
        "stock.read",
        "ingredient.create", "transformation.receive",
        "transformation.create",
        "qr.create_after_reconditioning",
        "tracking.read",
    },
    "wholesaler": {"shipment.create", "palette.client", "shipment.receive", "stock.read", "tracking.read"},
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



from fastapi import Request, Response
from pydantic import SecretStr
from sqlalchemy import String, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base_class import Base
from app.models.tracking_mvp import TrackingPartner


class Credential(Base):
    __tablename__ = "tracking_008_credentials"
    account_id: Mapped[str] = mapped_column(ForeignKey(TrackingAccount.id), primary_key=True)
    digest: Mapped[str] = mapped_column(String(200))


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=3,
                          maxmem=67108864, dklen=32)


def provision(db, role, name, store=None):
    if role not in ROLE_ACTIONS:
        raise ValueError(role)
    aid = str(uuid.uuid4())
    org = str(uuid.uuid4())
    site = aid if role == "store" else None
    if role == "director_jn":
        if not store or store.role != "store":
            raise ValueError("Magasin requis")
        org, site = store.organization_id, store.store_id
    else:
        db.add(TrackingOrganization(id=org, name=name, organization_type=role))
        db.add(TrackingPartner(id=aid, name=name, role=role, store_id=site))
    account = TrackingAccount(id=aid, organization_id=org, role=role,
                              display_name=name, store_id=site)
    db.add(account)
    db.flush()
    password = secrets.token_urlsafe(24)
    salt = os.urandom(16)
    db.add(Credential(account_id=aid, digest=(salt+derive(password,salt)).hex()))
    db.flush()
    return account, password


class Login(BaseModel, extra="forbid"):
    account_id: str = Field(max_length=36)
    password: SecretStr = Field(max_length=128)


@router.post("/sessions", status_code=201)
def login(payload: Login, request: Request, response: Response, db: Session = Depends(get_accounts_db)):
    cred = db.get(Credential, payload.account_id)
    raw = bytes.fromhex(cred.digest) if cred else os.urandom(48)
    valid = secrets.compare_digest(raw[16:], derive(payload.password.get_secret_value(), raw[:16]))
    account = db.get(TrackingAccount, payload.account_id)
    if not valid or not cred or not account or not account.active:
        raise HTTPException(401, "Connexion refusée")
    role = validated_account(account, request, db).role
    token = secrets.token_urlsafe(32)
    db.add(TrackingSession(id=str(uuid.uuid4()), token_hash=hash_token(token),
                            account_id=account.id, expires_at=utc_now()+timedelta(hours=1)))
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"token": token, "expires_in": 3600, "role": role}


def identity(request: Request, db: Session = Depends(get_accounts_db)):
    a = current_account(request.headers.get("authorization"), db)
    return validated_account(a, request, db)


def validated_account(a: TrackingAccount, request: Request, db: Session):
    if any(h in request.headers for h in ("x-role", "x-honoua-role", "x-user-role", "role")) or "role" in request.query_params:
        raise HTTPException(403)
    org = db.get(TrackingOrganization, a.organization_id)
    if not org or a.role not in ROLE_ACTIONS or "x-partner-id" in request.headers:
        raise HTTPException(403)
    if a.role == "director_jn":
        site = db.get(TrackingAccount, a.store_id) if a.store_id else None
        if not site or site.role != "store" or site.organization_id != org.id:
            raise HTTPException(403)
    elif a.role != org.organization_type or (a.role=="store" and a.store_id != a.id):
        raise HTTPException(403)
    return a


def permit(action):
    def resolve(a=Depends(identity)):
        if action not in ROLE_ACTIONS[a.role]:
            raise HTTPException(403)
        return a.store_id if a.role == "director_jn" else a.id
    return resolve


@router.get("/me")
def me(response: Response, a=Depends(identity)):
    response.headers["Cache-Control"] = "no-store"
    return {"id": a.id, "role": a.role, "display_name": a.display_name,
            "permissions": sorted(ROLE_ACTIONS[a.role])}


@router.delete("/sessions/current", status_code=204)
def logout(request: Request, a=Depends(identity), db: Session=Depends(get_accounts_db)):
    db.scalar(select(TrackingSession).where(TrackingSession.token_hash ==
              hash_token(request.headers["authorization"][7:].strip()))).revoked_at = utc_now()
    db.commit()
    return Response(status_code=204)


class Check(BaseModel, extra="forbid"):
    action: str


@router.post("/permissions/check")
def check(payload: Check, a=Depends(identity)):
    if payload.action not in ROLE_ACTIONS[a.role]:
        raise HTTPException(403)
    return {"allowed": True, "scope": "role_only"}


class StoreDestination(BaseModel):
    id: str
    display_name: str
    role: Literal["store"]


@router.get("/destinations", response_model=list[StoreDestination])
def destinations(
    response: Response,
    actor: TrackingAccount = Depends(identity),
    db: Session = Depends(get_accounts_db),
):
    if actor.role != "producer":
        raise HTTPException(403)
    response.headers["Cache-Control"] = "no-store"
    account = TrackingAccount
    statement = (
        select(account.id, account.display_name, account.role)
        .join(TrackingOrganization, TrackingOrganization.id == account.organization_id)
        .join(TrackingPartner, TrackingPartner.id == account.id)
        .where(
            account.active.is_(True),
            account.role == "store",
            account.store_id == account.id,
            TrackingOrganization.organization_type == "store",
            TrackingPartner.role == "store",
            TrackingPartner.store_id == account.store_id,
        )
        .order_by(account.display_name, account.id)
    )
    return db.execute(statement).mappings().all()
