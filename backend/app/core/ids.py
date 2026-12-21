from ulid import ULID

PREFIXES = {
    "user": "usr",
    "request": "req",
    "candidate": "cand",
    "application": "app",
    "document": "doc",
    "interview": "int",
    "audit": "aud",
}


def new_public_id(prefix: str) -> str:
    """Opaque public ID: short prefix plus a ULID. Integer keys never leave the API."""
    return f"{prefix}_{str(ULID()).lower()}"
