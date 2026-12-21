from app.actions.base import ActionSpec
from app.actions.reschedule import RescheduleAfterWithdrawal

ACTIONS: dict[str, ActionSpec] = {spec.action_type: spec for spec in [
    RescheduleAfterWithdrawal(),
]}
