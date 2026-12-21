from collections.abc import Callable
from datetime import date

from app.actions.application_decision import DecideApplication
from app.actions.base import ActionSpec
from app.actions.candidate_magic_link import CandidateRescheduleRequest
from app.actions.candidate_message import DraftCandidateMessage
from app.actions.declare_unavailability import DeclareUnavailability
from app.actions.evaluation_reminders import RemindMissingEvaluations
from app.actions.replace_assessor import ReplaceAssessor
from app.actions.reschedule import RescheduleAfterWithdrawal
from app.actions.schedule_shortlist import ScheduleShortlist
from app.orchestration.engine import Engine


def build_actions(engine: Engine | None = None, today: Callable[[], date] = date.today) -> dict[str, ActionSpec]:
    """Every action the assistant can prepare. Orchestrated ones need the engine."""
    specs: list[ActionSpec] = [
        RescheduleAfterWithdrawal(),
        DraftCandidateMessage(),
        CandidateRescheduleRequest(),
        DeclareUnavailability(today),
        ReplaceAssessor(today),
        RemindMissingEvaluations(),
        DecideApplication(),
    ]
    if engine is not None:
        specs.append(ScheduleShortlist(engine, today))
    return {spec.action_type: spec for spec in specs}
