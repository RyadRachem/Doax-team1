"""The agents need a model with native tool calling (a scripted model in the other tests hides this)."""
from pydantic import BaseModel

import app.core.llm as llm
from app.core.config import Settings


class Ping(BaseModel):
    text: str


def test_agent_model_supports_tool_calling(monkeypatch):
    settings = Settings(llm_provider="openai_compatible", llm_api_key="test-key", llm_base_url="https://example.com/v1",
                        llm_model="some-model")
    monkeypatch.setattr(llm, "get_settings", lambda: settings)
    model = llm.get_agent_model()
    model.bind_tools([Ping])  # raised NotImplementedError with the single-prompt model


def test_app_agents_use_the_tool_calling_model():
    import inspect

    from app import main
    from app.orchestration.kits import LLMKitWriter
    from app.runtime.agent import ChatAgent
    assert "get_agent_model" in inspect.getsource(main.create_app)
    assert inspect.signature(ChatAgent.__init__).parameters["model_factory"].default is llm.get_agent_model
    assert inspect.signature(LLMKitWriter.__init__).parameters["model_factory"].default is llm.get_agent_model
