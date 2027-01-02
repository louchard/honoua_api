"""Single origin policy for browser preflights and actual Analytics requests."""
import os
import re
from urllib.parse import urlsplit

from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

COLLECT = "/tracking/admin/analytics/events"
SURFACES = {
    "https://app.honoua.com": "app_honoua",
    "https://honoua-m9-frontend.onrender.com": "jn_m9",
    "https://honoua-m015-frontend.onrender.com": "jn_m015",
}


def valid_origin(origin: str) -> bool:
    # Only canonical browser origins. Plain HTTP is for loopback tests only.
    if not re.fullmatch(r"https?://[a-z0-9.-]+(?::[1-9][0-9]{0,4})?", origin):
        return False
    try:
        url = urlsplit(origin)
        if url.port == (443 if url.scheme == "https" else 80):
            return False
    except ValueError:
        return False
    labels = url.hostname.split(".")
    if not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s) for s in labels):
        return False
    return url.scheme == "https" or url.hostname in ("localhost", "127.0.0.1")


def collection_origins() -> dict[str, str]:
    mapping = SURFACES.copy()
    qa = os.getenv("TRACKING_ANALYTICS_APP_RECIPE_ORIGIN", "").strip()
    allowed = {s.strip() for s in os.getenv("TRACKING_ANALYTICS_ALLOWED_ORIGINS", "").split(",") if s.strip()}
    if qa:
        if qa in mapping or not valid_origin(qa) or qa not in allowed:
            raise HTTPException(503, "Origine de recette invalide")
        mapping[qa] = "app_honoua"
    if not allowed or not allowed.issubset(mapping):
        raise HTTPException(503, "Configuration des origines Analytics invalide")
    return {origin: mapping[origin] for origin in allowed}


def surface_for(headers: Headers) -> str:
    mapping = collection_origins()
    origins = headers.getlist("origin")
    if len(origins) != 1 or origins[0] not in mapping:
        raise HTTPException(403, "Origine de collecte refusée")
    return mapping[origins[0]]


async def collection_cors(app, scope, receive, send):
    headers = Headers(scope=scope)
    try:
        surface_for(headers)
    except HTTPException as exc:
        return await JSONResponse({"detail": exc.detail}, status_code=exc.status_code,
                                  headers={"Vary": "Origin", "Cache-Control": "no-store"})(scope, receive, send)
    cors = CORSMiddleware(app, allow_origins=[headers["origin"]], allow_credentials=False,
                          allow_methods=["POST"], allow_headers=["Authorization", "Content-Type"],
                          max_age=300)
    await cors(scope, receive, send)
