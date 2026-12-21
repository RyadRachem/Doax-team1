"""Meter native tool turns once, at the provider boundary, never replay mutable tool state."""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import sqlite3
from time import perf_counter
from types import SimpleNamespace
from uuid import uuid4

from app import llm
from app.audit import CURRENT
from app.core.exceptions import LLMUnavailableError
from app.limits import LIMITS, demo, disabled, usage


@contextmanager
def meter(model, messages, kwargs):
    live = getattr(model,"_llm_type","") != "groq-chat"
    provider = "etic" if live else "groq"
    raw = json.dumps([m.model_dump(mode="json") for m in messages],sort_keys=True)
    tools = json.dumps(kwargs.get("tools",[]),sort_keys=True,default=str)
    size = len((raw+tools).encode())
    if disabled() or demo() or size > LIMITS.max_context_bytes:
        raise LLMUnavailableError("Native tool calls disabled or context too large.")
    run = CURRENT.get()
    name = model.model_name
    system = [m.content for m in messages if m.type=="system"]
    prompt_hash = sha256(json.dumps(system,sort_keys=True).encode()).hexdigest()
    input_hash = sha256((raw+tools).encode()).hexdigest()
    key = sha256(f"{provider}|{name}|{model.temperature}|{input_hash}".encode()).hexdigest()
    reserve = size + LIMITS.max_output_tokens + 256
    llm.DATABASE.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(llm.DATABASE,timeout=10)) as db:
        db.executescript(llm.SCHEMA)
        with db:
            db.execute("BEGIN IMMEDIATE")
            if live and usage(db)+reserve > LIMITS.quota*LIMITS.budget_share:
                raise LLMUnavailableError("Gateway budget exhausted.")
            call_id = db.execute("""INSERT INTO llm_call_log(run_id,prompt_name,prompt_version,
                prompt_hash,model,temperature,provider,input_hash,cache_key,cache_hit,error)
                VALUES(?,'native_tool_chat',0,?,?,?,?,?,?,0,'interrupted')""",
                (run.id if run else uuid4().hex,prompt_hash,name,model.temperature or 0,
                 provider,input_hash,key)).lastrowid
            if live:
                db.execute("INSERT INTO token_reservations VALUES(?,?)",(call_id,reserve))
        result = {}
        started = perf_counter()
        try:
            yield result
        finally:
            reply = result.get("reply")
            error = None if reply else "provider_error"
            counts = (reply.llm_output or {}).get("token_usage") or {} if reply else {}
            meta = getattr(reply.generations[0].message,"usage_metadata",None) or {} if reply and reply.generations else {}
            incoming = meta.get("input_tokens",counts.get("prompt_tokens"))
            outgoing = meta.get("output_tokens",counts.get("completion_tokens"))
            with db:
                db.execute("""UPDATE llm_call_log SET input_tokens=?,output_tokens=?,latency_ms=?,error=?
                    WHERE id=?""",(incoming,outgoing,(perf_counter()-started)*1000,error,call_id))
            if run:
                run.action("llm",{"cache":"bypass","prompt_hash":prompt_hash},error or "tool turn",
                           prompt=SimpleNamespace(name="native_tool_chat",version=0), model=name,
                           incoming=incoming or 0,outgoing=outgoing or 0,hit=False)


class Metered:
    def _generate(self, messages, *args, **kwargs):
        with meter(self,messages,kwargs) as result:
            result["reply"] = super()._generate(messages,*args,**kwargs)
            return result["reply"]

    async def _agenerate(self, messages, *args, **kwargs):
        with meter(self,messages,kwargs) as result:
            result["reply"] = await super()._agenerate(messages,*args,**kwargs)
            return result["reply"]
