# Doxa evidence assistant — jury guide

**Demo opening.** A recruiter asks who used SQL. The service checks the recruitment assignment, retrieves evidence from permitted CVs and returns a quotation with its page. A second applicant took a Power BI course. The assistant explains why that evidence is insufficient to verify professional use. The recruiter makes the judgement.

## 1. Who can use which tools?

| Identity | Visible capability in this branch | Permission boundary |
|---|---|---|
| Recruiter | search_cvs and why_not | Screening or shortlist, assigned applications |
| Internal evaluator | why_not | One assigned application at evaluation |
| Assessor | why_not | One assigned application at interview |
| Manager | Review and compare own drafts | Separate authenticated manager API |

See app/roles/access.py, AccessControl.authorize and app/roles/manager_review.py, create_review_app. These stage names and GET /requests/{id}/agent-access are proposed. The demo uses a simulated backend. The generic action assistant, orchestration, candidate messaging and streaming belong to Ryad. The diagrams for those workflows describe planned behavior.

## 2. Which models and what data leave the machine?

app/rag/embeddings.py runs intfloat/multilingual-e5-small locally through ONNX with 384 dimensions. app/rag/hybrid.py combines Chroma cosine retrieval and SQLite FTS5 using reciprocal rank fusion. Only job-related rubric skills affect ranking through the guarded API.

app/rag/answers.py renders source-checked sentences in English or French. Optional answer_writer and why_not calls can reorder anonymous claims or gaps. The code validates the returned references and uses local text for display. It keeps the user question, candidate IDs and quotations out of those calls. Optional ingestion uses technology terms and section metadata. Backend import is a separate transfer.

The configured gateway model is ai-grid/Qwen/Qwen4-35B-A3B. Its key was unavailable during this evaluation. No measured claim about gateway quality, gateway cost or superiority over BGE-M3 is supported. The synthetic prompt A/B test exercises comparison logic with a simulation.

## 3. Where does context live?

Conversation state belongs to the manager conversation store. The private run history in app/audit.py records turns and tool summaries separately. CV evidence and embeddings persist locally in SQLite and Chroma. Pending confirmations have a five-minute lifetime. This is not a deletion deadline for records. Configure retention, encryption and restricted access before deployment. There is no automatic purge of all private artifacts.

## 4. Which limits are enforced?

app/config/limits.yaml sets the defaults. Search input is limited to 500 characters and manager messages to 2,000. The evidence service permits 30 authenticated requests per user per minute in a process. It allows four concurrent evidence runs and one per recruitment. It has a budget of eight steps and three tool calls. Model messages above 48,000 bytes are rejected. Keep verified facts and ask for a narrower query instead of silently truncating evidence. There is no automatic conversation summarizer. The two-replan setting is reserved for the teammate's scheduler.

## 5. What is cached?

| Cache | Use and invalidation |
|---|---|
| SQLite model replies | Prompt hash and version, policy and input, model, provider and temperature. A validated hit adds zero provider tokens. |
| Parsed profiles | Source digest, extraction rules and schema. Re-extract after rule changes. |
| Chroma | Model revision and chunk configuration select the collection. Changed document versions replace the active reference. |
| Identity | Ten seconds by token digest. The backend must still authorize every scope read. |
| Permissions and availability | No local permission cache. The scheduler must request current availability before execution. |

## 6. How is the assistant guarded?

See agentic/GUARDRAILS.md and eval/redteam/__main__.py. The offline suite passed **61/61** scripted cases in ten categories, including 6/6 restricted-application attempts and 6/6 forbidden tool names. Seven document tests used synthetic PDFs. The suite uses synthetic identity, an encoder test double and a read-only API. Its multi-turn cases issue successive requests. It does not establish safety for a live conversational model or unimplemented writes. The separate tests.guarded_api smoke test uses real E5. The first run caught a French instruction after a literal escaped newline. Both escaped and normal lines are now tested.

## 7. What was measured?

| Measurement | Observed | Interpretation |
|---|---:|---|
| Local corpus | 400 PDFs, 3,221 passages | All 400 indexed in a separate private evaluation directory |
| Macro precision@5 | 98.0% | 49 of 50 top-five results contained the searched term in the PDF |
| Macro recall@10 | 22.59% | Mean coverage across ten positive terms with 12 to 234 matching PDFs each |
| Verified returned passages | 120/120 | Exact application, document, page, lines and excerpt in the source index |
| Returned restricted IDs | 0 | A second query excluded the first ten results for each of twelve queries |
| Absent terms | 2/2 had no literal support | Raw retrieval can still return nearest neighbors. This checks literal absence only. |
| Search latency | p50 56.53 ms, p95 79.63 ms | Twelve local first-pass queries, excluding setup and generation |
| Masked evidence agreement | 46/50 | Assistant labels using masked cues before viewing predictions. Independent human accuracy remains unmeasured. |
| Synthetic verified citations | 21/21 | Five fictional applications including a restricted one, run f6eb256d |
| Offline demo model tokens | 0 | Two searches and one evidence-gap explanation used local rendering |
| Automated checks | 133 unit, 5 manager integration | Separate commands in the runbook |

The positive queries were Kubernetes, Docker, Power BI, SQL, Python, Java, Excel, Tableau, React and Angular. eval/corpus.py matches case-insensitive whole terms in raw PDF text independently of ranking. A skill mention is not proof of professional use. Ten returned results can cover at most 10 of 234 Python mentions. Report both precision and recall. Never use these numbers as hiring accuracy. The cue review samples one item per source with ten skills, fifteen experience, fifteen project and ten education sections. It shares extraction cues with the system and needs independent review.

GET /agent/usage groups the signed-in user's completed and failed runs by role and operation. It reports average, worst, total and unknown token counts. The local 25M token ceiling is a configured assumption. No remote balance was retrieved. Scheduling, moved interviews, orchestration success and messages per candidate have no live measurements on this branch.

## 8. What if the gateway slows down or fails?

app/core/gateway.py uses a 30-second HTTP timeout with a ten-second connection timeout and no automatic retries. app/llm.py reserves a conservative input and output allowance before provider calls. It blocks new calls above 90% of the configured quota. Calls with unknown usage retain a reservation. Only calls sharing that local database are counted. The local answer renderer remains available on a timeout, invalid response, budget refusal or cache miss in demo mode. app/ingestion/service.py retries temporary import failures up to three attempts with the same idempotency key. Never retry a confirmed write blindly.

## Diagram gallery

[Architecture](diagrams/architecture.svg) · [Request lifecycle](diagrams/request.svg) · [Confirmation](diagrams/confirmation.svg) · [Orchestration plan](diagrams/orchestration.svg) · [Run A](diagrams/schedule-a.svg) · [Run B](diagrams/withdrawal-b.svg) · [CV ingestion](diagrams/intake.svg) · [Guardrails](diagrams/guardrails.svg) · [Jury demo](diagrams/demo.svg)

Matching Mermaid sources use the same names with .mmd extensions. Run scripts.presentation_diagrams to regenerate both formats. [Open the PowerShell runbook](../agentic/DEMO.md).
