"""A small, reusable agent: an LLM with its own tools, which ends by calling a "finish" tool.

    task ─► model ─► tool call? ─► run the tool (code) ─► result back as <data> ─► model ─► ...
                        │
                        └─► finish tool ─► its arguments are validated (Pydantic) ─► returned to the caller

Every specialist agent (evaluation plan, staffing, scheduling, interview kit) and the supervisor are built from
this. Limits come from RunBudget: tool calls, time, tokens, and the same call twice.
"""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import BaseModel, ValidationError

from app.core.exceptions import AgentError
from app.core.llm import clean_reply
from app.guardrails.injection import DATA_RULE, wrap_untrusted
from app.runtime.budget import AgentLimits, BudgetExceeded, RunBudget

logger = logging.getLogger(__name__)

Log = Callable[[str, str], None]  # (status, text) -> added to the run's trace


@dataclass
class AgentTool:
    name: str
    description: str
    args_model: type[BaseModel]
    run: Callable[[BaseModel], dict]  # a result with "final": True ends the agent's run

    def schema(self) -> dict:
        return _schema(self.name, self.description, self.args_model)


@dataclass
class AgentOutcome:
    report: BaseModel | None = None     # the finish tool's validated arguments
    final: dict | None = None           # the result of a tool that ended the run
    error: str | None = None
    tool_calls: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.error is None


def _schema(name: str, description: str, model: type[BaseModel]) -> dict:
    tool = convert_to_openai_tool(model)  # resolves nested models into one plain JSON schema
    tool["function"]["name"] = name
    tool["function"]["description"] = description
    return tool


NUDGE = ("[Contrôle automatique] Tu dois terminer en appelant l'outil « {finish} ». N'écris pas la réponse en texte.")


class ToolLoopAgent:
    def __init__(self, name: str, label: str, system_prompt: str, tools: list[AgentTool],
                 finish_name: str, finish_description: str, finish_model: type[BaseModel],
                 model_factory: Callable, limits: AgentLimits, log: Log | None = None, add_data_rule: bool = True,
                 log_tools: bool = True):
        self.name = name
        self.label = label  # shown in the trace, e.g. "Agent staffing"
        self.system_prompt = system_prompt
        self.tools = {t.name: t for t in tools}
        self.finish_name = finish_name
        self.finish_description = finish_description
        self.finish_model = finish_model
        self.model_factory = model_factory
        self.limits = limits
        self.log = log or (lambda status, text: None)
        self.add_data_rule = add_data_rule
        self.log_tools = log_tools  # off when the tools log themselves (the supervisor's delegations)

    def run(self, task: str) -> AgentOutcome:
        outcome = AgentOutcome()
        try:
            model = self.model_factory().bind_tools(
                [t.schema() for t in self.tools.values()]
                + [_schema(self.finish_name, self.finish_description, self.finish_model)])
        except Exception as exc:  # no API key, provider down...
            outcome.error = f"modèle indisponible ({type(exc).__name__})"
            return outcome

        system = f"{self.system_prompt}\n\n{DATA_RULE}" if self.add_data_rule else self.system_prompt
        messages = [SystemMessage(system), HumanMessage(task)]
        budget, nudged = RunBudget(self.limits), False
        try:
            while True:
                budget.check()
                reply = self._invoke(model, messages)
                budget.add_usage(reply)
                messages.append(reply)
                thought = " ".join(clean_reply(str(reply.content or "")).replace("*", "").split())
                if thought and reply.tool_calls:
                    self.log("thought", f"{self.label} : {thought if len(thought) <= 200 else thought[:197] + '…'}")
                if not reply.tool_calls:
                    if nudged:
                        outcome.error = "l'agent n'a pas rendu de résultat"
                        return outcome
                    nudged = True
                    messages.append(HumanMessage(NUDGE.format(finish=self.finish_name)))
                    continue
                for call in reply.tool_calls:
                    budget.count_tool_call(call["name"], call.get("args") or {})
                    outcome.tool_calls += 1
                    if call["name"] == self.finish_name:
                        try:
                            outcome.report = self.finish_model.model_validate(call.get("args") or {})
                            return outcome
                        except ValidationError as exc:
                            result = {"status": "invalid", "message": f"Résultat mal formé : {str(exc)[:300]}"}
                    else:
                        result = self._run_tool(call)
                        if result.get("final"):
                            outcome.final = result
                            return outcome
                    messages.append(ToolMessage(
                        content=wrap_untrusted(call["name"], json.dumps(result, ensure_ascii=False, default=str)),
                        tool_call_id=call["id"]))
        except BudgetExceeded as exc:
            outcome.error = f"limite atteinte ({exc.reason})"
        except AgentError as exc:
            outcome.error = exc.message
        return outcome

    def _run_tool(self, call: dict) -> dict:
        tool = self.tools.get(call["name"])
        if tool is None:
            return {"status": "forbidden", "message": f"Outil inconnu pour {self.label}."}
        try:
            args = tool.args_model.model_validate(call.get("args") or {})
        except ValidationError as exc:
            return {"status": "invalid", "message": str(exc)[:300]}
        if self.log_tools:
            self.log("tool", f"{self.label} · {call['name']}({_short_args(call.get('args'))})")
        try:
            return tool.run(args)
        except AgentError as exc:
            return {"status": "error", "message": exc.message}
        except Exception as exc:  # a failing tool must not crash the agent
            logger.exception("tool %s of %s failed", tool.name, self.name)
            return {"status": "error", "message": f"L'outil a échoué ({type(exc).__name__})."}

    @staticmethod
    def _invoke(model, messages) -> AIMessage:
        try:
            return model.invoke(messages)
        except Exception as exc:
            logger.warning("LLM call failed: %s: %s", type(exc).__name__, str(exc)[:300])
            raise AgentError(f"appel au modèle impossible ({type(exc).__name__})") from exc


def _short_args(args: dict | None) -> str:
    if not args:
        return ""
    text = ", ".join(f"{k}={v}" for k, v in args.items() if v not in (None, "", []))
    return text if len(text) <= 80 else text[:77] + "…"
