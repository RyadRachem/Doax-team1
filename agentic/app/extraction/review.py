"""Optional review of conflicting evidence. No source text enters the model request."""
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from groq import Groq, GroqError

from app.core.gateway import Gateway, GatewayError
from app.llm import BudgetExhausted, DATABASE, GroqTransport, LLM
from app.prompts.loader import PromptError, load_prompt
from app.schemas.candidate import EvidenceType, Record


class Verdict(Record):
    labels: dict[str, EvidenceType]


class EvidenceReviewer:
    def __init__(self, transport, version, database, run_id):
        self.llm = LLM(transport, database=database, run_id=run_id)
        self.prompt = load_prompt("evidence_extraction", version)

    def request(self, payload, validate, allow_request):
        return self.llm.call(prompt_name=self.prompt.name, prompt_version=self.prompt.version,
                             user_input=payload, validate=validate, allow_request=allow_request)


def gateway_reviewer(client: Gateway, *, version=None, database=DATABASE, run_id=None):
    return EvidenceReviewer(client, version, database, run_id)


def groq_reviewer(client: Groq, model: str, *, version=None, database=DATABASE, run_id=None):
    return EvidenceReviewer(GroqTransport(client, model), version, database, run_id)


@dataclass
class ReviewSession:
    """One run's quota and counters. The default mode only identifies conflicts."""
    ask: EvidenceReviewer | Callable[[str], str] | None = None
    max_calls: int = 0
    counts: Counter = field(default_factory=lambda: Counter(ambiguous_passages=0, calls=0))
    events: list[dict] = field(default_factory=list)

    def resolve(self, section: str, cues: list[str], size: int, options: list[EvidenceType],
                source_id: str) -> list[EvidenceType]:
        self.counts["ambiguous_passages"] += 1
        labels = ["mentioned_only"] * size
        if self.ask is None:
            status = "local_only"
        elif not cues or len(cues) > 64 or size > 8:
            status = "insufficient_context"
        else:
            keys = [f"s{i}" for i in range(size)]
            allowed = [*options, "mentioned_only"]
            payload = json.dumps({"section": section, "cues": cues,
                                  "skills": keys, "allowed": allowed})

            def validate(text):
                verdict = Verdict.model_validate_json(text).labels
                if set(verdict) != set(keys) or not set(verdict.values()).issubset(allowed):
                    raise ValueError("Unsupported evidence labels")
                return [verdict[key] for key in keys]

            try:
                permitted = self.counts["calls"] < self.max_calls
                if isinstance(self.ask, EvidenceReviewer):
                    result = self.ask.request(payload, validate, permitted)
                    labels = validate(result.text)
                    status = "cached" if result.cache_hit else "reviewed"
                elif permitted:
                    # Scripted test doubles never contact a provider.
                    labels = validate(self.ask(payload))
                    status = "reviewed"
                else:
                    status = "budget_exhausted"
            except BudgetExhausted:
                status = "budget_exhausted"
            except PromptError:
                raise
            except ValueError:
                status = "invalid_reply"
            except GatewayError as exc:
                status = exc.code
            except (GroqError, TimeoutError, ConnectionError):
                status = "unavailable"
            if status not in {"cached", "budget_exhausted"}:
                self.counts["calls"] += 1
            if status in {"quota", "authentication", "rate_limit"}:
                self.max_calls = self.counts["calls"]
        self.counts[status] += 1
        self.events.append({"chunk_id": source_id, "possible_types": options, "status": status})
        return labels
