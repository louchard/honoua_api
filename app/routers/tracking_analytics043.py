"""043, pseudonymised product analytics for the existing JN administration."""
from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import os
import re
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.jn_auth_bridge import authenticate
from app.analytics_origins059 import surface_for
from app.routers import tracking_accounts as accounts

try:
    from app.routers.tracking_professional import SafeRoute
except ImportError:
    from fastapi.routing import APIRoute

    SafeRoute = APIRoute


EventType = Literal[
    "session_start",
    "page_view",
    "navigation",
    "product_search",
    "product_view",
    "qr_scan",
    "cart_add",
    "guidance_start",
    "error",
    "abandonment",
    "session_end",
]
Device = Literal["desktop", "tablet", "mobile", "unknown"]
Period = Literal["day", "week", "month"]
Surface = Literal["app_honoua", "jn_m9", "jn_m015", "unknown"]
SCREENS = {
    "home", "eco_select", "scan_impact", "suivi_co2", "catalogue", "catalog",
    "product", "cart", "guidance", "search", "qr", "consumer", "published",
    "client-menu", "spatial", "m0", "mobile", "unknown",
} | {f"{kind}-{part}" for kind in ("published", "mobile", "consumer")
     for part in ("home", "search", "product", "cart", "qr", "guidance")}
BROWSERS = {"chrome", "edge", "firefox", "safari", "opera", "other", "unknown"}
ERROR_CODES = {
    "javascript", "promise", "product_not_found", "product_unavailable", "qa056",
    "qr_resolution_failed", "product_search_failed", "product_destination_failed",
    "guidance_failed", "published_open_failed", "published_search_failed",
    "published_guidance_failed", "mobile_search_failed", "mobile_guidance_failed",
    "mobile_qr_failed",
}
Token = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=16,
        max_length=256,
        pattern=r"^[A-Za-z0-9._~-]+$",
    ),
]


class Event(BaseModel, extra="forbid"):
    client_session: Token
    client_visitor: Token | None = None
    client_event_id: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=8,
            max_length=180,
            pattern=r"^[A-Za-z0-9._~-]+$",
        ),
    ]
    event_type: EventType
    page: str | None = Field(default=None, min_length=1, max_length=160)
    from_screen: str | None = Field(default=None, min_length=1, max_length=160)
    to_screen: str | None = Field(default=None, min_length=1, max_length=160)
    source: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=64,
            pattern=r"^[a-z0-9][a-z0-9_.-]*$",
        ),
    ] = "direct"
    device: Device = "unknown"
    browser: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    surface: Literal["app_honoua", "jn_m9", "jn_m015"]
    journey: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=64,
            pattern=r"^[a-z0-9][a-z0-9_.-]*$",
        ),
    ] = "unknown"
    data: dict[str, str | int | float | bool | None] = Field(default_factory=dict, max_length=16)

    @model_validator(mode="after")
    def safe_navigation_labels(self):
        if any(s is not None and s not in SCREENS for s in (self.page, self.from_screen, self.to_screen)):
            raise ValueError("Écran inconnu")
        if self.journey not in {"shopping", "discovery", "unknown", "consumer", "published"}:
            raise ValueError("Parcours inconnu")
        if self.source not in {"linkedin", "direct", "referral", "qr", "other", "organic"}:
            raise ValueError("Source inconnue")
        if self.browser.lower() not in BROWSERS:
            raise ValueError("Navigateur inconnu")
        if self.event_type == "navigation" and not (self.from_screen and self.to_screen):
            raise ValueError("Transition incomplète")
        if self.event_type == "page_view" and not self.page:
            raise ValueError("Écran obligatoire")
        return self


class AnalyticsQuery(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    period: Period = "day"
    date_from: datetime | None = None
    date_to: datetime | None = None
    source: str | None = Field(default=None, max_length=64, pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    device: Device | None = None
    surface: Surface | None = None
    page: str | None = Field(default=None, max_length=160)
    role_filter: str | None = Field(
        default=None,
        alias="actor_role",
        max_length=40,
        pattern=r"^[a-z][a-z0-9_]*$",
    )
    journey: str | None = Field(default=None, max_length=64, pattern=r"^[a-z0-9][a-z0-9_.-]*$")


router = APIRouter(
    prefix="/admin/analytics",
    tags=["jn-admin-tracking-043"],
    route_class=SafeRoute,
)
DB = Annotated[Session, Depends(accounts.get_accounts_db)]


LABELS = {
    "error_code": ERROR_CODES,
    "screen": SCREENS,
    "outcome": {"success", "failure", "cancelled", "not_found"},
    "qr_type": {"ean", "qr", "store", "product"},
}



def now() -> datetime:
    return datetime.now(timezone.utc)


def pepper() -> bytes:
    value = os.environ.get("TRACKING_ANALYTICS_PEPPER", "").encode()
    if len(value) < 32 or value.strip() != value:
        raise HTTPException(503, "Suivi indisponible")
    return value


def pseudonym(kind: str, value: str) -> str:
    return hmac.new(pepper(), f"043/{kind}/{value}".encode(), hashlib.sha256).hexdigest()


def safe_data(data: dict[str, str | int | float | bool | None]) -> dict:
    result: dict[str, object] = {}
    for key, value in data.items():
        if key in {"product_ref", "query_ref", "qr_ref"}:
            if not isinstance(value, str) or not re.fullmatch(r"ref-[0-9a-f]{8,64}", value):
                raise HTTPException(422, "Référence de suivi invalide")
            kind = key.removesuffix("_ref")
            result[kind + "_key"] = pseudonym(kind, value)
        elif key in {"quantity", "cart_item_count"} and type(value) is int and 0 <= value <= 100000:
            result[key] = value
        elif key in LABELS and isinstance(value, str) and value in LABELS[key]:
            result[key] = value
        else:
            raise HTTPException(422, "Donnée de suivi interdite")
    return result


def optional_actor(request: Request, db: Session):
    authorization = request.headers.get("authorization")
    if not authorization:
        return None
    actor = accounts.current_account(authorization, db)
    return accounts.validated_account(actor, request, db)


def director(request: Request, db: DB):
    return authenticate(request, db)


def insert_conditions(query: AnalyticsQuery, actor, args: dict) -> str:
    conditions = ["occurred_at >= :date_from", "occurred_at < :date_to"]
    args["date_from"] = query.date_from or now() - timedelta(days=30)
    args["date_to"] = query.date_to or now() + timedelta(microseconds=1)
    if args["date_to"] <= args["date_from"]:
        raise HTTPException(422, "Période invalide")
    conditions.append("(organization_id IS NULL OR organization_id = :organization_id)")
    args["organization_id"] = actor.organization_id
    for field, column in (
        ("source", "source"), ("device", "device"), ("role_filter", "role"),
        ("journey", "journey"), ("surface", "surface"), ("page", "page"),
    ):
        value = getattr(query, field)
        if value is not None:
            conditions.append(f"{column} = :{field}")
            args[field] = value
    return " AND ".join(conditions)


def response_state(total: int, data):
    return {
        "state": "data" if total else "empty",
        "total": total,
        "data": data,
        "message": None if total else "Aucune donnée pour les filtres choisis",
    }


@router.get("/auth-bridge/me")
def auth_bridge_me(principal=Depends(director)):
    return {"authenticated": True, "role": "director_jn", "source": principal.source}


@router.post("/events", status_code=201)
def event(payload: Event, request: Request, response: Response, db: DB):
    if surface_for(request.headers) != payload.surface:
        raise HTTPException(422, "Origine et surface incohérentes")
    if request.query_params or request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(422, "JSON sans paramètres requis")
    actor = optional_actor(request, db)
    if actor and actor.role == "director_jn":
        raise HTTPException(403, "Administration non collectée")
    session_key = pseudonym("session", payload.client_session)
    visitor_key = pseudonym("visitor", payload.client_visitor or payload.client_session)
    data = safe_data(payload.data)
    role = actor.role if actor else "anonymous"
    organization_id = actor.organization_id if actor else None
    body = {
        "event_type": payload.event_type,
        "page": payload.page,
        "from_screen": payload.from_screen,
        "to_screen": payload.to_screen,
        "source": payload.source,
        "device": payload.device,
        "browser": payload.browser,
        "journey": payload.journey,
        "surface": payload.surface,
        "data": data,
        "role": role,
        "organization_id": organization_id,
    }
    fingerprint = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    dedupe = hmac.new(
        pepper(),
        f"043/dedupe/{session_key}/{payload.client_event_id}".encode(),
        hashlib.sha256,
    ).hexdigest()
    try:
        row = db.execute(
            text("""
                INSERT INTO tracking_analytics_043.events
                (dedupe_key,fingerprint,session_key,visitor_key,event_type,page,from_screen,to_screen,
                source,device,browser,role,journey,surface,organization_id,data)
                VALUES (:dedupe,:fingerprint,:session,:visitor,:event_type,:page,:from_screen,:to_screen,
                        :source,:device,:browser,:role,:journey,:surface,:organization_id,CAST(:data AS jsonb))
                ON CONFLICT (dedupe_key) DO NOTHING
                RETURNING event_id::text
            """),
            {
                "dedupe": dedupe,
                "fingerprint": fingerprint,
                "session": session_key,
                "visitor": visitor_key,
                "event_type": payload.event_type,
                "page": payload.page,
                "from_screen": payload.from_screen,
                "to_screen": payload.to_screen,
                "source": payload.source,
                "device": payload.device,
                "browser": payload.browser,
                "role": role,
                "journey": payload.journey,
                "surface": payload.surface,
                "organization_id": organization_id,
                "data": json.dumps(data, ensure_ascii=False),
            },
        ).first()
        if row:
            db.commit()
            return {"status": "recorded", "event_id": row[0], "session_id": session_key}
        existing = db.execute(
            text("SELECT event_id::text,fingerprint,visitor_key FROM tracking_analytics_043.events WHERE dedupe_key=:dedupe"),
            {"dedupe": dedupe},
        ).first()
        if not existing:
            raise HTTPException(503, "Suivi indisponible")
        if existing.fingerprint != fingerprint or existing.visitor_key != visitor_key:
            raise HTTPException(409, "Identifiant événement déjà utilisé avec un contenu différent")
        db.rollback()
        response.status_code = 200
        return {"status": "duplicate", "event_id": existing.event_id, "session_id": session_key}
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Conflit de suivi") from None
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Suivi indisponible") from None


@router.get("/summary")
def summary(query: Annotated[AnalyticsQuery, Depends()], actor=Depends(director), db: DB = None):
    args: dict = {}
    where = insert_conditions(query, actor, args)
    bucket = {"day": "day", "week": "week", "month": "month"}[query.period]
    series = db.execute(
        text(f"""
            SELECT date_trunc('{bucket}', occurred_at) AS bucket,
                   count(*) FILTER (WHERE event_type='page_view')::int AS visits,
                   count(DISTINCT visitor_key)::int AS visitors,
                   count(DISTINCT session_key)::int AS sessions
            FROM tracking_analytics_043.events WHERE {where}
            GROUP BY 1 ORDER BY 1
        """), args).mappings().all()
    totals = db.execute(text(f"""
        SELECT count(*)::int AS events,
          count(*) FILTER (WHERE event_type='page_view')::int AS visits,
          count(DISTINCT visitor_key)::int AS visitors,
          count(DISTINCT session_key)::int AS sessions,
          count(*) FILTER (WHERE event_type='qr_scan')::int AS scans
        FROM tracking_analytics_043.events WHERE {where}
    """), args).mappings().one()
    origins = db.execute(text(f"""
        SELECT source, count(*)::int AS events FROM tracking_analytics_043.events
        WHERE {where} GROUP BY source ORDER BY events DESC, source
    """), args).mappings().all()
    total = int(totals["events"])
    return response_state(total, {
        "visits": int(totals["visits"]),
        "visitors_unique": int(totals["visitors"]),
        "sessions": int(totals["sessions"]),
        "scans_qr": int(totals["scans"]),
        "series": [dict(row) for row in series],
        "origins": [dict(row) for row in origins],
        "filters": query.model_dump(mode="json"),
    })


@router.get("/sessions")
def sessions(query: Annotated[AnalyticsQuery, Depends()], actor=Depends(director), db: DB = None):
    args: dict = {}
    where = insert_conditions(query, actor, args)
    rows = db.execute(text(f"""
        SELECT session_key AS session_id, min(visitor_key) AS visitor_id,
               min(occurred_at) AS started_at, max(occurred_at) AS last_seen_at,
               count(*)::int AS events,
               bool_or(event_type='session_end') AS ended,
               (array_agg(source ORDER BY occurred_at))[1] AS source,
               (array_agg(journey ORDER BY occurred_at))[1] AS journey,
               (array_agg(surface ORDER BY occurred_at))[1] AS surface
        FROM tracking_analytics_043.events WHERE {where}
        GROUP BY session_key ORDER BY last_seen_at DESC
    """), args).mappings().all()
    return response_state(len(rows), {"sessions": [dict(row) for row in rows]})


@router.get("/sessions/{session_id}")
def session_detail(session_id: str, actor=Depends(director), db: DB = None):
    if not re.fullmatch(r"[0-9a-f]{64}", session_id):
        raise HTTPException(422, "Session pseudonymisée invalide")
    rows = db.execute(text("""
        SELECT occurred_at,event_type,page,from_screen,to_screen,source,device,browser,role,journey,surface,data
        FROM tracking_analytics_043.events
        WHERE session_key=:session AND (organization_id IS NULL OR organization_id=:organization_id)
        ORDER BY occurred_at,event_id
    """), {"session": session_id, "organization_id": actor.organization_id}).mappings().all()
    if not rows:
        raise HTTPException(404, "Session absente")
    return {"state": "data", "session_id": session_id, "events": [dict(row) for row in rows]}


@router.get("/errors-abandons")
def errors_abandons(query: Annotated[AnalyticsQuery, Depends()], actor=Depends(director), db: DB = None):
    args: dict = {}
    where = insert_conditions(query, actor, args)
    rows = db.execute(text(f"""
        SELECT event_type, journey, count(*)::int AS count
        FROM tracking_analytics_043.events WHERE {where}
          AND event_type IN ('error','abandonment')
        GROUP BY event_type, journey ORDER BY count DESC, event_type, journey
    """), args).mappings().all()
    return response_state(sum(row["count"] for row in rows), {"items": [dict(row) for row in rows]})


def export_rows(query: AnalyticsQuery, actor, db: Session):
    args: dict = {}
    where = insert_conditions(query, actor, args)
    return db.execute(text(f"""
        SELECT occurred_at,session_key AS session_id,visitor_key AS visitor_id,event_type,
               page,from_screen,to_screen,source,device,browser,role,journey,surface,data
        FROM tracking_analytics_043.events WHERE {where}
        ORDER BY occurred_at,event_id
    """), args).mappings().all()


CSV_COLUMNS = [
    "occurred_at", "session_id", "visitor_id", "event_type", "page", "from_screen",
    "to_screen", "source", "device", "browser", "role", "journey", "surface", "data",
]


def xlsx(rows: list[dict]) -> bytes:
    def esc(value):
        return (str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                .replace('"', "&quot;"))

    values = [CSV_COLUMNS] + [["" if row.get(col) is None else row[col] for col in CSV_COLUMNS] for row in rows]
    cells = []
    for row in values:
        cells.append("<row>" + "".join(f'<c t="inlineStr"><is><t>{esc(v)}</t></is></c>' for v in row) + "</row>")
    sheet = "<?xml version='1.0' encoding='UTF-8' standalone='yes'?><worksheet xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'><sheetData>" + "".join(cells) + "</sheetData></worksheet>"
    files = {
        "[Content_Types].xml": "<?xml version='1.0' encoding='UTF-8'?><Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/><Default Extension='xml' ContentType='application/xml'/><Override PartName='/xl/workbook.xml' ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml'/><Override PartName='/xl/worksheets/sheet1.xml' ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml'/></Types>",
        "_rels/.rels": "<?xml version='1.0' encoding='UTF-8'?><Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'><Relationship Id='rId1' Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument' Target='xl/workbook.xml'/></Relationships>",
        "xl/workbook.xml": "<?xml version='1.0' encoding='UTF-8'?><workbook xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main' xmlns:r='http://schemas.openxmlformats.org/officeDocument/2006/relationships'><sheets><sheet name='Tracking' sheetId='1' r:id='rId1'/></sheets></workbook>",
        "xl/_rels/workbook.xml.rels": "<?xml version='1.0' encoding='UTF-8'?><Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'><Relationship Id='rId1' Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet' Target='worksheets/sheet1.xml'/></Relationships>",
        "xl/worksheets/sheet1.xml": sheet,
    }
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content.encode())
    return output.getvalue()


@router.get("/export")
def export(query: Annotated[AnalyticsQuery, Depends()], format: Literal["csv", "xlsx"] = "csv", actor=Depends(director), db: DB = None):
    rows = export_rows(query, actor, db)
    values = [{key: (value.isoformat() if isinstance(value, datetime) else json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value) for key, value in row.items()} for row in rows]
    if format == "xlsx":
        response = Response(content=xlsx(values), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response.headers["Content-Disposition"] = 'attachment; filename="honoua-tracking-043.xlsx"'
    else:
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(values)
        response = Response(content=output.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8")
        response.headers["Content-Disposition"] = 'attachment; filename="honoua-tracking-043.csv"'
    response.headers["X-Honoua-Analytics-State"] = "data" if rows else "empty"
    response.headers["Cache-Control"] = "no-store"
    return response
