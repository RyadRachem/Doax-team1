# Doxa: demo scenarios (local data)

All data is fictional: `@demo.doxa.test` / `@example.com` addresses, made-up companies. The local backend sends mail to Mailpit only (http://localhost:8025).

- **Passwords:** the HR account uses `FIRST_HR_PASSWORD` from `backend/.env`. Every other account uses `SEED_DEMO_PASSWORD` from the same file.
- **Seeding:** `docker exec -e EMAIL_BACKEND=memory doxa-api-1 python scripts/seed_demo.py`.
  - The first run creates the data. Later runs change nothing, except that they recreate CV files that are missing (for example after the API container is rebuilt).
- **Dates:** "W0–W4" means the working week of 27–31 Dec 2026 (Sunday to Thursday, Africa/Algiers).

## Accounts

| Role | Accounts |
|---|---|
| HR | hr@doxa.local, nadia.kaci@demo.doxa.test |
| Manager | manager@doxa.local (Data), samir.boudiaf@demo.doxa.test (DSI), leila.hamidi@demo.doxa.test (Commercial) |
| Recruiter | recruiter@doxa.local, amina.belaid@demo.doxa.test, yacine.mebarki@demo.doxa.test |
| Internal evaluator | evaluator@doxa.local, fatimazohra.bensalem@demo.doxa.test |
| Assessor | assessor@doxa.local, assessor2/3/4@doxa.local, mehdi.zerrouki@, hichem.bouzid@, souad.laribi@, walid.cherfaoui@ (all @demo.doxa.test) |

Who works on which job:

| Account | Jobs |
|---|---|
| recruiter@doxa.local | HR Assistant, Data Scientist, Data Analyst (Alger), Machine Learning Engineer, Analyste BI, Juriste d'affaires |
| amina.belaid | DevOps Engineer, Développeur mobile Flutter, Backend Developer, Ingénieur Backend Python, Ingénieur réseaux, Analyste SOC, Administrateur systèmes Linux, Développeur Java Spring Boot |
| yacine.mebarki | Comptable principal, Chargé(e) de clientèle, Chef de produit digital, Commercial grands comptes, Contrôleur de gestion |
| evaluator@doxa.local | Analyste BI, Data Analyst, Machine Learning Engineer, Chef de produit digital, and others |
| fatimazohra.bensalem | Ingénieur Backend Python, Backend Developer, Administrateur systèmes Linux, Analyste SOC, and others |

## Recruitment flow

1. The manager writes the requirements: indispensables, apprenables, souhaitables.
2. HR approves the request and assigns a recruiter.
3. The recruiter builds the grid (**Grilles d'évaluation**).
4. The recruiter writes the offer from the grid.
5. HR approves the offer, then the strategy.
6. In **Candidatures**, the recruiter reviews the CVs, filtered automatically by the manager's requirements.

## HR (hr@doxa.local or nadia.kaci)

1. **Demandes, review requests:**
   - "Data Analyst" and "Analyste de données (Data Analyst)" are near-duplicates (open duplicate detection).
   - "Cybersecurity Engineer" is waiting for review: approve it, return it with a comment, or reject it with a reason.
2. **Returned and resubmitted:**
   - "Account Manager" and "Technicien support informatique" are returned to their managers.
   - "Frontend Developer" was resubmitted as v2 after a return (see the versions and the comment thread).
3. **Rejected:** "Responsable événementiel" (budget) and "Assistant(e) administratif(ve)" (duplicate).
4. **Approve and assign:** "Ingénieur QA / Test" is approved but has no recruiter yet. Use « Affecter » to choose one.
5. **Offres et stratégies:**
   - The offer "HR Assistant" is waiting: approve it or return it.
   - The strategy "Développeur mobile Flutter" is waiting.
6. **Décisions finales:**
   - "Ingénieur réseaux" waits for HR.
   - "Analyste SOC" was refused (HR and the manager disagree).
   - "Contrôleur de gestion" was validated (hire).
   - "Juriste d'affaires" was validated with nobody hired.
   - "Développeur Java Spring Boot" is closed.
   - "Administrateur systèmes Linux" was sent back for a complementary evaluation.

## Manager (manager@doxa.local, samir.boudiaf, leila.hamidi)

- Drafts: "Data Engineer" (complete) and "Chef de projet digital" (minimal). Send one to HR through the assistant.
- Reply to HR on a returned request ("Account Manager", Leila).
- "Commercial grands comptes" waits for the manager's validation. Validate it or refuse it.
- **Présélections:** an opinion is requested on "Machine Learning Engineer".

## Recruiter

- **Grilles d'évaluation** (moved here from the manager's menu):
  - "DevOps Engineer" (amina): adjust the weights (total 100 %), save, then « Rédiger l'offre à partir de la grille ».
  - The grid locks automatically at the first interview. After that, a change creates a new version and needs a reason; "Chef de produit digital" already has v1 and v2.
- **Offres et stratégies:**
  - Offers: "DevOps Engineer" is a draft; "Comptable principal" was returned (yacine).
  - Strategies: "Chargé(e) de clientèle" is a draft (yacine); "Data Scientist" was returned (recruiter@).
- **Candidatures:**
  - "Backend Developer" (amina), "Data Analyst" and "Machine Learning Engineer" (recruiter@).
  - The CV search opens on the job, applies the manager's requirements (indispensables required, the others ranked as a plus) and runs on its own.
  - From there you can shortlist or reject with a reason, ask "why not", or compare candidates.
- **Synthèses:** "Chef de produit digital" has a draft synthesis (yacine).

## Internal evaluator

On "Ingénieur Backend Python" (fatimazohra):
- **Mehdi's five afternoon interviews,** W0–W4 at 14:30. Log in as Mehdi, withdraw, then replace him or reschedule. The reminders on these interviews are cancelled when they change.
- **Sarah Benyahia,** W2 at 10:00, has asked for Thursday (W4) at 10:00. Resolve the request.
- One interview is held but has no evaluation (reminder to send).

On "Analyste BI (Power BI)" (evaluator@):
- Candidate A: two assessors disagree.
- Candidate D: an evaluation is incomplete (draft).
- Candidate E: the interview was cancelled.
- Candidate F: a proposal is waiting for an assessor's answer.
- Candidate G: the interview must be rescheduled after an assessor withdrew; chafia and hichem are backups.

## Assessor

- **mehdi.zerrouki:** five upcoming interviews, which you can withdraw from.
- **hichem, walid:** Sarah's interview.
- **assessor4 (Djamel):** finish the draft evaluation on "Analyste BI".
- **Availability:** souad is unavailable on the afternoon of W2; walid on the morning of W0.

## Not supported, so not seeded

- There is no "published" status for an offer: an approved offer at stage 5 is the published offer.
- Evaluations do not record which grid version they used (grid versions themselves are recorded).
- Reminders are sent only by `scripts/send_due_reminders.py`, which is not running. No reminder is marked as sent.
- Uploaded files are not kept when the API container is rebuilt. Rerun the seed to put the CVs back.
- CVs are analysed (RAG) for the jobs at the screening stage (45 CVs). Other jobs' CVs are analysed when the recruiter opens them at that stage.
