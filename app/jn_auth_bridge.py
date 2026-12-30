"""Server-side bridge for the already authenticated Honoua JN director."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time
from dataclasses import dataclass

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.routers import tracking_accounts as accounts


AUDIENCE = "honoua-tracking-admin"
MAX_LIFETIME = 3600
SAFE_ID = re.compile(r"^[A-Za-z0-9._:-]{1,36}$")
SAFE_ISSUER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{1,127}$")


@dataclass(frozen=True)
class DirectorPrincipal:
    """The minimum authorization context needed by the analytics service."""

    organization_id: str
    subject: str
    source: str
    account_id: str | None = None


def _secret() -> bytes:
    value = os.environ.get("TRACKING_JN_BRIDGE_SECRET", "").encode()
    if len(value) < 32 or value.strip() != value:
        raise HTTPException(503, "Pont d’authentification indisponible")
    return value


def _issuer() -> str:
    """Return the explicitly configured JN login issuer.

    The issuer is intentionally not hard-coded: the isolated Tracking service
    must be paired with the real JN login provider during deployment.  Missing
    configuration is a service error, never an authentication bypass.
    """
    value = os.environ.get("TRACKING_JN_BRIDGE_ISSUER", "")
    if not SAFE_ISSUER.fullmatch(value):
        raise HTTPException(503, "Émetteur JN non configuré")
    return value


def _decode(value: str) -> dict:
    try:
        padding = "=" * (-len(value) % 4)
        decoded = base64.urlsafe_b64decode((value + padding).encode())
        result = json.loads(decoded)
    except (ValueError, TypeError, json.JSONDecodeError):
        raise HTTPException(401, "Assertion JN invalide") from None
    if not isinstance(result, dict):
        raise HTTPException(401, "Assertion JN invalide")
    return result


def _bridge_assertion(token: str) -> DirectorPrincipal:
    pieces = token.split(".")
    if len(pieces) != 3:
        raise HTTPException(401, "Assertion JN invalide")
    header_raw, payload_raw, signature = pieces
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,}", signature):
        raise HTTPException(401, "Assertion JN invalide")
    expected = hmac.new(
        _secret(), f"{header_raw}.{payload_raw}".encode(), hashlib.sha256
    ).digest()
    supplied = base64.urlsafe_b64encode(expected).decode().rstrip("=")
    if not hmac.compare_digest(supplied, signature):
        raise HTTPException(401, "Assertion JN invalide")
    header = _decode(header_raw)
    payload = _decode(payload_raw)
    if header.get("alg") != "HS256" or header.get("typ") != "HonouaJN":
        raise HTTPException(401, "Assertion JN invalide")
    if payload.get("iss") != _issuer():
        raise HTTPException(401, "Émetteur JN invalide")
    if payload.get("aud") != AUDIENCE or payload.get("role") != "director_jn":
        raise HTTPException(403, "Rôle Directeur JN requis")
    permissions = payload.get("permissions", [])
    if not isinstance(permissions, list) or "tracking.read" not in permissions:
        raise HTTPException(403, "Permission Tracking absente")
    subject = payload.get("sub")
    organization = payload.get("scope")
    issued = payload.get("iat")
    expires = payload.get("exp")
    if (
        not isinstance(subject, str)
        or not SAFE_ID.fullmatch(subject)
        or not isinstance(organization, str)
        or not SAFE_ID.fullmatch(organization)
        or not isinstance(issued, int)
        or not isinstance(expires, int)
        or expires <= int(time.time())
        or issued > int(time.time()) + 30
        or expires - issued > MAX_LIFETIME
        or not isinstance(payload.get("jti"), str)
        or not SAFE_ID.fullmatch(payload["jti"])
    ):
        raise HTTPException(401, "Assertion JN expirée ou incomplète")
    return DirectorPrincipal(organization, subject, "jn_existing")


def authenticate(request: Request, db: Session) -> DirectorPrincipal:
    """Accept a current Tracking session or a signed assertion from existing JN login."""
    authorization = request.headers.get("authorization")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Authentification Directeur JN requise")
    token = authorization[7:].strip()
    try:
        account = accounts.current_account(authorization, db)
    except HTTPException as error:
        if error.status_code != 401:
            raise
    else:
        account = accounts.validated_account(account, request, db)
        if account.role != "director_jn":
            raise HTTPException(403, "Accès Directeur JN requis")
        return DirectorPrincipal(account.organization_id, account.id, "tracking_session", account.id)
    return _bridge_assertion(token)

