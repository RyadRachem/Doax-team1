import sqlite3
from contextlib import closing
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import BaseModel

from app import llm
from app.actions.registry import build_actions
from app.core import llm as factory
from app.core.config import Settings
from app.core.exceptions import LLMUnavailableError
from app.limits import usage
from app.runtime.agent import PREPARE_ARGS, PREPARE_HELP


class Ping(BaseModel):
    text: str


def test_all_registered_actions_have_tools():
    names = set(build_actions(Mock(workflows={})))
    assert names == set(PREPARE_ARGS) == set(PREPARE_HELP)
    assert all(PREPARE_HELP[name].strip() and issubclass(PREPARE_ARGS[name],BaseModel) for name in names)


def test_tool_turn_counted_once(monkeypatch,tmp_path):
    from langchain_openai import ChatOpenAI
    settings = Settings(llm_provider="openai_compatible",llm_model="test",llm_api_key="fixture",
                        llm_base_url="https://example.invalid/v1")
    monkeypatch.setattr(factory,"get_settings",lambda:settings)
    monkeypatch.setattr(llm,"DATABASE",tmp_path/"calls.db")
    message = AIMessage(content="",tool_calls=[dict(id="1",name="Ping",args={"text":"ok"})],
                        usage_metadata=dict(input_tokens=13,output_tokens=4,total_tokens=17))
    provider = Mock(return_value=ChatResult(generations=[ChatGeneration(message=message)],
                                           llm_output={"token_usage":{"prompt_tokens":13,"completion_tokens":4}}))
    monkeypatch.setattr(ChatOpenAI,"_generate",provider)
    bound = factory.get_agent_model().bind_tools([Ping])
    assert bound.invoke([HumanMessage(content="ping")]).tool_calls[0]["name"]=="Ping"
    with closing(sqlite3.connect(llm.DATABASE)) as db:
        assert db.execute("SELECT count(*),sum(cache_hit) FROM llm_call_log").fetchone()==(1,0)
        assert usage(db)==17
    monkeypatch.setenv("DOXA_KILL_SWITCH","1")
    with pytest.raises(LLMUnavailableError):
        bound.invoke("another")
    provider.assert_called_once()


def test_clarifier_does_not_bind_tools(tmp_path):
    from app.manager.interview import GroqAssistantLLM
    from app.schemas.recruitment import RecruitmentDraft
    transport = Mock(provider="fixture",model="test")
    transport._complete.return_value = ('{"job_title":"Developer"}',2,1)
    model = factory.UnifiedGatewayChatModel(llm.LLM(transport,database=tmp_path/"db"))
    assistant = GroqAssistantLLM(model_factory=lambda:model)
    assert assistant.extract(RecruitmentDraft(), [], "Developer").job_title=="Developer"
    transport._complete.assert_called_once()
