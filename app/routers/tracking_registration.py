"""039. Private onboarding, complete profile and opt-in public projection."""

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import text

from app import tracking_catalog039 as catalog
from app import tracking_invitations as inv
from app.routers import tracking_accounts as a
from app.routers import tracking_professional as base
from app.routers.tracking_professional import DB, Actor
from app.schemas import tracking_registration as s


def guard(request: Request, db: DB):
    base.deny_override(request)
    if request.query_params or any(
        h in request.headers
        for h in (
            "x-actor-id",
            "x-account-id",
            "x-store-id",
            "x-organization-id",
            "x-honoua-user-id",
        )
    ):
        raise HTTPException(403, "Contexte imposé interdit")
    try:
        inv.check_database(db)
    except inv.Unavailable:
        raise HTTPException(503, "Tracking indisponible") from None


router = APIRouter(
    prefix="/phase5",
    tags=["tracking-registration-039"],
    route_class=base.SafeRoute,
    dependencies=[Depends(guard)],
)


def compare(expected, current):
    if current != expected:
        raise HTTPException(409, "Version obsolète, relire avant modification")


def draft(db, iid, role):
    row = db.execute(
        text("""SELECT revision,blocks FROM tracking_039.drafts
        WHERE invitation_id=CAST(:iid AS uuid)"""),
        {"iid": iid},
    ).first()
    return dict(
        role=role,
        revision=row.revision if row else None,
        blocks=row.blocks if row else {},
    )


@router.post(
    "/draft/open", response_model=s.DraftResponse, response_model_exclude_unset=True
)
def open_draft(payload: s.Proof, db: DB):
    _, iid, role = base.invitation_identity(payload, db, redeem=False)
    return draft(db, iid, role)


@router.put("/draft", response_model=s.DraftResponse, response_model_exclude_unset=True)
def save_draft(payload: s.SaveDraft, db: DB):
    _, iid, role = base.invitation_identity(payload, db, redeem=False)
    catalog.validate_selection(payload.blocks.catalog, role, complete=False)
    stored = draft(db, iid, role)
    blocks = payload.blocks.model_dump(mode="json", exclude_none=True)
    if stored["blocks"] == blocks:
        return stored
    compare(payload.revision, stored["revision"])
    db.execute(
        text("""INSERT INTO tracking_039.drafts (invitation_id,blocks)
        VALUES(CAST(:iid AS uuid),CAST(:data AS jsonb))
        ON CONFLICT(invitation_id) DO UPDATE SET revision=gen_random_uuid(), blocks=excluded.blocks
    """),
        dict(iid=iid, data=json.dumps(blocks)),
    )
    result = draft(db, iid, role)
    db.commit()
    return result


@router.post("/draft/abandon", status_code=204)
def abandon(payload: s.Revision, db: DB):
    _, iid, role = base.invitation_identity(payload, db, redeem=False)
    current = draft(db, iid, role)
    if current["revision"] is not None:
        compare(payload.revision, current["revision"])
        db.execute(
            text(
                "DELETE FROM tracking_039.drafts WHERE invitation_id=CAST(:iid AS uuid)"
            ),
            {"iid": iid},
        )
    db.commit()


def common(profile, role, email):
    if role not in base.FIELDS:
        raise HTTPException(403)
    catalog.validate_selection(profile.catalog, role, complete=True)
    visibility = profile.visibility
    if visibility.public_contact and visibility.public_contact.lower() == email.lower():
        raise HTTPException(422, "Utiliser un contact public distinct")
    area = catalog.key(visibility.public_area or "")
    if area and catalog.key(profile.address.street) in area:
        raise HTTPException(422, "Adresse opérationnelle privée")
    subtype = profile.activity.service_type
    return dict(
        legal=profile.identity.legal_name,
        activity=profile.activity.activity,
        locality=profile.address.locality,
        specifics=json.dumps({base.FIELDS[role]: subtype} if subtype else {}),
    )


def publication(profile, role):
    if not profile.visibility.visible:
        return None
    items = []
    for row in profile.catalog:
        if row.show_product:
            items.append(
                s.PublicItem(
                    product=row.product,
                    variety=row.variety if row.show_variety else None,
                    months=row.months if row.show_months else None,
                )
            )
    view = s.PublicProfile(
        display_name=profile.identity.display_name,
        role=role,
        activity=profile.activity.activity,
        source="declared",
        items=items,
        public_area=profile.visibility.public_area,
        public_contact=profile.visibility.public_contact,
    )
    # 030 continues to filter responses through its own narrower output model.
    return json.dumps(
        dict(view.model_dump(exclude_none=True), products=[i.product for i in items])
    )


def persist(db, actor, profile):
    private = dict(
        responsible=profile.identity.model_dump(exclude={"display_name", "legal_name"}),
        position=profile.activity.position,
        address=profile.address.model_dump(),
        logistics=profile.logistics.model_dump(),
    )
    db.execute(
        text("""INSERT INTO tracking_039.details AS d(account_id,private_fields)
        VALUES(:id,CAST(:private AS jsonb))
        ON CONFLICT(account_id) DO UPDATE SET private_fields=excluded.private_fields,
          coordinates=CASE WHEN d.private_fields->'address'=excluded.private_fields->'address'
            THEN d.coordinates ELSE NULL END,revision=gen_random_uuid()
        """),
        dict(id=actor.id, private=json.dumps(private)),
    )
    if actor.role == "producer":
        catalog.replace_selection(db, actor.id, profile.catalog)
    db.execute(
        text("""UPDATE tracking_professional_030 SET publication=CAST(:view AS jsonb)
        WHERE account_id=:id"""),
        dict(id=actor.id, view=publication(profile, actor.role)),
    )


@router.post("/accounts", status_code=201, response_model=s.Created)
def register(payload: s.Registration, db: DB):
    bid, iid, role = base.invitation_identity(payload, db, redeem=False)
    compare(payload.revision, draft(db, iid, role)["revision"])
    fields = common(payload.profile, role, payload.email)
    # Same row lock, same transaction. Consumption also removes the draft.
    base.invitation_identity(payload, db)
    account = base.create_account(db, payload, bid, iid, role, fields)
    db.flush()
    persist(db, account, payload.profile)
    result = dict(id=account.id, role=role, display_name=account.display_name)
    db.commit()
    return result


def read_private(actor, db):
    core = base.profile_of(actor, db)
    extra = db.execute(
        text("""SELECT revision,private_fields,coordinates FROM tracking_039.details
        WHERE account_id=:id"""),
        dict(id=actor.id),
    ).first()
    if not extra:
        return dict(complete=False, revision=None, legacy=core)
    data = extra.private_fields
    address = data["address"]
    coords = extra.coordinates if address["locality"] == core["locality"] else None
    address["locality"] = core["locality"]
    view = core["publication"] or {}
    selected = catalog.read_selection(db, actor.id) if actor.role == "producer" else []
    # A legacy edit can unpublish or change the snapshot. Never opt a renamed
    # or withdrawn item back in just because the user edits another field.
    for row in selected:
        if not view or row["product"] not in view.get("products", []):
            row.update(show_product=False, show_variety=False, show_months=False)
        elif "items" not in view:
            row.update(show_variety=False, show_months=False)
    fields = dict(
        identity=dict(
            display_name=actor.display_name,
            legal_name=core["legal_name"],
            **data["responsible"],
        ),
        address=address,
        activity=dict(
            position=data["position"],
            activity=core["activity"],
            service_type=core["specifics"].get(base.FIELDS[actor.role]),
        ),
        logistics=data["logistics"],
        catalog=selected,
        visibility=dict(
            visible=bool(view),
            public_area=view.get("public_area"),
            public_contact=view.get("public_contact"),
        ),
    )
    # The 030 editor accepts uncategorised families and free-text localities.
    # Return a recoverable form if those edits no longer satisfy 039.
    try:
        s.Profile.model_validate(fields)
    except ValidationError:
        return dict(
            complete=False,
            revision=extra.revision,
            legacy=core,
            incomplete_profile=fields,
        )
    return dict(
        complete=True,
        revision=extra.revision,
        id=actor.id,
        role=actor.role,
        source="declared",
        business_id=core["business_id"],
        email=core["email"],
        profile=fields,
        coordinates=coords,
    )


def locked(actor, db):
    if actor.role not in base.FIELDS:
        raise HTTPException(403)
    scope = (actor.organization_id, actor.role, actor.store_id)
    db.refresh(actor, with_for_update=True)
    if not actor.active or scope != (actor.organization_id, actor.role, actor.store_id):
        raise HTTPException(403)
    # Also serialize with 030 publication and profile edits.
    db.execute(
        text(
            "SELECT account_id FROM tracking_professional_030 WHERE account_id=:id FOR UPDATE"
        ),
        dict(id=actor.id),
    )
    return read_private(actor, db)


@router.get(
    "/profile",
    response_model=s.PrivateProfile | s.Pending,
    response_model_exclude_unset=True,
)
def profile(actor: Actor, db: DB):
    return locked(actor, db)


@router.put("/profile", response_model=s.PrivateProfile)
def update(payload: s.Update, actor: Actor, db: DB):
    current = locked(actor, db)
    compare(payload.revision, current["revision"])
    p = payload.profile
    fields = common(p, actor.role, current.get("legacy", current)["email"])
    actor.display_name = p.identity.display_name
    db.get(a.TrackingPartner, actor.id).name = actor.display_name
    db.get(a.TrackingOrganization, actor.organization_id).name = actor.display_name
    db.execute(
        text("""UPDATE tracking_professional_030 SET legal_name=:legal,activity=:activity,
        locality=:locality,specifics=cast(:specifics AS jsonb) WHERE account_id=:id"""),
        dict(id=actor.id, **fields),
    )
    db.flush()
    persist(db, actor, p)
    result = read_private(actor, db)
    db.commit()
    return result


@router.put("/profile/coordinates", response_model=s.PrivateProfile)
def confirm(payload: s.Coordinates, actor: Actor, db: DB):
    current = locked(actor, db)
    compare(payload.revision, current["revision"])
    if not current["complete"]:
        raise HTTPException(409, "Profil à compléter")
    point = dict(
        latitude=payload.latitude,
        longitude=payload.longitude,
        source="partner_confirmed",
    )
    db.execute(
        text("""UPDATE tracking_039.details SET coordinates=cast(:point AS jsonb),
        revision=gen_random_uuid() WHERE account_id=:id"""),
        dict(id=actor.id, point=json.dumps(point)),
    )
    result = read_private(actor, db)
    db.commit()
    return result


@router.get(
    "/public/{account_id}",
    response_model=s.PublicProfile,
    response_model_exclude_none=True,
)
def public(account_id: str, db: DB):
    view = base.public(account_id, db)
    if "items" not in view:
        view["items"] = [{"product": name} for name in view.get("products", [])]
    return view
