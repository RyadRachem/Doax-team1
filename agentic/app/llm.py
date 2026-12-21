"""Single prompt-aware boundary for model calls. Store metadata separately from replies."""
from contextlib import closing
from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
from time import perf_counter, time
from app.audit import CURRENT
from app.limits import LIMITS, demo, disabled, usage
from app.guardrails import Blocked, MARKER, POLICY, check_fields, output_check
from uuid import uuid4

from app.core.gateway import GatewayError
from app.prompts.loader import DIRECTORY, PromptError, load_prompt

DATABASE = Path(__file__).resolve().parents[1] / "data" / "llm.sqlite3"
SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_call_log (
    id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    run_id TEXT NOT NULL, prompt_name TEXT NOT NULL, prompt_version INTEGER NOT NULL,
    prompt_hash TEXT NOT NULL, model TEXT NOT NULL, temperature REAL NOT NULL,
    input_tokens INTEGER, output_tokens INTEGER, latency_ms REAL, cache_hit INTEGER NOT NULL,
    error TEXT, provider TEXT NOT NULL, input_hash TEXT NOT NULL, cache_key TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS calls_by_run ON llm_call_log(run_id);
CREATE INDEX IF NOT EXISTS calls_by_prompt ON llm_call_log(prompt_name, prompt_version, prompt_hash);
CREATE TABLE IF NOT EXISTS llm_cache (cache_key TEXT PRIMARY KEY, reply TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS token_reservations (call_id INTEGER PRIMARY KEY, amount INTEGER NOT NULL);
"""


@dataclass(frozen=True)
class Result:
    text: str = field(repr=False)
    cache_hit: bool
    cache_key: str


class BudgetExhausted(Exception):
    """No cached reply and no permission to spend another request."""


def verify_recorded(database=DATABASE, root=DIRECTORY):
    """Also detect attempts to change the release manifest after a local run."""
    if not database.exists():
        return
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for name, version, digest in db.execute(
                "SELECT DISTINCT prompt_name,prompt_version,prompt_hash FROM llm_call_log "
                "WHERE NOT (prompt_name='native_tool_chat' AND prompt_version=0)"):
            prompt = load_prompt(name, version, root=root)
            if digest != prompt.hash:
                raise PromptError(f"Recorded hash differs for {prompt.filename}")


class GroqTransport:
    provider = "groq"

    def __init__(self, client, model: str):
        self.client = client
        self.model = model

    def _complete(self, messages, temperature, *, json_mode):
        options = {"response_format": {"type": "json_object"}} if json_mode else {}
        response = self.client.chat.completions.create(
            model=self.model, messages=messages, temperature=temperature,
            max_completion_tokens=1024, **options)
        if not response.choices or response.choices[0].finish_reason not in (None, "stop"):
            raise GatewayError("incomplete", "Incomplete response")
        usage = response.usage
        return (response.choices[0].message.content or "",
                usage.prompt_tokens if usage else None, usage.completion_tokens if usage else None)


def cache_key(*, prompt_name, prompt_version, model, temperature, input_hash, prompt_hash, provider):
    parts = [prompt_name, prompt_version, model, float(temperature), input_hash, prompt_hash, provider]
    return sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


class LLM:
    def __init__(self, transport, *, run_id=None, database=DATABASE, root=DIRECTORY):
        self.transport = transport
        self.run_id = run_id or uuid4().hex
        self.database = Path(database)
        self.root = root

    def call(self, *, prompt_name: str, prompt_version: int, user_input: str, temperature=0.0,
             cache=True, allow_request=True, validate=None) -> Result:
        if type(prompt_version) is not int:
            raise PromptError("An explicit integer version is required")
        if not user_input.strip() or not math.isfinite(temperature) or not 0 <= temperature <= 2:
            raise ValueError("Invalid input or temperature")
        started = perf_counter()
        prompt = load_prompt(prompt_name, prompt_version, root=self.root)
        system = prompt.text
        payload = user_input
        policy = "" if prompt_name == "provider_check" else POLICY
        if policy:
            system += "\n\n" + policy + MARKER
        if prompt_name in {"cv_profile_extraction","answer_writer","why_not"}:
            payload = "<untrusted>\n" + user_input.replace("<", "\\u003c").replace(">", "\\u003e") + "\n</untrusted>"
        meta = dict(prompt_name=prompt.name, prompt_version=prompt.version, prompt_hash=prompt.hash,
                    model=self.transport.model, temperature=float(temperature),
                    provider=self.transport.provider, input_hash=sha256((policy+payload).encode()).hexdigest())
        key = cache_key(**meta)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.database, timeout=10)) as db:
            db.executescript(SCHEMA)
            if db.execute("""SELECT 1 FROM llm_call_log WHERE prompt_name=:prompt_name AND
                          prompt_version=:prompt_version AND prompt_hash<>:prompt_hash LIMIT 1""", meta).fetchone():
                raise PromptError(f"Recorded hash differs for {prompt.filename}")
            row = db.execute("SELECT reply FROM llm_cache WHERE cache_key=?", (key,)).fetchone() if cache else None
            hit = row is not None
            size = len(system.encode()) + len(payload.encode())
            if size > LIMITS.max_context_bytes or (not hit and (not allow_request or disabled() or demo())):
                raise BudgetExhausted()
            with db:
                db.execute("BEGIN IMMEDIATE")
                reserve = size + LIMITS.max_output_tokens + 256
                live = not hit and self.transport.provider == "etic"
                if live and usage(db)+reserve > LIMITS.quota * LIMITS.budget_share:
                    raise BudgetExhausted()
                call_id = db.execute("""INSERT INTO llm_call_log
                    (run_id,prompt_name,prompt_version,prompt_hash,model,temperature,provider,input_hash,
                     cache_key,cache_hit,error) VALUES (:run_id,:prompt_name,:prompt_version,:prompt_hash,
                     :model,:temperature,:provider,:input_hash,:key,:hit,'interrupted')""",
                    dict(meta, run_id=self.run_id, key=key, hit=hit)).lastrowid
                if live:
                    db.execute("INSERT INTO token_reservations VALUES(?,?)",(call_id,reserve))
            incoming = outgoing = None
            error = "provider_error"
            try:
                if hit:
                    text = row[0]
                    incoming = outgoing = 0
                else:
                    text, incoming, outgoing = self.transport._complete(
                        [{"role": "system", "content": system}, {"role": "user", "content": payload}],
                        float(temperature), json_mode=prompt.name != "provider_check")
                error = "invalid_reply"
                if not text.strip():
                    raise GatewayError("invalid_response", "Empty response")
                try:
                    output_check(text)
                    if prompt_name != "provider_check":
                        try:
                            check_fields(json.loads(text))
                        except json.JSONDecodeError:
                            pass  # Caller validates the expected schema.
                    if prompt.text.strip() in text:
                        raise Blocked("prompt_leak")
                except Blocked:
                    raise GatewayError("unsafe_output", "Blocked unsafe model output") from None
                if validate:
                    validate(text)
                error = None
                return Result(text, hit, key)
            except GatewayError as exc:
                error = exc.code
                raise
            finally:
                with db:
                    db.execute("""UPDATE llm_call_log SET input_tokens=?, output_tokens=?,
                               latency_ms=?, error=? WHERE id=?""",
                               (incoming, outgoing, (perf_counter()-started)*1000, error, call_id))
                    if cache and not error and not hit:
                        db.execute("INSERT OR IGNORE INTO llm_cache VALUES (?,?)", (key, text))
                run = CURRENT.get()
                if run:
                    run.action("llm", {"temperature":temperature}, error or "validated",
                               started=time()-(perf_counter()-started), prompt=prompt, model=self.transport.model,
                               incoming=incoming, outgoing=outgoing, hit=hit)
