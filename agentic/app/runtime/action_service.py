"""Prepare, confirm and cancel actions. The model can only call `prepare`; `confirm` is only reachable from the
user's click on the card (HTTP route), never from the model."""

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from app.actions.base import ActionSpec
from app.core.exceptions import AgentError, NotFoundError, PermissionDeniedError, StaleDataError
from app.core.permissions import UserContext
from app.runtime.pending import PendingActionStore
from app.runtime.tracing import log_action
from app.schemas.actions import ActionOutcome, ActionResultCard, ActionStatus, PendingActionCard
from app.tools.backend_client import BackendClient

logger = logging.getLogger(__name__)

STATUS_MESSAGES = {
    ActionStatus.executed: "Action déjà effectuée.",
    ActionStatus.executing: "Cette action est déjà en cours d'exécution.",
    ActionStatus.cancelled: "Cette proposition a été annulée.",
    ActionStatus.expired: "Cette proposition a expiré. Demandez-moi d'en préparer une nouvelle.",
    ActionStatus.superseded: "Cette proposition a été remplacée par une plus récente.",
    ActionStatus.stale: "Les données ont changé depuis cette proposition. Demandez-moi d'en préparer une nouvelle.",
    ActionStatus.failed: "Cette action a échoué.",
    ActionStatus.draft: "Cette action n'est pas encore complète.",
    ActionStatus.awaiting_confirmation: "En attente de votre confirmation.",
}


@dataclass
class PrepareOutcome:
    """What the model sees after calling a prepare tool (and the card, for the frontend)."""

    status: str
    message: str
    missing: list[str] = field(default_factory=list)
    options: list[str] = field(default_factory=list)
    card: PendingActionCard | None = None

    def for_model(self) -> dict:
        data = {"status": self.status, "message": self.message}
        if self.missing:
            data["missing"] = self.missing
        if self.options:
            data["options"] = self.options
        if self.card and self.card.preview_only:
            data["note"] = ("Read-only preview. Confirmation is unavailable. No schedule was changed "
                            "and no email was sent. Explain the card warnings.")
        elif self.card:
            data["note"] = ("A confirmation card is shown to the user. Nothing has changed yet: tell them to "
                            "review it and click Confirm or Cancel. Do not say the action is done.")
        return data


class ActionService:
    def __init__(self, store: PendingActionStore, backend: BackendClient, actions: dict[str, ActionSpec],
                 ttl: timedelta = timedelta(minutes=15)):
        self.store = store
        self.backend = backend
        self.actions = actions
        self.ttl = ttl
        self.audit = None

    def specs_for(self, user: UserContext) -> list[ActionSpec]:
        return [s for s in self.actions.values() if user.role in s.allowed_roles]

    # ---- prepare (called by the model through a tool) ----

    def prepare(self, user: UserContext, conversation_id: str, action_type: str, raw: dict) -> PrepareOutcome:
        spec = self.actions.get(action_type)
        if spec is None or user.role not in spec.allowed_roles:
            return PrepareOutcome("forbidden", "Cette action n'est pas disponible pour votre rôle.")

        existing = self.store.open_action(conversation_id, action_type)
        if existing and (existing.owner_id,existing.owner_role)!=(user.user_id,user.role.value):
            raise PermissionDeniedError("Action inaccessible.")
        params = dict(existing.params) if existing else {}
        params.update({k: v for k, v in raw.items() if v not in (None, "")})
        params, error = spec.clean(params)
        missing = [spec.slot_descriptions.get(f, f) for f in spec.required if not params.get(f)]

        action = self.store.save_draft(conversation_id, user.user_id, user.role.value, action_type, params,
                                       [f for f in spec.required if not params.get(f)])
        if error:
            return PrepareOutcome("invalid", error)
        if missing:
            return PrepareOutcome("missing", "Information manquante : demandez-la à l'utilisateur, une question "
                                             "à la fois.", missing=missing)

        result = spec.prepare(params, user, self.backend)
        if result.status != "ready":
            return PrepareOutcome(result.status, result.message, options=result.options)

        card = result.card.model_copy(update={
            "action_id": action.id,
            "confirm_url": "" if result.card.preview_only else f"/actions/{action.id}/confirm",
            "cancel_url": f"/actions/{action.id}/cancel",
        })
        action = self.store.make_ready(action, result.preview, card, self.ttl)
        spec.on_ready(action, user)
        if self.audit:
            log_action(self.audit,user,action,"prepare")
        return PrepareOutcome("ready", result.message, card=action.card)

    # ---- confirm / cancel (called by the user's click only) ----

    def confirm(self, user: UserContext, action_id: str) -> ActionOutcome:
        action = self.store.get(action_id, user.user_id)
        if action.owner_role != user.role.value:
            raise PermissionDeniedError("Role changed.")
        spec = self.actions.get(action.action_type)
        if spec is None:
            raise NotFoundError("Action inconnue.")
        if action.status != ActionStatus.awaiting_confirmation:
            return self._outcome(action)
        # Permissions are checked again at execution time, not only when the proposal was made.
        if user.role not in spec.allowed_roles:
            raise PermissionDeniedError("Cette action n'est pas disponible pour votre rôle.")
        if not self.store.begin_execution(action):  # someone else (or a double click) got there first
            return self._outcome(self.store.get(action_id, user.user_id))

        try:
            result, card = spec.execute(action, user, self.backend)
        except StaleDataError as exc:
            self.store.finish(action, ActionStatus.stale, error=exc.message)
        except AgentError as exc:
            self.store.finish(action, ActionStatus.failed, error=exc.message)
        except Exception as exc:  # never leave an action stuck in "executing"
            logger.exception("action %s failed", action.id)
            self.store.finish(action, ActionStatus.failed, error=type(exc).__name__)
        else:
            self.store.finish(action, ActionStatus.executed, result={**result, "card": card.model_dump(mode="json")})
        finished = self.store.get(action_id, user.user_id)
        if self.audit:
            log_action(self.audit,user,finished,"confirm")
        return self._outcome(finished)

    def cancel(self, user: UserContext, action_id: str) -> ActionOutcome:
        action = self.store.get(action_id, user.user_id)
        if action.owner_role != user.role.value:
            raise PermissionDeniedError("Role changed.")
        if self.store.cancel(action) and self.audit:
            log_action(self.audit,user,self.store.get(action_id,user.user_id),"cancel")
        return self._outcome(self.store.get(action_id, user.user_id))

    def _outcome(self, action) -> ActionOutcome:
        if action.status == ActionStatus.executed and action.result and "card" in action.result:
            card = ActionResultCard.model_validate(action.result["card"])
            return ActionOutcome(action_id=action.id, status=action.status, message=card.message, card=card)
        message = STATUS_MESSAGES.get(action.status, action.status.value)
        if action.error and action.status in (ActionStatus.failed, ActionStatus.stale):
            message = f"{message} ({action.error})"
        card = ActionResultCard(action_id=action.id, action_type=action.action_type, status=action.status,
                                title=action.card.title if action.card else action.action_type, message=message)
        return ActionOutcome(action_id=action.id, status=action.status, message=message, card=card)
