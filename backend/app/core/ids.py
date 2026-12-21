from ulid import ULID

PREFIXES = {
    "user": "usr",
    "request": "req",
    "candidate": "cand",
    "application": "app",
    "document": "doc",
    "profile": "prof",
    "interview": "int",
    "interview_assignment": "iasg",
    "evaluation": "eval",
    "skill": "skl",
    "availability": "avl",
    "unavailability": "una",
    "notification": "ntf",
    "reschedule_request": "rrq",
    "reminder": "rem",
    "message": "msg",
    "audit": "aud",
}


def new_public_id(prefix: str) -> str:
    """Opaque public ID: short prefix plus a ULID. Integer keys never leave the API."""
    return f"{prefix}_{str(ULID()).lower()}"
