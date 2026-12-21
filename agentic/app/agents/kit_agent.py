"""Interview kit agent: writes the questions for one candidate. It may question the candidate's CV (RAG) first.

The candidate is fixed by code: the agent cannot look at any other CV. Its answer is checked by check_draft
(criteria, personal questions) in the workflow, exactly like the single-call writer.
"""

from collections.abc import Callable

from pydantic import BaseModel, Field

from app.agents.loop import AgentTool, ToolLoopAgent
from app.core.exceptions import AgentError
from app.orchestration.kits import KitDraft, kit_messages
from app.runtime.budget import AgentLimits
from app.schemas.scheduling import ShortlistedCandidate
from app.tools.rag_client import RagClient

KIT_LIMITS = AgentLimits(max_tool_calls=4, max_seconds=60, max_tokens=30_000)


class AskCvArgs(BaseModel):
    question: str = Field(..., max_length=300, description="Question sur le CV du candidat, ex. expérience PostgreSQL")


class KitAgent:
    """Implements KitWriter: write(candidate, criteria, job_title) -> KitDraft."""

    def __init__(self, model_factory: Callable, rag: RagClient, limits: AgentLimits = KIT_LIMITS):
        self.model_factory = model_factory
        self.rag = rag
        self.limits = limits

    def write(self, candidate: ShortlistedCandidate, criteria: list[str], job_title: str) -> KitDraft:
        system, human = kit_messages(candidate, criteria, job_title)
        tool = AgentTool("ask_cv", "Cherche des passages du CV de ce candidat (et seulement lui).", AskCvArgs,
                         lambda a: {"passages": self.rag.search_cv(candidate, a.question)})
        agent = ToolLoopAgent("interview_kit", "Agent kit d'entretien", str(system.content), [tool], "report",
                              "Rend le kit d'entretien.", KitDraft, self.model_factory, self.limits,
                              add_data_rule=False)
        outcome = agent.run(str(human.content))
        if outcome.report is None:
            raise AgentError(outcome.error or "kit non rendu")
        return outcome.report
