"""What every action must define. Add a new action = one subclass + one line in the registry."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Literal

from app.core.permissions import Role, UserContext
from app.schemas.actions import ActionResultCard, PendingAction, PendingActionCard
from app.tools.backend_client import BackendClient

PrepareStatus = Literal["ready", "missing", "invalid", "ambiguous", "not_found", "nothing_to_do"]


@dataclass
class PrepareResult:
    status: PrepareStatus
    message: str
    preview: dict | None = None
    card: PendingActionCard | None = None
    options: list[str] = field(default_factory=list)


class ActionSpec(ABC):
    action_type: str
    title: str
    allowed_roles: set[Role]
    required: list[str]
    slot_descriptions: dict[str, str]  # how to ask for each piece of information

    def clean(self, params: dict) -> tuple[dict, str | None]:
        """Normalize values. Returns (params, error message or None)."""
        return params, None

    @abstractmethod
    def prepare(self, params: dict, user: UserContext, backend: BackendClient) -> PrepareResult:
        """Build the exact proposal. Must NOT change any data."""

    @abstractmethod
    def execute(self, action: PendingAction, user: UserContext, backend: BackendClient
                ) -> tuple[dict, ActionResultCard]:
        """Run the confirmed proposal with fresh data. Raise StaleDataError if it no longer matches."""
