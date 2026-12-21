# AGENTS.md — Doxa Agentic AI (`Doax-team1`)

Instructions, conventions, and live progress for AI coding agents working on Fadoua's part of **Doxa** (Training Camp XIII).

---

## 1. Repository & Branch Rules

- **Repository:** `Doax-team1` (`https://github.com/RyadRachem/Doax-team1`)
- **Your active branch:** `agentic-fadoua`
- **Other branches (do NOT modify directly):**
  - `agentic-ryad` — Teammate Ryad's conversational AI / manager chatbot work
  - `backend` — Backend team's API & database implementation
  - `main` — Base branch
- **Sensitive / local-only files:** Never commit `.env`, API keys, `agentic/cvs/` (400 PDF resumes), or `agentic/data/`.

---

## 2. Environment & Commands

Run commands from `Doax-team1/agentic/` using the shared virtual environment at `../../.venv`:

```powershell
# Activate virtual environment (from Doax-team1\agentic)
..\..\.venv\Scripts\Activate.ps1

# Run all unit tests
python -m unittest discover -s tests
```

---

## 3. Working Rules (Required for Every Task)

1. Structure each phase/step update with:
   - **Step plan**
   - **What I did**
   - **How to run and test**
   - **What could go wrong**
2. **Stop at the end of each sub-phase** (e.g., V1, V2, V3, V4, V5) and wait for explicit user approval before starting the next sub-phase.
3. Verify all changes by running the relevant `unittest` suite before reporting completion.

---

## 4. Project Layout (`Doax-team1/agentic/`)

- `app/core/` — Shared core utilities & LLM gateway integration
- `app/extraction/` — CV PDF parsing, cleaning (`cleaner.py`), sectioning, profile & evidence extraction
- `app/rag/` — Embeddings, ChromaDB vector index, hybrid search, recruiter criteria extraction
- `app/roles/` — Role comparison, missing-info checks, integration preview with Ryad's chatbot & backend
- `app/schemas/` — Data schemas & contracts
- `app/prompts/` — Versioned prompt files (`<name>.v<N>.md`), `registry.json`, `loader.py`
- `scripts/` — CLI utilities and demos (`ingest_cvs.py`, `index_cvs.py`, `check_gateway.py`, `demo_*.py`, etc.)
- `tests/` — `unittest` suites (`extraction/`, `gateway/`, `rag/`, `roles/`, `integration/`)
- `../docs/` — Integration & handoff docs (`agentic-integration-review.md`, `backend-agent-handoff.md`, `candidate-import/`)

---

## 5. Progress Tracker

### Fadoua and Ryad — current division of work

Ryad owns the generic pending-action chatbot and rescheduling, orchestration, candidate messaging, and SSE/frontend cards. Leave implementation on his branch until his changes are available. Fadoua owns the evidence API, its access checks, and the remaining security and evaluation work.

- [x] Phase C local guardrails for evidence reads, manager preview, model boundary and audit filtering. 128 unit tests, 5 manager integration tests and synthetic E5 permission checks passed.
- [ ] Verify the proposed backend access route, stage names and role scopes with the backend team. Validate write safety with Ryad's implementation once available.
- [ ] Complete grounded answer writing and evidence gap explanations, then run the broader red-team suite.

### Core Phases (F1–F9)
- [x] **F1:** CV extraction pipeline (PDF ingestion, cleaning, sectioning across 400 CVs)
- [x] **F2–F4:** Evidence extraction, candidate profiles, SHA-256 deduplication, and contract/review export
- [x] **F5:** Persistent embeddings & ChromaDB semantic search index (400 CVs)
- [x] **F6:** Hybrid CV search (keyword + vector)
- [x] **F7:** Recruiter query-to-criteria extraction (EN/FR)
- [x] **F8:** Authorized applications filtering & backend contract alignment (`backend` branch)
- [x] **F9:** Integration preview connecting Ryad's chatbot, role comparison engine, and backend request format

- [x] **Step 2 / Phase B** Local CV intake, OCR, upload, watch folder, document events and recruiter confirmation hooks. Backend import and gateway tested with doubles. Live integration pending.

### Add-on Phase: Versioning & Benchmark Logging
- [x] **SUB-PHASE V1: Prompt versioning**
  - [x] Create 15 prompt files (`*.v1.md`), `provider_check.v1.md`, inactive `evidence_extraction.v2.md`, `registry.json`, `.gitattributes`
  - [x] Create `app/prompts/loader.py`
  - [x] Initialize `app/prompts/hashes.json` and immutability check
  - [x] Implement `app/llm.py` (require `prompt_name` & `prompt_version`, cache key `(prompt_name, prompt_version, model, temperature, input_hash)`, SQLite `llm_call_log`, route existing model calls)
  - [x] Create `scripts/update_prompts_log.py` and generate `PROMPTS_LOG.md`
  - [x] Add & run V1 unit tests (loader version resolution, override, cache key change, immutability failure on edited used prompt)
  - [x] Fix root unittest discovery. Verified 99 tests including 8 prompt tests. Offline version demo passed.
- [x] **SUB-PHASE V2:** Pipeline & config versioning (`app/config/pipeline.yaml`, versioned Chroma collections, DB row versions, dataset & question-set manifests, `CONTRACTS.md`)
  - [x] 108 tests passed. Separate multipart smoke test verified offline E5 rebuild into chunk-v2 with chunk-v1 unchanged.
- [x] **SUB-PHASE V3:** Benchmark runner & recorded experiments (`eval/runner.py`, SQLite `experiments`, metrics, A/B `--compare`, `eval/results.md`, scheduling/write-safety/injection benchmarks)
  - [x] 109 tests passed. Synthetic E5 runs 23668419 and e08dbab4 differ by one prompt. Fixture q4 changed. Two strict citation checks failed on inline headings.
  - [ ] Live gateway evaluation requires LLM_API_KEY. Scheduling and orchestration use simulations. Full corpus labels and production evaluation remain pending.
- [x] **SUB-PHASE V4:** Platform-level versioning (mock backend & `CONTRACTS.md`, hiring request/posting/rubric/evaluation/decision/CV versioning, `check_consistency`, `get_version_history`)
  - [x] 115 tests passed. R1 flagged I1 for the v1/v2 rubric change. Local E5 demo verified CV history and active version replacement. Production backend integration remains separate.
- [x] **SUB-PHASE V5:** Agent audit trail (`agent_runs`, `ai_action_log`, `GET /agent/runs/{id}`, `"via ai"` backend audit logging)
  - [x] 120 unit tests and 5 cross-branch manager tests passed. Mock posting confirmation and intake HTTP checks passed. External backend audit integration and frontend rendering remain with the respective teams.
