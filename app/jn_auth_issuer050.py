"""Private issuer for the already authenticated Honoua JN director.

This module deliberately has no HTTP route and accepts only a server-built
``JNDirectorContext``.  Browser fields must never be copied into that context.
The JN/M9 login service calls ``issue_assertion`` only after it has validated
its existing Director session.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from dataclasses import dataclass


AUDIENCE = "honoua-tracking-admin"
MAX_LIFETIME = 3600
SAFE_ID = re.compile(r"^[A-Za-z0-9._:-]{1,36}$")
SAFE_ISSUER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{1,127}$")


class IssuerConfigurationError(RuntimeError):
    """The isolated issuer is not configured safely."""


class IssuerAuthorizationError(PermissionError):
    """The caller is not the already authenticated JN Director."""


@dataclass(frozen=True)
class JNDirectorContext:
    """Server-derived identity; never construct this from browser input."""

    subject: str
    organization_id: str
    role: str
    permissions: tuple[str, ...]
    authenticated: bool
    source: str = "jn_existing"


def _secret() -> bytes:
    value = os.environ.get("TRACKING_JN_BRIDGE_SECRET", "").encode()
    if len(value) < 32 or value.strip() != value:
        raise IssuerConfigurationError("TRACKING_JN_BRIDGE_SECRET non configuré")
    return value


def _issuer() -> str:
    value = os.environ.get("TRACKING_JN_BRIDGE_ISSUER", "")
    if not SAFE_ISSUER.fullmatch(value):
        raise IssuerConfigurationError("TRACKING_JN_BRIDGE_ISSUER non configuré")
    return value


def _b64(value: object) -> str:
    encoded = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()
    return base64.urlsafe_b64encode(encoded).decode().rstrip("=")


def issue_assertion(context: JNDirectorContext, ttl_seconds: int = 300, now: int | None = None) -> str:
    """Issue one short-lived assertion from a trusted JN session.

    The function has no request object and no public endpoint.  ``scope``,
    role and permissions come only from the validated context.  The shared
    secret is read from the isolated service environment and never returned.
    """
    if (
        not context.authenticated
        or context.source != "jn_existing"
        or context.role != "director_jn"
        or "tracking.read" not in context.permissions
    ):
        raise IssuerAuthorizationError("Session Directeur JN non autorisée")
    if (
        not isinstance(context.subject, str)
        or not SAFE_ID.fullmatch(context.subject)
        or not isinstance(context.organization_id, str)
        or not SAFE_ID.fullmatch(context.organization_id)
    ):
        raise IssuerAuthorizationError("Identité Directeur JN invalide")
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or not 1 <= ttl_seconds <= MAX_LIFETIME:
        raise ValueError("Durée d’assertion invalide")
    secret = _secret()
    issued = int(time.time() if now is None else now)
    header = {"alg": "HS256", "typ": "HonouaJN"}
    payload = {
        "iss": _issuer(),
        "sub": context.subject,
        "scope": context.organization_id,
        "role": "director_jn",
        "permissions": ["tracking.read"],
        "aud": AUDIENCE,
        "iat": issued,
        "exp": issued + ttl_seconds,
        "jti": secrets.token_urlsafe(18),
    }
    header_raw = _b64(header)
    payload_raw = _b64(payload)
    signature = hmac.new(secret, f"{header_raw}.{payload_raw}".encode(), hashlib.sha256).digest()
    return f"{header_raw}.{payload_raw}.{base64.urlsafe_b64encode(signature).decode().rstrip('=')}"

