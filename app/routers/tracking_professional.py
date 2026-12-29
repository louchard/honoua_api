"""Tracking 030. Private invitations, existing phase1 bearer and catalogue."""

import json
import os
import uuid
import re
from typing import Annotated, Literal
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.routing import APIRoute
from fastapi.exceptions import RequestValidationError
from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    TypeAdapter,
)
from sqlalchemy import select, text, func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.routers import tracking_accounts as a
from app.models.tracking_mvp import TrackingFamily as F, TrackingProduct as P

FIELDS = {
    "producer": "production_type",
    "wholesaler": "distribution_area",
    "transformer": "process_type",
    "restaurateur": "cuisine_type",
    "store": "store_format",
}
Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=200,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]


class SafeRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def safe(request):
            try:
                response = await handler(request)
            except RequestValidationError:
                raise HTTPException(422, "Données invalides") from None
            except IntegrityError:
                raise HTTPException(409, "Conflit de données") from None
            response.headers["Cache-Control"] = "no-store"
            return response

        return safe


router = APIRouter(
    prefix="/phase4", route_class=SafeRoute, tags=["tracking-professional"]
)
DB = Annotated[Session, Depends(a.get_accounts_db)]
Actor = Annotated[a.TrackingAccount, Depends(a.identity)]


class Profile(BaseModel, extra="forbid"):
    display_name: Name
    legal_name: Name
    activity: Name
    locality: Name = Field(max_length=150)
    specifics: dict[str, Name] = Field(min_length=1, max_length=1)


class Registration(Profile):
    email: EmailStr
    business_id: str = Field(max_length=64)
    password: SecretStr = Field(min_length=12, max_length=128)
    invitation: SecretStr = Field(max_length=2048)


class EmailLogin(BaseModel, extra="forbid"):
    email: EmailStr
    password: SecretStr = Field(max_length=128)


def cipher():
    try:
        return Fernet(os.environ["TRACKING_030_INVITE_KEY"].encode())
    except (KeyError, ValueError):
        raise HTTPException(503, "Invitations indisponibles") from None


def business(value):
    value = re.sub(r"[ .-]", "", value.strip()).upper()
    if not re.fullmatch("[A-Z0-9]{6,64}", value):
        raise HTTPException(422, "Identifiant professionnel invalide")
    return value


def issue(role, email, business_id):
    if role not in FIELDS:
        raise ValueError("Rôle non admis")
    data = [
        "tracking030",
        str(uuid.uuid4()),
        role,
        str(TypeAdapter(EmailStr).validate_python(email)).lower(),
        business(business_id),
    ]
    return cipher().encrypt(json.dumps(data).encode()).decode()


def details(profile, role):
    if role not in FIELDS:
        raise HTTPException(403)
    if set(profile.specifics) != {FIELDS[role]}:
        raise HTTPException(422, "Activité incompatible")
    return dict(
        legal=profile.legal_name,
        activity=profile.activity,
        locality=profile.locality,
        specifics=json.dumps(profile.specifics),
    )


def deny_override(request):
    if any(
        h in request.headers
        for h in ("x-role", "x-partner-id", "x-user-role", "role", "x-honoua-role")
    ) or any(
        k in request.query_params
        for k in ("role", "store_id", "organization_id", "actor_id")
    ):
        raise HTTPException(403)


@router.post("/accounts", status_code=201)
def register(payload: Registration, request: Request, db: DB):
    deny_override(request)
    try:
        tag, nonce, role, email, bid = json.loads(
            cipher().decrypt(payload.invitation.get_secret_value().encode(), ttl=86400)
        )
    except (InvalidToken, ValueError, TypeError):
        raise HTTPException(403, "Invitation refusée") from None
    if (
        tag != "tracking030"
        or role not in FIELDS
        or email != payload.email.lower()
        or bid != business(payload.business_id)
    ):
        raise HTTPException(403, "Invitation refusée")
    fields = details(payload, role)
    pw = payload.password.get_secret_value()
    if not pw.strip() or len(set(pw)) < 5:
        raise HTTPException(422, "Mot de passe insuffisant")
    if db.scalar(
        select(a.TrackingAccount.id).where(func.lower(a.TrackingAccount.email) == email)
    ):
        raise HTTPException(409, "Conflit de données")
    account, _ = a.provision(db, role, payload.display_name)
    account.email = email
    salt = os.urandom(16)
    db.get(a.Credential, account.id).digest = (salt + a.derive(pw, salt)).hex()
    db.execute(
        text(
            """INSERT INTO tracking_professional_030
        (account_id,email,business_id,legal_name,activity,locality,specifics,invitation_id)
        VALUES(:id,:email,:bid,:legal,:activity,:locality,cast(:specifics as jsonb),cast(:nonce as uuid))"""
        ),
        dict(id=account.id, email=email, bid=bid, nonce=nonce, **fields),
    )
    result = dict(id=account.id, role=role, display_name=account.display_name)
    db.commit()
    return result


@router.post("/sessions", status_code=201)
def email_login(payload: EmailLogin, request: Request, response: Response, db: DB):
    aid = db.scalar(
        text("SELECT account_id FROM tracking_professional_030 WHERE email=:email"),
        dict(email=payload.email.lower()),
    )
    return a.login(
        a.Login(account_id=aid or "", password=payload.password), request, response, db
    )


def profile_of(actor, db):
    if actor.role not in FIELDS:
        raise HTTPException(403)
    data = (
        db.execute(
            text(
                """SELECT email,business_id,legal_name,activity,locality,specifics,publication
        FROM tracking_professional_030 WHERE account_id=:id"""
            ),
            dict(id=actor.id),
        )
        .mappings()
        .first()
    )
    if not data:
        raise HTTPException(404, "Profil professionnel absent")
    return dict(
        data,
        id=actor.id,
        role=actor.role,
        display_name=actor.display_name,
        source="declared",
    )


@router.get("/profile")
def profile(actor: Actor, db: DB):
    return profile_of(actor, db)


@router.put("/profile")
def edit(payload: Profile, actor: Actor, db: DB):
    profile_of(actor, db)
    fields = details(payload, actor.role)
    db.execute(
        text(
            """UPDATE tracking_professional_030 SET legal_name=:legal,activity=:activity,
        locality=:locality,specifics=cast(:specifics as jsonb),publication=NULL WHERE account_id=:id"""
        ),
        dict(id=actor.id, **fields),
    )
    actor.display_name = payload.display_name
    db.get(a.TrackingPartner, actor.id).name = payload.display_name
    db.get(a.TrackingOrganization, actor.organization_id).name = payload.display_name
    db.commit()
    return profile_of(actor, db)


class Publish(BaseModel, extra="forbid"):
    visible: bool = Field(strict=True)
    show_activity: bool = Field(False, strict=True)
    product_ids: list[str] = Field(default_factory=list, max_length=100)


@router.put("/publication")
def publish(payload: Publish, actor: Actor, db: DB):
    data = profile_of(actor, db)
    if payload.product_ids and actor.role != "producer":
        raise HTTPException(403)
    products = db.scalars(
        select(P.name)
        .join(F, F.id == P.family_id)
        .where(F.partner_id == actor.id, P.id.in_(payload.product_ids))
        .order_by(P.name)
    ).all()
    if len(products) != len(payload.product_ids):
        raise HTTPException(403)
    snapshot = dict(
        display_name=actor.display_name,
        role=actor.role,
        source="declared",
        products=products,
    )
    if payload.show_activity:
        snapshot["activity"] = data["activity"]
    db.execute(
        text(
            "UPDATE tracking_professional_030 SET publication=cast(:v as jsonb) WHERE account_id=:id"
        ),
        dict(v=json.dumps(snapshot) if payload.visible else None, id=actor.id),
    )
    db.commit()
    return {"visible": payload.visible}


class PublicProfile(BaseModel):
    display_name: str
    role: str
    activity: str | None = None
    products: list[str]
    source: Literal["declared"]


@router.get(
    "/public/{account_id}",
    response_model=PublicProfile,
    response_model_exclude_none=True,
)
def public(account_id: str, db: DB):
    result = db.scalar(
        text("""SELECT p.publication FROM tracking_professional_030 p
        JOIN tracking_phase1_accounts a ON p.account_id=a.id
        WHERE a.active AND a.id=:id AND a.role=p.publication->>'role'"""),
        dict(id=account_id),
    )
    if not result:
        raise HTTPException(404)
    return result


def producer(actor: Actor):
    if actor.role != "producer":
        raise HTTPException(403)
    return actor.id


Owner = Annotated[str, Depends(producer)]


class Label(BaseModel, extra="forbid"):
    name: Name = Field(max_length=120)


@router.get("/catalog")
def catalog(owner: Owner, db: DB, q: str = ""):
    cats = (
        db.execute(
            text(
                "SELECT id,name FROM tracking_categories_030 WHERE owner_id=:o ORDER BY name"
            ),
            dict(o=owner),
        )
        .mappings()
        .all()
    )
    families = (
        db.execute(
            select(F.id, F.name, F.category, F.season)
            .where(F.partner_id == owner)
            .order_by(F.name)
        )
        .mappings()
        .all()
    )
    products = (
        db.execute(
            select(P.id, P.name, P.family_id, P.sku)
            .join(F, F.id == P.family_id)
            .where(F.partner_id == owner)
            .order_by(P.name)
        )
        .mappings()
        .all()
    )

    def matches(rows):
        return [dict(row) for row in rows if q.casefold() in row.name.casefold()]

    return dict(
        categories=matches(cats), families=matches(families), products=matches(products)
    )


def lock(db, owner):
    db.execute(
        select(a.TrackingAccount.id)
        .where(a.TrackingAccount.id == owner)
        .with_for_update()
    )


@router.post("/categories", status_code=201)
def category(payload: Label, owner: Owner, db: DB):
    return save_category(payload, owner, db, None)


@router.put("/categories/{cid}")
def rename(cid: str, payload: Label, owner: Owner, db: DB):
    return save_category(payload, owner, db, cid)


def save_category(payload, owner, db, cid):
    lock(db, owner)
    rows = db.execute(
        text("SELECT id,name FROM tracking_categories_030 WHERE owner_id=:o"),
        dict(o=owner),
    ).all()
    if any(x.name.casefold() == payload.name.casefold() and x.id != cid for x in rows):
        raise HTTPException(409)
    if cid is None:
        cid = str(uuid.uuid4())
        db.execute(
            text("INSERT INTO tracking_categories_030 VALUES(:id,:o,:n)"),
            dict(id=cid, o=owner, n=payload.name),
        )
    else:
        old = next((x.name for x in rows if x.id == cid), None)
        if old is None:
            raise HTTPException(403)
        db.execute(
            text(
                "UPDATE tracking_categories_030 SET name=:n WHERE id=:id AND owner_id=:o"
            ),
            dict(id=cid, o=owner, n=payload.name),
        )
        for family in db.scalars(
            select(F).where(F.partner_id == owner, F.category == old)
        ):
            family.category = payload.name
    db.commit()
    return dict(id=cid, name=payload.name)


class FamilyEdit(BaseModel, extra="forbid"):
    name: Name
    category: Name | None = Field(None, max_length=120)
    season: Name | None = Field(None, max_length=80)


class ProductEdit(BaseModel, extra="forbid"):
    name: Name
    sku: Name | None = Field(None, max_length=120)


@router.put("/families/{fid}")
def family(fid: str, payload: FamilyEdit, owner: Owner, db: DB):
    lock(db, owner)
    f = db.get(F, fid)
    if not f or f.partner_id != owner:
        raise HTTPException(403)
    if db.scalar(
        select(F.id).where(
            F.partner_id == owner,
            F.id != fid,
            func.lower(F.name) == func.lower(payload.name),
        )
    ):
        raise HTTPException(409)
    f.name, f.season, f.category = payload.name, payload.season, payload.category
    db.commit()
    return dict(id=fid)


@router.put("/products/{pid}")
def product(pid: str, payload: ProductEdit, owner: Owner, db: DB):
    lock(db, owner)
    p = db.get(P, pid)
    if not p or db.get(F, p.family_id).partner_id != owner:
        raise HTTPException(403)
    if db.scalar(
        select(P.id).where(
            P.family_id == p.family_id,
            P.id != pid,
            func.lower(P.name) == func.lower(payload.name),
        )
    ):
        raise HTTPException(409)
    p.name, p.sku = payload.name, payload.sku
    db.commit()
    return dict(id=pid)
