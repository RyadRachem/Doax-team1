import hashlib
import json
from dataclasses import dataclass

from app.core.errors import AppError


@dataclass(frozen=True)
class MissingItem:
    field: str
    code: str
    label_fr: str

    def as_dict(self) -> dict:
        return {"field": self.field, "code": self.code, "label_fr": self.label_fr}


class IncompleteSubmissionError(AppError):
    """Required attributes or files are missing on SUBMIT. Rendered as 422 and emailed."""

    def __init__(self, missing: list[MissingItem]) -> None:
        super().__init__(
            422,
            "incomplete_submission",
            "Required information is missing",
            [m.as_dict() for m in missing],
        )
        self.missing = missing


def missing_hash(missing: list[MissingItem]) -> str:
    """Identical list (same fields and codes, any order) gives the same hash."""
    canonical = json.dumps(sorted([m.field, m.code] for m in missing), separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()
