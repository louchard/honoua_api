"""Tracking 035. One invitation registry for the private CLI and account creation."""

import hashlib
import hmac
import json
import os
import re
import secrets
import uuid

from pydantic import EmailStr, TypeAdapter
from sqlalchemy import text

DATABASE = "honoua_tracking_mvp_postgres"
DB_ROLES = {
    "producer": "producteur",
    "wholesaler": "grossiste",
    "transformer": "transformateur",
    "restaurateur": "restaurateur",
    "store": "magasin",
}
API_ROLES = {db_role: role for role, db_role in DB_ROLES.items()}
EMAIL = TypeAdapter(EmailStr)


class Unavailable(Exception):
    pass


class Refused(Exception):
    pass


class Consumed(Exception):
    pass


def check_database(db):
    if db.scalar(text("SELECT current_database()")) != DATABASE:
        raise Unavailable()


def pepper():
    key = os.environ.get("TRACKING_INVITATION_PEPPER", "").encode()
    if len(key) < 32 or key.strip() != key:
        raise Unavailable()
    return key


def business_id(value):
    normalized = re.sub(r"[ .-]", "", value.strip()).upper()
    if not re.fullmatch("[A-Z0-9]{6,64}", normalized):
        raise ValueError("Invalid business ID")
    return normalized


def mac(key, *parts):
    data = json.dumps(parts, separators=(",", ":")).encode()
    return hmac.new(key, data, hashlib.sha256).hexdigest()


def invitation_id(batch, role):
    return str(uuid.uuid5(uuid.UUID(batch), "honoua/035/" + role))


def binding(key, iid, role, email, bid):
    return mac(key, "035/identity", iid, role, email.lower(), business_id(bid))


def issue(db, batch, role, email, bid):
    """Caller owns the transaction. A replay never reissues or extends a token."""
    if role not in DB_ROLES:
        raise ValueError("Invalid partner role")
    check_database(db)
    key = pepper()
    email = str(EMAIL.validate_python(email)).lower()
    bid = business_id(bid)
    iid = invitation_id(batch, role)
    metadata = {
        "source": "035",
        "batch": batch,
        "binding": binding(key, iid, role, email, bid),
    }
    args = {"iid": iid, "role": DB_ROLES[role], "metadata": json.dumps(metadata)}
    raw = secrets.token_urlsafe(32)
    created = db.scalar(
        text("""
        INSERT INTO public.tracking_invitation_033
          (invitation_id,role,token_hash,issued_at,expires_at,metadata)
        SELECT CAST(:iid AS uuid),:role,:digest,t,t+interval '24 hours',CAST(:metadata AS jsonb)
        FROM (SELECT clock_timestamp() AS t) AS stamp
        ON CONFLICT (invitation_id) DO NOTHING RETURNING invitation_id
    """),
        dict(args, digest=mac(key, "035/token", raw)),
    )
    if created:
        return raw
    same = db.scalar(
        text("""
        SELECT role=:role AND metadata=CAST(:metadata AS jsonb)
        FROM public.tracking_invitation_033 WHERE invitation_id=CAST(:iid AS uuid)
    """),
        args,
    )
    if not same:
        raise Refused()
    return None


def authorize(db, raw, email, bid):
    """Lock and authenticate a private invitation without redeeming it."""
    key = pepper()
    check_database(db)
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", raw):
        raise Refused()
    row = (
        db.execute(
            text("""
        SELECT invitation_id::text AS iid, role, metadata, consumed_at, revoked_at
        FROM public.tracking_invitation_033
        WHERE token_hash=:digest FOR UPDATE
    """),
            {"digest": mac(key, "035/token", raw)},
        )
        .mappings()
        .one_or_none()
    )
    if not row or row["revoked_at"] is not None:
        raise Refused()
    role = API_ROLES.get(row["role"])
    iid, meta = row["iid"], row["metadata"]
    if not role or not isinstance(meta, dict) or meta.get("source") != "035":
        raise Refused()
    expected = binding(key, iid, role, email, bid)
    if not hmac.compare_digest(str(meta.get("binding")).encode(), expected.encode()):
        raise Refused()
    if row["consumed_at"] is not None:
        raise Consumed()
    if not db.scalar(
        text("""
        SELECT issued_at <= clock_timestamp() AND expires_at > clock_timestamp()
           AND expires_at = issued_at + interval '24 hours'
        FROM public.tracking_invitation_033 WHERE invitation_id=CAST(:iid AS uuid)
        """),
        {"iid": iid},
    ):
        raise Refused()
    return iid, role


def consume(db, raw, email, bid):
    """Lock, validate, and mark on the same SQLAlchemy transaction as provision()."""
    iid, role = authorize(db, raw, email, bid)
    # Check the wall clock *after* obtaining the row, including after a lock wait.
    accepted = db.scalar(
        text("""
        UPDATE public.tracking_invitation_033 SET consumed_at=clock_timestamp()
        WHERE invitation_id=CAST(:iid AS uuid)
          AND consumed_at IS NULL AND revoked_at IS NULL
          AND issued_at <= clock_timestamp() AND expires_at > clock_timestamp()
          AND expires_at = issued_at + interval '24 hours'
        RETURNING invitation_id
    """),
        {"iid": iid},
    )
    if not accepted:
        raise Refused()
    return iid, role
