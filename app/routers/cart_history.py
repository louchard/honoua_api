"""Protected CO2 cart history for anonymous Honoua sessions."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker


DB_URL = os.getenv("DATABASE_URL", "sqlite:///./honoua.db")
connect_args = {"check_same_thread": False} if DB_URL.startswith("sqlite") else {}
engine = create_engine(DB_URL, echo=False, future=True, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

TOKEN_LIFETIME_DAYS = max(1, int(os.getenv("HONOUA_ANONYMOUS_TOKEN_DAYS", "365")))
IDEMPOTENCY_KEY_MIN_LENGTH = 16
IDEMPOTENCY_KEY_MAX_LENGTH = 128


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _table(db: Session, name: str) -> str:
    """Use the production schema while allowing a truly isolated SQLite test DB."""
    return f"honou.{name}" if db.bind and db.bind.dialect.name == "postgresql" else name


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _bearer_token(authorization: Optional[str]) -> str:
    if not authorization:
        raise _error(401, "TOKEN_MISSING", "Anonymous session token is required")
    scheme, separator, token = authorization.partition(" ")
    if separator != " " or scheme.lower() != "bearer" or not token.strip() or " " in token.strip():
        raise _error(401, "TOKEN_INVALID", "Anonymous session token is invalid")
    return token.strip()


def _reject_direct_user_id(x_honoua_user_id: Optional[str]) -> None:
    if x_honoua_user_id is not None:
        raise _error(400, "USER_ID_FORBIDDEN", "Direct user selection is forbidden")


def _resolve_subject(db: Session, authorization: Optional[str]) -> str:
    token = _bearer_token(authorization)
    tokens = _table(db, "anonymous_session_tokens")
    row = db.execute(
        text(
            f"""
            SELECT subject_id, expires_at, revoked_at
            FROM {tokens}
            WHERE token_hash = :token_hash
            """
        ),
        {"token_hash": _token_hash(token)},
    ).mappings().first()
    if row is None:
        raise _error(401, "TOKEN_INVALID", "Anonymous session token is invalid")

    now = _utcnow()
    expires_at = row["expires_at"]
    revoked_at = row["revoked_at"]
    if isinstance(expires_at, str):
        expires_at = datetime.fromisoformat(expires_at)
    if isinstance(revoked_at, str):
        revoked_at = datetime.fromisoformat(revoked_at)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if revoked_at is not None:
        raise _error(401, "TOKEN_REVOKED", "Anonymous session token has been revoked")
    if expires_at <= now:
        raise _error(401, "TOKEN_EXPIRED", "Anonymous session token has expired")

    db.execute(
        text(f"UPDATE {tokens} SET last_used_at = :now WHERE token_hash = :token_hash"),
        {"now": now, "token_hash": _token_hash(token)},
    )
    return str(row["subject_id"])


class AnonymousSessionResponse(BaseModel):
    token: str
    token_type: str = "Bearer"
    expires_at: datetime


class CartHistoryCreate(BaseModel):
    model_config = {"extra": "forbid", "allow_inf_nan": False}
    total_co2_g: int = Field(ge=0)
    nb_articles: int = Field(ge=0)
    nb_distinct_products: int = Field(ge=0)
    total_distance_km: float = Field(ge=0)
    days_captured_by_tree: float = Field(ge=0)
    tree_equivalent: float = Field(ge=0)


class CartHistoryResponse(BaseModel):
    id: int
    status: str
    validated_at: datetime
    period_month: str
    period_week: str
    idempotent_replay: bool = False


class CartHistoryItem(BaseModel):
    id: int
    period_type: str
    period_label: str
    total_co2_g: int
    nb_articles: int
    nb_distinct_products: int
    total_distance_km: float
    days_captured_by_tree: float
    tree_equivalent: float
    created_at: datetime


def _protect(request: Request, response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    _reject_direct_user_id(request.headers.get("X-Honoua-User-Id"))
    allowed = {"limit"} if request.method == "GET" else set()
    if set(request.query_params) - allowed:
        raise _error(400, "USER_ID_FORBIDDEN", "Only the documented query parameters are allowed")


router = APIRouter(prefix="/api", dependencies=[Depends(_protect)], tags=["anonymous sessions", "cart"])


@router.post(
    "/anonymous-sessions",
    response_model=AnonymousSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_anonymous_session(db: Session = Depends(get_db)):
    subjects = _table(db, "anonymous_subjects")
    tokens = _table(db, "anonymous_session_tokens")
    subject_id = str(uuid4())
    raw_token = secrets.token_urlsafe(32)
    now = _utcnow()
    expires_at = now + timedelta(days=TOKEN_LIFETIME_DAYS)
    try:
        db.execute(
            text(f"INSERT INTO {subjects} (id, created_at) VALUES (:id, :created_at)"),
            {"id": subject_id, "created_at": now},
        )
        db.execute(
            text(
                f"""
                INSERT INTO {tokens}
                    (id, subject_id, token_hash, created_at, expires_at)
                VALUES
                    (:id, :subject_id, :token_hash, :created_at, :expires_at)
                """
            ),
            {
                "id": str(uuid4()),
                "subject_id": subject_id,
                "token_hash": _token_hash(raw_token),
                "created_at": now,
                "expires_at": expires_at,
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        raise _error(500, "TOKEN_ISSUE_FAILED", "Anonymous session could not be created")
    return AnonymousSessionResponse(token=raw_token, expires_at=expires_at)


@router.delete("/anonymous-sessions/current", status_code=status.HTTP_204_NO_CONTENT)
def revoke_anonymous_session(
    response: Response,
    db: Session = Depends(get_db),
    authorization: Optional[str] = Header(None, alias="Authorization"),
):
    token = _bearer_token(authorization)
    _resolve_subject(db, authorization)
    tokens = _table(db, "anonymous_session_tokens")
    db.execute(
        text(f"UPDATE {tokens} SET revoked_at = :now WHERE token_hash = :token_hash"),
        {"now": _utcnow(), "token_hash": _token_hash(token)},
    )
    db.commit()
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


def _fingerprint(payload: CartHistoryCreate) -> str:
    canonical = json.dumps(payload.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_idempotency_key(key: Optional[str]) -> str:
    if key is None:
        raise _error(422, "IDEMPOTENCY_KEY_INVALID", "Idempotency-Key is required")
    key = key.strip()
    if not (IDEMPOTENCY_KEY_MIN_LENGTH <= len(key) <= IDEMPOTENCY_KEY_MAX_LENGTH):
        raise _error(422, "IDEMPOTENCY_KEY_INVALID", "Idempotency-Key length is invalid")
    if any(ord(char) < 33 or ord(char) > 126 for char in key):
        raise _error(422, "IDEMPOTENCY_KEY_INVALID", "Idempotency-Key contains invalid characters")
    return key


def _existing_cart(db: Session, subject_id: str, key: str):
    history = _table(db, "co2_cart_history")
    return db.execute(
        text(
            f"""
            SELECT id, request_fingerprint, created_at
            FROM {history}
            WHERE anonymous_subject_id = :subject_id AND idempotency_key = :key
            """
        ),
        {"subject_id": subject_id, "key": key},
    ).mappings().first()


def _history_response(row, fingerprint: str, replay: bool) -> CartHistoryResponse:
    if row["request_fingerprint"] != fingerprint:
        raise _error(409, "IDEMPOTENCY_CONFLICT", "Idempotency-Key was used for another cart")
    created_at = row["created_at"]
    if isinstance(created_at, str):
        created_at = datetime.fromisoformat(created_at)
    year, week_num, _ = created_at.isocalendar()
    return CartHistoryResponse(
        id=row["id"],
        status="ok",
        validated_at=created_at,
        period_month=created_at.strftime("%Y-%m"),
        period_week=f"{year}-W{week_num:02d}",
        idempotent_replay=replay,
    )


@router.post("/cart/history", response_model=CartHistoryResponse)
def create_cart_history(
    payload: CartHistoryCreate,
    db: Session = Depends(get_db),
    authorization: Optional[str] = Header(None, alias="Authorization"),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    x_honoua_user_id: Optional[str] = Header(None, alias="X-Honoua-User-Id"),
):
    _reject_direct_user_id(x_honoua_user_id)
    subject_id = _resolve_subject(db, authorization)
    key = _validate_idempotency_key(idempotency_key)
    fingerprint = _fingerprint(payload)
    try:
        existing = _existing_cart(db, subject_id, key)
    except Exception:
        db.rollback()
        raise _error(500, "CART_HISTORY_WRITE_FAILED", "Cart history was not confirmed")
    now = _utcnow()
    if existing is not None:
        db.commit()
        return _history_response(existing, fingerprint, replay=True)

    year, week_num, _ = now.isocalendar()
    period_month = now.strftime("%Y-%m")
    period_week = f"{year}-W{week_num:02d}"
    history = _table(db, "co2_cart_history")
    params = {
        "anonymous_subject_id": subject_id,
        "idempotency_key": key,
        "request_fingerprint": fingerprint,
        "period_type": "month",
        "period_label": period_month,
        "total_co2_g": payload.total_co2_g,
        "nb_articles": payload.nb_articles,
        "nb_distinct_products": payload.nb_distinct_products,
        "total_distance_km": payload.total_distance_km,
        "days_captured_by_tree": payload.days_captured_by_tree,
        "tree_equivalent": payload.tree_equivalent,
        "created_at": now,
    }
    try:
        result = db.execute(
            text(
                f"""
                INSERT INTO {history} (
                    anonymous_subject_id, idempotency_key, request_fingerprint,
                    period_type, period_label, total_co2_g, nb_articles,
                    nb_distinct_products, total_distance_km,
                    days_captured_by_tree, tree_equivalent, created_at
                ) VALUES (
                    :anonymous_subject_id, :idempotency_key, :request_fingerprint,
                    :period_type, :period_label, :total_co2_g, :nb_articles,
                    :nb_distinct_products, :total_distance_km,
                    :days_captured_by_tree, :tree_equivalent, :created_at
                ) RETURNING id
                """
            ),
            params,
        )
        new_id = result.scalar_one()
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _existing_cart(db, subject_id, key)
        if existing is None:
            raise _error(500, "CART_HISTORY_WRITE_FAILED", "Cart history was not confirmed")
        return _history_response(existing, fingerprint, replay=True)
    except Exception:
        db.rollback()
        raise _error(500, "CART_HISTORY_WRITE_FAILED", "Cart history was not confirmed")

    return CartHistoryResponse(
        id=new_id,
        status="ok",
        validated_at=now,
        period_month=period_month,
        period_week=period_week,
        idempotent_replay=False,
    )


@router.get("/cart/history", response_model=List[CartHistoryItem])
def list_cart_history(
    limit: int = 50,
    db: Session = Depends(get_db),
    authorization: Optional[str] = Header(None, alias="Authorization"),
    x_honoua_user_id: Optional[str] = Header(None, alias="X-Honoua-User-Id"),
):
    _reject_direct_user_id(x_honoua_user_id)
    subject_id = _resolve_subject(db, authorization)
    safe_limit = max(1, min(limit, 200))
    history = _table(db, "co2_cart_history")
    try:
        rows = db.execute(
            text(
                f"""
                SELECT id, period_type, period_label, total_co2_g, nb_articles,
                       nb_distinct_products, total_distance_km,
                       days_captured_by_tree, tree_equivalent, created_at
                FROM {history}
                WHERE anonymous_subject_id = :subject_id
                ORDER BY id DESC
                LIMIT :limit
                """
            ),
            {"subject_id": subject_id, "limit": safe_limit},
        ).mappings().all()
        db.commit()
        return [CartHistoryItem(**dict(row)) for row in rows]
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise _error(500, "CART_HISTORY_READ_FAILED", "Cart history could not be read")
