# Functional fixes, UX and end-to-end integration — report

Branch `feature/nine-stage-workflow` (from `integration-live-frontend`, 5a3388e). Nothing pushed or merged.
All checks used local services, synthetic users (`@doxa.test`) and synthetic candidates (`@example.org`). Emails went to Mailpit only.

## 1. What was fixed

| Area | Problem | Fix |
|---|---|---|
| Live mode | Failed API calls were replaced by empty lists; some buttons showed success before the server answered | Errors are shown in French with **Réessayer**; success appears only after the write is confirmed and the data reloaded; buttons lock while a request runs |
| Network errors | English "Failed to fetch" | French messages; for writes: "L'action a peut-être été enregistrée : actualisez la page avant de réessayer" |
| Manager request | Saving a request with an existing skill name raised a database error | Skills are updated in place by normalized name |
| Notifications | Bell not refreshed, English titles, wrong links | Polling every 20 s and on focus, French titles per event, role-aware links, retry on error |
| CV evidence | Live CV search not wired; fixtures used as evidence | Live index of the backend's CVs, scoped by `agent-access` on every call |
| Assessor | **Live assessors saw no interviews** (list filtered on names the backend does not send) | Backend list used as is |
| Assessor | **Score form allowed 0–20 in half points; the backend accepts whole numbers 1–5** | Live form uses 1–5, clamps input, explains it; unsaved-changes marker and browser warning |
| Display | Raw ids (`req_…`, `int_…`), ISO dates, English interview types, greeting without first name | Titles instead of ids, French dates (Africa/Algiers), French type labels, first name in greetings |
| Lists | Search typed quickly lost characters | Search box keeps its own text and syncs to the URL |
| HR approval | **No screen created the recruiter assignment: an approved request never reached a recruiter** | HR picks the recruiter (required) and, if wanted, the internal evaluator when approving; the assignments are created right after the approval. An approved request with no recruiter shows a warning with an **Affecter** button |

## 2. What was implemented (by section of the specification)

- **§1 Live mode without simulation.** Mock mode kept separately (`VITE_DEMO`). Live actions that do not exist in the backend return an explicit message, never a fake success.
- **§2 Dashboards and lists (partial).** Dashboard figures are links to the list they count, already filtered (`/demandes?statut=a-traiter`, `/mes-demandes?statut=a-modifier`, …). The HR and manager request lists have search, filter chips, sorting and pagination stored in the URL. "Recent activity" stays removed from the manager and HR dashboards, as the product owner asked earlier.
- **§3 Manager assistant.** Batched questions, permanent action bar (review, keep talking, save draft), editable structured form, draft recovery, the same request id from the first save to the submission.
  « Confirmer et envoyer à la DRH » always sends. Each gap gets a provisional value: missions or place marked « À préciser avec la DRH », 1 position, a provisional start date, and the listed skills counted as indispensable. All of them are listed for HR under « Points à préciser avec la DRH » in the additional information, so HR can return the request for details. A second click does not send twice.
- **§4 Manager–HR thread** with submission versions and field-by-field differences.
- **§5 Recruitment detail page** (`/recrutements/:id`): nine-stage tracker and tabs per role (Vue générale, Demande, Offre, Stratégie, Candidatures, Entretiens, Évaluations, Synthèse, Décision finale, Discussion, Historique). Forbidden tabs fall back to the overview.
- **§6 « Recherche intelligente dans les CV »** in the recruiter's Candidatures page:
  - CV processing states and natural-language questions;
  - results with the quotation, the page and « Pourquoi ce résultat ? »;
  - evidence types told apart: professional, internship, academic, certification, training, mention;
  - "not documented in the CV" never reported as "absent";
  - comparison table;
  - actions: ask the manager's opinion, shortlist, reject with a coded reason.
- **§8 Internal evaluator calendar** (Planning page). One week, Sunday to Thursday, Algiers time. It shows the interviews, plus each assessor's declared availability and busy blocks (time only, no candidate details).
- **§9 Assessor interview page.** « Préparer l'entretien » shows:
  - the AI interview kit, limited to the assessor's own criteria;
  - the offer requirements;
  - the extracted CV profile.

  The evaluation sheet states that the AI never fills scores.
- **§10 HR final decision states.**
  - Covered: disagreement (refusal with a reason), complementary evaluation, several candidates, hire nobody with a justification.
  - Only HR closes, through `POST /requests/{id}/close`.
- **§11 Disagreement analysis.** Per-skill score gaps between assessors, plus the positions of HR and the manager with their sources. No vote, no recommendation.
- **§12 Notification centre** connected to the backend; works across separate sessions.
- **§14 Data-loss prevention (partial).**
  - Locking of in-flight actions and idempotency keys on agent actions.
  - Version conflicts surface the message: « Les données ont changé depuis la préparation de cette proposition… ».
  - Drafts are stored on the server and found again from a new session.

## 3. Workflows verified live

All scenarios ran against a disposable database with separate authenticated sessions per role.

| Scenario | How it was verified | Result |
|---|---|---|
| A — request through the AI → HR question → manager reply → HR approval → recruiter receives it | API and browser; the recruiter's open session got the assignment notification without reloading, then opened the recruitment and saw it in « Offres et stratégies » | Pass |
| A (UI) — HR approves in « Demandes » and picks the recruiter | Browser, disposable stack: approval refused until a recruiter is chosen; toast « approuvée et confiée à … »; the recruiter logs in, has 1 notification and sees the job in « Offres et stratégies » | Pass |
| B — intelligent CV screening | Browser, 24 checks: search, evidence types, quotations with page, comparison, opinion, shortlist, rejection with reason | Pass |
| C — AI orchestration of interviews | Agent proposal (qualified assessors, availability, slots) → human confirmation → 2 interviews in the backend → 2 AI kits | Pass |
| D — emergency withdrawal | Assessor withdraws → evaluator notified → agent proposes the qualified free replacement at the same time → confirmation → panel updated, one candidate email; confirming twice changes nothing | Pass |
| E — final decision with disagreement | Manager proposes → HR refuses → complementary evaluation → new interview and grid → updated synthesis (round 2) → manager proposes → HR validates → manager cannot close (403) → HR closes | Pass |
| No hire | HR proposes « nobody » with a justification → closing before the manager validates is refused (409) → manager validates → HR closes, all candidates rejected | Pass |

Additional browser checks:
- notifications in two sessions;
- the detail page tabs;
- the disagreement analysis;
- the assessor page (17 checks);
- the evaluator calendar (12 checks);
- the dashboards and lists (15 checks).

## 4. Automated tests

| Suite | Result |
|---|---|
| Backend (`pytest`, disposable database) | 377 passed |
| Agentic (`pytest tests`) | 335 passed, 1 skipped |
| Frontend (`npm test`) | 19 passed; `vite build` OK |
| ESLint | 1 error that predates this work (`src/layout/AiPanel.jsx`, `react-hooks/set-state-in-effect`) |

New tests:
- `agentic/tests/manager/test_review_form.py`
- `agentic/tests/rag/test_live_cv_search.py`
- `frontend/tests/{request_diff,notification_links,disagreement,week_dates}.test.mjs`
- the backend tests in `test_requests.py`, `test_decision.py` and `test_cahier.py`

Riadh owns the broader regression suite (`agentic/testriad.md`): please rerun it on this branch before merging.

## 5. Not done or limited

- **§13 page-aware assistant.** The floating assistant does not yet receive the current page or recruitment.
- **§14 email failure.** The interface does not yet tell "saved, but the email failed" apart from a full success.
- **Page refresh.** It signs the user out, because the session token is kept in memory by design. All data is on the server and reappears after signing in again.
- **Search, filters, sorting and pagination** exist only on the two request lists; loading placeholders are not added everywhere.
- **Assessors and the CV:** they see the extracted CV profile, not the PDF (backend rule).
- **Calendar:** declared availability covers the backend's 14-day window.

## 6. How to launch

1. `docker compose up -d --build` in `Doax-team1`. It starts Postgres, Mailpit (`:8025`) and the API (`:8000`), and the container applies migrations 0014 and 0015 at startup.
2. Start the agent from `Doax-team1/agentic`:
   ```
   BACKEND_MODE=http RAG_MODE=mock CV_SEARCH_ROOT=<absolute path>/agentic/data/live-cv \
     .venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
   ```
   `CV_SEARCH_ROOT` turns on the CV search (`/cv-search`, `/evidence`). It needs the local E5 embedding model already used by the agent. `agentic/data/` is gitignored.
3. Start the frontend from `Doax-team1/frontend` with `VITE_DEMO=false npx vite --port 5173`. Optional: `DOXA_BACKEND_TARGET` and `DOXA_AGENT_TARGET` point the proxy at other ports.

Data the scenarios rely on:
- **Scenario C:** the assessor skill catalogue must contain skills named like the grid criteria (the criterion's skill, or else its label), held by assessors who declared availability.
- **Planning week:** by default the agent plans the coming week, Sunday to Thursday, 08:30–16:30.
- **CV search:** it recognises the technologies known to the extractor (SQL, Python, Power BI, …). Other skills are flagged as not verifiable instead of being guessed.

## 7. Changes by component

- **Backend:**
  - migrations `0014_comment_submission` and `0015_request_profile_fields`;
  - decision close and refusal (`gestion_decision`);
  - request fields and versions (`gestion_manager`, `gestion_rh/review.py`, `services/workflow/requests.py`);
  - tests.
- **Agentic:**
  - manager review form and drafts (`api/manager.py`, `manager/interview.py`, schemas, `tools/backend_http.py`);
  - live CV index and API (`rag/live_index.py`, `api/cv_search.py`);
  - evidence kinds (`rag/guarded.py`);
  - shared vector store (`ingestion/service.py`);
  - configuration (`core/config.py`, `main.py`).
- **Frontend:**
  - live service layer (`services/agentApi.js`, `services/live/*`, `services/api.js`, `services/notificationLinks.js`);
  - new components (`components/agent/ManagerRequestForm.jsx`, `request/`, `recruiter/`, `decision/`, `assessor/`, `evaluator/`, `list/`, `guardSubmit.js`);
  - pages for every role;
  - utilities (`utils/requestDiff.js`, `disagreement.js`, `frDate.js`, `week.js`);
  - styles (`styles/workspace.css`).

No new dependency was added.
