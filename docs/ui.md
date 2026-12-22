# Recrulia — Spécification UI & Architecture Frontend

> Document de référence généré à partir des maquettes Figma dans `TC/` (`Recrulia-interface-chatbot-ouvert 1.pdf`, `Recrulia-interfaces-chatbot 1.pdf`) et de l'état actuel de `frontend/src/`.

---

## 1. Identité visuelle (alignée sur les maquettes `TC/`)

| Élément | Valeur cible (`TC/`) | État actuel (`frontend/src/styles/tokens.css`) |
|---|---|---|
| **Marque & logo** | **Recrulia** (`RecruliaMark` SVG : `R` bleu lavande + silhouette + arc orange) | `CirclesMark` dans la sidebar ; `RecruliaMark` uniquement sur `LoginPage` |
| **Fond sidebar** | Marine profond uni `#090623` / `#0F0B3A` (pleine hauteur, bord gauche) | Dégradé violet/marine `#1E0F5C → #0F0B3A` avec ombre |
| **Élément actif sidebar** | Orange vif `#FF8A00` / `#FD861B`, texte **marine foncé** gras `#0F0B3A` | Violet translucide `rgba(124, 58, 237, 0.42)` |
| **Action principale (CTA)** | Bouton orange `#FF8A00`, texte marine `#0F0B3A` (ou blanc selon confirmation) | Bouton orange `#FF8A00`, texte blanc `#FFFFFF` |
| **Actions secondaires** | Pêche / crème doux `#FDE6CE` / `#F8DCC4`, texte marine `#0F0B3A` | Blanc `#FFFFFF` avec bordure `#E2E8F0` |
| **Canvas principal** | Blanc pur `#FFFFFF` + filigrane décoratif bas-droite (courbes pêche/orange + mallette) | `#F8FAFC` + mode sombre `[data-theme="dark"]` |
| **Barre de progression** | 9 segments horizontaux : terminés `#96A6DA`, courant `#FF8A00`, restants `#FBE5CE` | Grille 9 cartes (`ProgressTracker.jsx`) |
| **Rayon de bordure** | `12px` sur cartes, boutons, inputs, modales ; `9999px` pour le lanceur chatbot et le bouton d'envoi | Mixte `8px` / `12px` / `16px` / `999px` |
| **Mode d'affichage** | Thème clair unique | Thème clair + bascule sombre |

---

## 2. Architecture du shell (`AppShell`)

### 2.1 Sidebar gauche (`Sidebar`)
- Largeur fixe desktop : `248px`, pleine hauteur `100dvh`, fond uni `#090623`.
- En-tête : `RecruliaMark` + titre `Recrulia` + sous-titre de rôle en lavande (`#96A6DA`).
- Navigation par rôle pilotée par `src/config/navConfig.js` (aucun rôle codé en dur dans les composants).
- Pied de barre : bloc compte utilisateur (initiales, nom, rôle, menu `Profil`, `Changer de rôle (démo)`, `Déconnexion`).
- Responsive : rail icônes `72px` sur tablette (`768px–1023px`), tiroir off-canvas sur mobile (`< 768px`).

### 2.2 Zone de travail principale (`Workspace`)
- Fond blanc `#FFFFFF` avec filigrane vectoriel non-interactif (`pointer-events: none`) en bas à droite (`WorkspaceWatermark`).
- En-tête de page : titre `H1`, sous-titre d'étape (`Étape X sur 9 : ...`), puis barre segmentée `StepProgressBar` (9 segments).
- Modales de confirmation : fond assombri, carte blanche centrée (`ActionConfirmModal`) avec titre question (`Autoriser le recrutement ?`), phrase de conséquence, champ motif optionnel ou obligatoire, boutons `Annuler` (pêche) + action orange.

### 2.3 Distinction Chatbot par rôle
- **DRH, Recruteur, Évaluateur interne, Évaluateur opérationnel** :
  - Petit bouton circulaire flottant en bas à droite (icône bulle + étoile 4 branches sur fond marine).
  - Au clic, ouverture d'une fenêtre de discussion flottante (`ChatbotWidget`) ancrée au-dessus du bouton : en-tête marine (`Assistant Recrutia` + `×`), bulles de messages, champ arrondi `Écrivez votre question…`, bouton d'envoi circulaire orange (`→`).
- **Manager (`Responsable`)** :
  - Pas de bouton flottant.
  - Un **écran dédié** dans sa navigation latérale pour échanger avec l'assistant IA et préparer/préciser ses demandes de recrutement.

---

## 3. Écrans couverts par rôle

1. **Authentification (`LoginPage` & récupération mot de passe)** :
   - Écran scindé (`42% / 58%`) : panneau gauche marine (`RecruliaMark`, `Recrulia`, `Le recrutement, du besoin à la décision.`), panneau droit blanc avec filigrane et carte centrée `Connexion`.
   - Parcours « Mot de passe oublié ? » (saisie e-mail, validation, confirmation d'envoi avec compte à rebours 60 s, nouveau mot de passe, lien expiré, succès).
2. **Responsable (Manager)** :
   - `Tableau de bord`, `Mes demandes` (création + retour pour précisions + compétences qualifiées), `Grilles d'évaluation` (pondération, verrouillage), `Présélections`, `Décisions finales`, et **écran dédié Chatbot IA**.
3. **DRH** :
   - `Tableau de bord`, `Demandes` (`Autoriser` / `Demander des précisions` / `Refuser`), `Offres et stratégies`, `Décisions finales` (accord conjoint), `Historique`, `Utilisateurs et accès` + bouton chatbot flottant.
4. **Recruteur** :
   - `Tableau de bord`, `Offres et stratégies`, `Candidatures` (300+ dossiers, visionneuse CV, rejet motivé), `Synthèses`, `Suivi candidats` + bouton chatbot flottant.
5. **Évaluateur interne** :
   - `Tableau d'évaluation`, `Plans d'évaluation`, `Planning` (conflits & reprogrammation avant/après), `Suivi des évaluations` + bouton chatbot flottant.
6. **Évaluateur opérationnel** :
   - `Mes entretiens`, `Évaluations` (grille verrouillée, soumission), `Mes disponibilités` (désistement motivé) + bouton chatbot flottant.
7. **Vue partagée** :
   - `RecruitmentDetailPage` (`/recrutements/:id`) : suivi complet des 9 étapes, chronologie, documents, actions selon le rôle.

---

## 4. Composants réutilisables cibles (`src/components/`)

| Composant | Rôle UI | Fichiers |
|---|---|---|
| `RecruliaMark` | Logo officiel Recrulia SVG réutilisable (remplace/complète `CirclesMark`) | `src/components/RecruliaMark.jsx` |
| `WorkspaceWatermark` | Décoration SVG bas-droite (courbes pêche/orange + mallette) | `src/components/WorkspaceWatermark.jsx` |
| `StepProgressBar` | Barre horizontale 9 segments (`Étape X sur 9`) fidèle aux maquettes | `src/components/StepProgressBar.jsx` |
| `Button` | Variantes `primary` (orange), `secondary` (pêche/crème), `outline`, `ghost`, `danger` | `src/components/Button.jsx` |
| `StatusBadge` | Badge icône + texte (en cours, en attente, retournée, refusée, validée, clôturée) | `src/components/StatusBadge.jsx` |
| `Modal` / `ActionConfirmModal` | Fenêtre de confirmation centrée avec motif optionnel/obligatoire | `src/components/Modal.jsx` |
| `FormField` | Champ 48 px, label 13 px, erreur inline | `src/components/FormField.jsx` |
| `Card`, `Avatar`, `EmptyState`, `Skeleton`, `Pagination`, `ToastProvider` | Primitives transverses sans styles inline statiques | `src/components/` |
| `ChatbotWidget` | Bouton flottant bas-droite + fenêtre popup de discussion (4 rôles non-managers) | `src/layout/ChatbotWidget.jsx` |
| `ManagerAssistantPage` | Écran dédié complet du chatbot pour le Manager | `src/pages/responsable/ManagerAssistantPage.jsx` |
