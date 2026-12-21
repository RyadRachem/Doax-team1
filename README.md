# Doxa Recruitment Platform (Training Camp XIII)

## Project Structure
```text
doxa-recruitment/
├── backend/          # Core API, DB, Auth/RBAC (6 roles), 9-step workflow
├── frontend/         # UI for the 6 actor spaces + AI chat interface
├── agentic/          # RAG (CV search), chatbot actions, AI orchestration
├── docs/             # API contracts (JSON/Swagger) & Figma links
└── docker-compose.yml
```

## Run the backend (Docker)

```bash
docker compose up -d --build     # database + Mailpit + API (migrates and seeds at start)
docker compose logs -f api       # follow the API logs
docker compose down              # stop everything (data is kept in the pgdata volume)
docker compose down -v           # stop and erase the database
```

| Service | URL |
|---|---|
| API | http://localhost:8000 (Swagger: http://localhost:8000/docs) |
| PostgreSQL 18 | localhost:5433, user/password/db `doxa` |
| Mailpit (emails) | http://localhost:8025 |

Seed accounts: `hr@doxa.local` (password `FIRST_HR_PASSWORD` in `backend/.env`), and
`manager@`, `recruiter@`, `evaluator@`, `assessor@doxa.local` (password `SEED_DEMO_PASSWORD`).
Copy `backend/.env.example` to `backend/.env` first on a new machine.

Demo data (dev only, once the containers are up; run from `backend/`):

```bash
.venv/Scripts/python scripts/seed_cv_demo.py          # the CV example from docs/
.venv/Scripts/python scripts/seed_evaluation_demo.py  # stage 7: evaluator, 4 assessors, 5 shortlisted candidates
```
The extra assessors are `assessor2@`, `assessor3@`, `assessor4@doxa.local` (password `SEED_DEMO_PASSWORD`).

See [Agentic workflow diagrams and model map](docs/agentic-workflows.md) for the agent roles, workflow paths,
and configured models. The full technical documentation package (architecture, agent workflows, database,
engineering decisions, testing and roadmap) is in [docs/technical](docs/technical/README.md).
