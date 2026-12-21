from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class StatusChangedEvent:
    entity_type: str
    public_id: str
    old_status: str | None
    new_status: str
    actor: str | None
    timestamp: datetime


def on_status_changed(event: StatusChangedEvent) -> None:
    """Empty hook for innovation I1. Called after commit; intentionally does nothing."""
    return None
