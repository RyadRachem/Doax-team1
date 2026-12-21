# Doxa agentic service

AI service for the Doxa recruitment platform. Current feature: the **hiring request assistant**. A manager
describes a need in a normal conversation, the assistant asks only about what is missing, and the manager sends a
structured request to HR. HR receives it together with automatic checks and research results.

## Run it

```bash
cd agentic
python -m venv .venv
.venv\Scripts\activate          # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # then fill in the LLM settings below
uvicorn app.main:app --reload --port 8001
```

LLM settings in `.env`, for the coaches' gateway (it uses the OpenAI API format):

```
LLM_PROVIDER=openai_compatible
LLM_API_KEY=<your key>
LLM_BASE_URL=https://ai-gateway.etic-club.com/v1
LLM_MODEL=ai-grid/Qwen/Qwen4-35B-A3B
```

`LLM_PROVIDER=groq` with `GROQ_API_KEY` also works.

Open http://localhost:8001/docs to try every endpoint.

Until the backend's login exists, every call needs two headers: `X-User-Id` (any id) and `X-User-Role`
(`manager`, `hr`, `recruiter`, `internal_evaluator`, `assessor` or `candidate`).

## Tests

```bash
pytest
```

The tests use a fake model, so they need neither a key nor a network.

## How a conversation works

1. The manager writes, e.g. "Je cherche un développeur".
2. The model extracts what the message says. Plain code merges it into the draft and drops any skill the manager
   never wrote, so nothing is invented.
3. Plain code lists what HR still needs, most important first (`app/manager/validation.py`).
4. If something is missing, the model asks one natural question about it. A detailed first message gets few or
   no questions.
5. When nothing is missing, or after `MAX_QUESTIONS`, the assistant shows a summary. The manager corrects it in
   the chat or clicks **Send to HR**.
6. On sending, the research step (`app/manager/research.py`) looks for similar requests, an already open
   recruitment for the same job, CVs in the system with the must-have skills, and past results for similar jobs.
   HR receives the request with the checks (`review`) and the research (`briefing`).

## Endpoints

| Method | Path | Who |
|---|---|---|
| GET | `/health` | anyone |
| POST | `/manager/request-assistant/conversations` | manager: start, optionally with a first message |
| GET | `/manager/request-assistant/conversations` | manager: my conversations |
| GET | `/manager/request-assistant/conversations/{id}` | manager: reopen, with history and draft |
| POST | `/manager/request-assistant/conversations/{id}/messages` | manager: send a message |
| POST | `/manager/request-assistant/conversations/{id}/submit` | manager: the Send to HR button, `{"confirm": true}` |
| PATCH | `/manager/request-assistant/conversations/{id}` | manager: rename or archive |
| GET | `/hr/hiring-requests` and `/hr/hiring-requests/{id}` | HR: mock of the backend view |

## Layout

```
app/
  main.py               FastAPI app
  core/                 config, model access, errors, user context
  api/                  HTTP routes
  manager/              request assistant: conversation, draft, checks, research, prompts
  memory/               saved conversations (SQLite)
  database/             SQLite connection and tables
  schemas/              request and conversation formats
  tools/                backend client (mock + HTTP), stand-ins for Fadoua's tools, mock data
tests/
```

## What is mocked for now

- **Backend:** `BACKEND_MODE=mock` uses `app/tools/mock_data.py` and stores sent requests in the local SQLite
  file. The endpoints we expect from the backend are in `../docs/agentic-contracts.md`.
- **Fadoua's tools:** `compare_roles` and `search_cvs` in `app/tools/ai_tools.py` are simple stand-ins with the
  same names.
- **Login:** the `X-User-*` headers stand in for the JWT.
