"""Service authentication for /api/internal/*: an `X-API-Key` header matching one of
INTERNAL_API_KEYS (compared in constant time). No key configured = every call refused."""

import hashlib
import hmac
from typing import Annotated

from fastapi import Depends, Header, Request

from app.core.config import get_settings
from app.core.errors import unauthorized


def require_service_key(
    request: Request, x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None
) -> str:
    """Returns a short fingerprint of the key used (for the audit log), never the key."""
    keys = get_settings().internal_api_keys_list
    given = (x_api_key or "").encode()
    match = next((k for k in keys if hmac.compare_digest(given, k.encode())), None)
    if not given or match is None:
        raise unauthorized("invalid_service_key", "Missing or invalid service key")
    fingerprint = "svc_" + hashlib.sha256(match.encode()).hexdigest()[:12]
    request.state.user_id = fingerprint
    return fingerprint


ServiceKey = Annotated[str, Depends(require_service_key)]
