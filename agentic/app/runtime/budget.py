"""Limits for one request, so the agent never loops forever or burns the quota."""

import json
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class AgentLimits:
    max_tool_calls: int = 8
    max_seconds: float = 60.0
    max_tokens: int = 30_000


class BudgetExceeded(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class RunBudget:
    def __init__(self, limits: AgentLimits):
        self.limits = limits
        self.started = time.monotonic()
        self.tool_calls = 0
        self.tokens = 0
        self._seen: set[str] = set()

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def check(self) -> None:
        if self.elapsed() > self.limits.max_seconds:
            raise BudgetExceeded("temps maximum dépassé")
        if self.tokens > self.limits.max_tokens:
            raise BudgetExceeded("volume de calcul maximum dépassé")

    def count_tool_call(self, name: str, args: dict) -> None:
        key = name + json.dumps(args, sort_keys=True, default=str)
        if key in self._seen:  # same tool, same input: the agent is going in circles
            raise BudgetExceeded("même opération demandée deux fois")
        self._seen.add(key)
        self.tool_calls += 1
        if self.tool_calls > self.limits.max_tool_calls:
            raise BudgetExceeded("nombre maximum d'opérations atteint")

    def add_usage(self, message) -> None:
        usage = getattr(message, "usage_metadata", None) or {}
        self.tokens += int(usage.get("total_tokens", 0) or 0)
