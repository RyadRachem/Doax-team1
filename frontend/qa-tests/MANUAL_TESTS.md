# Recrulia Frontend — Manual QA Test Plan & Checklist

## 1. Login & Authentication (`/login`)
- **Intro screen**: Dark-navy (`#090623`) background with drifting particles, centered Recrulia logo with halo/orbit animation, slogan `"Le recrutement, du besoin à la décision."`, and `"CONTINUER"` CTA.
- **`CONTINUER` transition**: Clicking `"CONTINUER"` glides the logo to the left branding panel and reveals the centered white login card on the right half (50/50 split-screen on desktop, stacked vertically on mobile `<= 900px`).
- **Validation**:
  - Submitting empty fields shows inline errors for Email and Password.
  - Invalid email format triggers email validation message.
- **Password visibility**: Clicking the eye icon toggles input `type` between `password` and `text`.
- **Forgot password**: Clicking `"Mot de passe oublié ?"` shows the info toast.
- **Demo access**: Expanding `"Accès démonstration (5 espaces internes)"` lists all 5 roles (`Responsable`, `DRH`, `Recruteur`, `Évaluateur interne`, `Évaluateur opérationnel`). Clicking any role transitions smoothly to its `landingPath`.

## 2. Responsable (Manager) Workspace
- **Dashboard (`/tableau-de-bord`)**: Displays KPI cards, recruitment progress table, and navigation sidebar with `#F8DCC4` `Recrulia` wordmark and `#FF8A00` active pill.
- **Mes demandes (`/mes-demandes`)**: Displays 9-step progress bar, requests table, and `"Nouvelle demande"` flow.
- **Assistant IA (`/assistant`)**:
  - Accessible from sidebar without 404.
  - Shows empty state with 3 starter chips.
  - Clicking `"Aide-moi à rédiger ma demande de recrutement"` renders the draft message and the `"Créer et soumettre la demande de recrutement"` confirmation card (`Confirmer` / `Annuler`).
- **Grilles d'évaluation (`/grilles-evaluation`)**, **Présélections (`/preselections`)**, **Décisions finales (`/decisions-finales`)**: Load without console or boundary errors.

## 3. Other Roles & Shared Routes
- **DRH**: `/tableau-de-bord`, `/demandes`, `/offres-et-strategies`, `/decisions-finales`, `/historique`, `/utilisateurs-et-acces` + floating AI popup (`hasAiPanel: true`).
- **Recruteur**: `/tableau-de-bord`, `/offres-et-strategies`, `/candidatures`, `/syntheses`, `/suivi-candidats` + floating AI popup.
- **Évaluateur interne**: `/tableau-d-evaluation`, `/plans-d-evaluation`, `/planning`, `/suivi-evaluations` + floating AI popup.
- **Évaluateur opérationnel**: `/mes-entretiens`, `/evaluations`, `/mes-disponibilites` + floating AI popup.
- **404 fallback**: Navigating to `/route-inexistante` renders `NotFoundPage` with recovery link.
