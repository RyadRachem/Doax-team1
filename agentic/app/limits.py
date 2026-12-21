"""Process-local limits, plus atomic reservations in the shared provider call log."""
from contextlib import contextmanager
import os
from pathlib import Path
from threading import Lock
import yaml
from pydantic import BaseModel, ConfigDict, Field, PositiveInt


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid",frozen=True)
    quota: PositiveInt
    budget_share: float = Field(gt=0,le=1)
    max_output_tokens: PositiveInt
    demo_output_tokens: PositiveInt
    max_context_bytes: PositiveInt
    max_message: PositiveInt
    max_search: int = Field(gt=0,le=500)
    max_steps: PositiveInt
    max_calls: PositiveInt
    max_replans: PositiveInt
    per_minute: PositiveInt
    max_concurrent: PositiveInt
    timeout_seconds: PositiveInt
    max_batch: PositiveInt


LIMITS = Limits.model_validate(yaml.safe_load(Path(__file__).with_name("config").joinpath("limits.yaml").read_text()))
ACTIVE = set()
LOCK = Lock()


def demo():
    return os.getenv("DOXA_DEMO") == "1"


def disabled():
    return os.getenv("DOXA_KILL_SWITCH") == "1"


@contextmanager
def exclusive(key):
    from app.guardrails import Blocked
    with LOCK:
        if key in ACTIVE or len(ACTIVE) >= LIMITS.max_concurrent:
            raise Blocked("busy")
        ACTIVE.add(key)
    try:
        yield
    finally:
        with LOCK:
            ACTIVE.remove(key)


def usage(db):
    return db.execute("""SELECT COALESCE(SUM(COALESCE(input_tokens+output_tokens,
        (SELECT amount FROM token_reservations WHERE call_id=llm_call_log.id),0)),0)
        FROM llm_call_log WHERE provider='etic' AND cache_hit=0""").fetchone()[0]
