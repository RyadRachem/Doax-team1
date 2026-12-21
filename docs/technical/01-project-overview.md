# Document 1 — Project overview and functional specification

## 1. Purpose

Doxa supports an organisation's internal recruitment process, from a manager's first hiring need to the
evaluated shortlist. It has two parts:

- **The core backend** (`backend/`) is the system of record. It stores users, requests, job postings,
  applications, CVs, interviews and evaluations. It enforces the nine-stage workflow and the permissions of
  five staff roles.
- **The agentic service** (`agentic/`) is an AI layer on top of the backend. Staff describe what they want in
  natural language. The service gathers the facts, plans multi-step work, and prepares the exact change. A
  human then confirms the change before anything is written.

## 2. The problem

Recruitment in the target organisation involves many people and many hand-offs:

| Pain point | Effect |
|---|---|
| Managers write incomplete hiring requests | HR returns them, and each round trip costs days |
| Screening hundreds of CVs by keyword | Recruiters miss candidates who describe a skill differently, or trust a skill that is only mentioned |
| Scheduling interviews with several assessors | Every candidate needs a free, qualified assessor for every criterion. One withdrawal breaks the plan |
| Rescheduling after an assessor withdraws | The evaluator must find a substitute or a new slot and email the candidate. Done by hand, this causes errors and duplicate emails |
| Chasing missing evaluations | Reminders are manual and easy to forget |
| Auditability | Decisions must be explainable, and AI must never decide on its own |

A plain chatbot does not solve these problems. It can describe a schedule, but it cannot check real
availability, apply the change, or guarantee that nothing happens without approval.

## 3. The proposed solution

Doxa combines a rules-enforcing backend with an agentic layer. The agentic layer follows one principle
throughout: **the model proposes, code verifies, a human confirms, the backend executes.**

```mermaid
flowchart LR
    U["Staff user<br/>(natural language)"] --> A["Agentic service<br/>understands, plans, prepares"]
    A -->|"reads with the user's token"| B["Core backend<br/>rules, permissions, data"]
    A --> C["Confirmation card<br/>exact change, nothing written yet"]
    C -->|"user clicks Confirm"| A
    A -->|"writes with idempotency key"| B
    B --> E["Emails to candidates<br/>and assessors"]
```

## 4. Functional scope

### 4.1 Core backend (Implemented)

89 HTTP operations in six role modules ([backend/app/modules](../../backend/app/modules)):

| Role | Main capabilities |
|---|---|
| Manager | Create, edit and submit hiring requests. Define the evaluation grid |
| HR | Manage users. Review requests (approve, return, reject). Assign staff to recruitments. Review postings and strategies |
| Recruiter | Write the job posting and the search strategy. Work on applications |
| Internal evaluator | Plan interviews. Staff assessors. Replan after withdrawals. Remind assessors. Send approved candidate messages |
| Assessor | See own interviews and the candidate's CV. Submit evaluations. Manage availability. Withdraw |
| Candidate (public signed link) | Confirm an interview, or ask for another time |

### 4.2 Agentic service

| Capability | Who | Status | Where |
|---|---|---|---|
| Hiring-request assistant: conversation to complete draft, with an HR briefing | Manager | Implemented | [manager/interview.py](../../agentic/app/manager/interview.py) |
| Action chat assistant with role-filtered tools | Recruiter, internal evaluator, assessor | Implemented | [runtime/agent.py](../../agentic/app/runtime/agent.py) |
| Pending actions: prepare, then confirm or cancel, with a time limit and single execution | All chat roles | Implemented | [runtime/action_service.py](../../agentic/app/runtime/action_service.py) |
| Reschedule after an assessor withdraws | Internal evaluator | Implemented (mock and real backend) | [actions/reschedule.py](../../agentic/app/actions/reschedule.py), [actions/stage7.py](../../agentic/app/actions/stage7.py) |
| Replace an assessor | Internal evaluator | Implemented. The real backend requires a prior withdrawal | [actions/replace_assessor.py](../../agentic/app/actions/replace_assessor.py) |
| Declare unavailability | Assessor | Implemented | [actions/declare_unavailability.py](../../agentic/app/actions/declare_unavailability.py) |
| Remind missing evaluations | Internal evaluator | Implemented | [actions/evaluation_reminders.py](../../agentic/app/actions/evaluation_reminders.py) |
| Schedule a shortlist: multi-agent orchestration with a code fallback and interview kits | Internal evaluator | Implemented. Real backend: kits are stored locally | [orchestration/](../../agentic/app/orchestration), [agents/](../../agentic/app/agents) |
| Candidate messages (invitation, rejection…) in the CV's language | Recruiter, internal evaluator | Partial: mock backend only | [actions/candidate_message.py](../../agentic/app/actions/candidate_message.py) |
| Shortlist or reject an application | Recruiter | Working with the real backend (`POST /applications/{id}/shortlist` or `/reject`, stage 6 only). Covered by contract tests; not demoed live because the seed has no stage-6 request | [actions/application_decision.py](../../agentic/app/actions/application_decision.py) |
| CV ingestion: PDF parsing, OCR, evidence extraction, indexing | Service or CLI | Implemented as a separate service | [ingestion/](../../agentic/app/ingestion), [extraction/](../../agentic/app/extraction) |
| Evidence search: hybrid retrieval with verified citations | Recruiter, evaluator, assessor | Implemented as a separate API. Its backend scope route is proposed | [rag/guarded.py](../../agentic/app/rag/guarded.py) |
| Run trace ("what I did") and token usage | All | Implemented | [audit.py](../../agentic/app/audit.py) |

## 5. Traditional chatbot vs. the Doxa agentic approach

| Aspect | Traditional chatbot | Doxa agentic service |
|---|---|---|
| Knowledge | Training data and the prompt | Live backend data, read with the user's own token at every step |
| Output | Text | Text **plus** a structured, executable proposal (a card) |
| Actions | None, or direct calls triggered by the model | The model can only *prepare*. Execution needs a human click on a separate HTTP route |
| Multi-step work | One answer | A planner, an executor and a replanner with a pause for approval. A supervisor agent delegates to specialist agents |
| Correctness | Trusts the model | Code validates every agent output: criteria come from the grid, slots come from a solver, the schedule passes a validator |
| Permissions | Usually none | The model only sees tools allowed for the role. Code re-checks at prepare and at confirm. The backend checks again |
| Failures | Hallucinated success | Typed errors, stale-data detection, fallback planner, template kits |
| Audit | Chat log | Run trace with tools, prompts, versions, tokens and confirmation status |

## 6. Value

- **Managers** get a complete request on the first submission. The assistant asks only about missing
  details, and the backend checks completeness on submit.
- **Evaluators** turn "Mehdi can't come on Tuesday" into a validated replanning proposal, with one email per
  candidate, in one confirmation.
- **Organisers** get a full interview schedule for a shortlist with qualified assessors, without conflicts, and
  with question kits per criterion.
- **Everyone** keeps control. No AI-generated change reaches the database or a candidate's inbox without an
  explicit human approval. The approval itself is checked by the backend (a content hash and the approver's
  identity).

## 7. Innovations in brief

Document 5 covers these in detail.

1. **Prepare/confirm separation enforced by architecture, not by prompt.** The model has no tool that
   writes ([runtime/action_service.py](../../agentic/app/runtime/action_service.py)).
2. **Approval bound to content.** The backend accepts candidate emails only with a SHA-256 of the exact
   approved text and the approver's identity ([backend/app/services/messages.py](../../backend/app/services/messages.py)).
3. **Agents constrained by deterministic tools.** The scheduling agent cannot invent a time slot. Only the
   solver produces slots, and only a validator can approve the plan.
4. **Graceful degradation everywhere.** The agent team falls back to the code planner, and kit writing falls
   back to templates. If an approval check fails, the system stops and asks; it does not proceed.
5. **Evidence-grounded CV search.** Every cited line is verified against the indexed source before it is
   returned.
