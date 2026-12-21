"""Live, single-request smoke check. Never prints credentials or response content."""
import sys

from app.core.gateway import BASE_URL, MODEL, Gateway, GatewayError
from app.llm import LLM
from app.prompts.loader import load_prompt


def main():
    print(f"POST {BASE_URL}/chat/completions")
    print(f"Requested model: {MODEL}")
    try:
        llm = LLM(Gateway())
        prompt = load_prompt("provider_check")
        print(f"Run ID: {llm.run_id}")
        llm.call(prompt_name=prompt.name, prompt_version=prompt.version, user_input="Hello!", cache=False)
    except GatewayError as exc:
        print(f"{exc.code}: {exc}", file=sys.stderr)
        return 1
    print("Received a nonempty assistant message.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
