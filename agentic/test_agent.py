from dotenv import load_dotenv
from groq import Groq

from app.llm import GroqTransport, LLM
from app.prompts.loader import load_prompt

if __name__ == "__main__":
    load_dotenv()
    prompt = load_prompt("provider_check")
    with Groq(max_retries=0, timeout=15) as client:
        llm = LLM(GroqTransport(client, "openai/gpt-oss-20b"))
        reply = llm.call(prompt_name=prompt.name, prompt_version=prompt.version,
                         user_input="TC13 OK", cache=False)
        print(reply.text)
