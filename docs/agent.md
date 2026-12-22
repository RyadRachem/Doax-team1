# Recrulia — Architecture de l'Assistant IA & Intégration Agentique

> Document de référence décrivant l'interface conversationnelle, le contrat de service (`frontend/src/services/assistant*.js`), les garde-fous métier et le raccordement futur avec `agentic/`.

---

## 1. Principes de conception & ergonomie par rôle

L'assistant IA accompagne les 5 acteurs internes tout en respectant strictement la séparation des responsabilités :

| Rôle | Mode d'affichage UI | Périmètre fonctionnel |
|---|---|---|
| **Responsable (Manager)** | **Écran dédié** dans la navigation (sans bouton flottant) | Rédaction et clarification du besoin (« Préciser le besoin »), qualification des compétences (`Indispensable à l'arrivée`, `Peut s'acquérir`, `Souhaitable`), suivi de ses demandes, règles de grille. |
| **DRH** | **Bouton flottant bas-droite** → popup `Assistant Recrutia` | Briefing décisionnel (étape 9), comparaison des avis et écarts ≥ 4 pts, détection des dossiers en attente / vieillissement. |
| **Recruteur** | **Bouton flottant bas-droite** → popup `Assistant Recrutia` | Recherche intelligente de CV par preuves, explication d'exclusion (« Pourquoi pas X ? »), rédaction de motifs de rejet et rejet groupé sur confirmation, suivi des pièces manquantes. |
| **Évaluateur interne** | **Bouton flottant bas-droite** → popup `Assistant Recrutia` | Suggestion de planning sans conflit, reprogrammation après désistement/indisponibilité, relance des fiches manquantes. |
| **Évaluateur opérationnel** | **Bouton flottant bas-droite** → popup `Assistant Recrutia` | Préparation de ses entretiens assignés uniquement, questions suggérées ciblées sur ses compétences attribuées, procédure de désistement. |

---

## 2. Règles métier et garde-fous stricts

1. **L'IA propose, l'humain confirme et décide :**
   - L'assistant ne modifie jamais directement le store (`recruitmentService.js`) depuis `sendAssistantPrompt()`.
   - Toute écriture passe par une `confirmation-card` affichant : modification proposée, éléments concernés, effets, motif/justification éditable, boutons `Confirmer` / `Annuler`.
   - La confirmation humaine appelle `confirmAiProposal({ actionType, payload, reason, confirmedBy })` qui journalise `proposé par Assistant IA` + `confirmé par <Nom>`.
2. **Actions formellement interdites à l'IA (`AI_FORBIDDEN_ACTIONS`) :**
   - Approuver, renvoyer ou refuser une demande de recrutement (`request.review`).
   - Verrouiller une grille d'évaluation (`grid.lock`).
   - Valider ou renvoyer une offre ou une stratégie (`posting.review`, `strategy.review`).
   - Proposer, voter ou enregistrer une décision finale (`decision.propose`, `decision.approve`, `decision.record`, `decision.additional_evaluation`).
   - Soumettre ou amender une fiche d'évaluation (`evaluation.submit`).
   - Clôturer la phase d'évaluation (`evaluation.close_phase`).
   - Toute requête utilisateur demandant à l'IA d'exécuter l'un de ces actes déclenche un refus explicite (`APPROVAL_INTENT` dans `src/services/assistant.js`).
3. **Isolation des données (Évaluateur opérationnel) :**
   - L'assistant vérifie que le candidat et l'entretien mentionnés sont bien assignés à l'évaluateur connecté (`who.name`). Tout accès à un autre évaluateur ou au planning global est refusé.
4. **Niveaux de preuve CV (`EVIDENCE_TIERS`) :**
   - Ordre hiérarchique strict : `Projet professionnel` (4) > `Projet académique` (3) > `Formation seule` (2) > `Mentionné seulement` (1) > `Aucune preuve` (0).
   - Chaque critère sur une `candidate-card` affiche son badge de preuve et un extrait de CV surligné (`highlightSegments`).

---

## 3. Types de messages supportés par l'interface

Tous les composants d'affichage conversationnel (`ChatbotWidget` pour le popup et `ManagerAssistantPage` pour l'écran Manager) partagent les mêmes rendus de messages :

1. **`user`** : message saisi par l'utilisateur.
2. **`assistant`** : réponse textuelle structurée (avec possibilité de bouton `Appliquer au formulaire` sur le parcours Manager).
3. **`thinking`** : indicateur d'analyse en cours pendant l'attente asynchrone.
4. **`candidate-card`** : nom, poste, score d'adéquation, badges de preuve par compétence, extrait CV surligné, actions `Ouvrir le CV` et `Proposer la présélection`.
5. **`confirmation-card`** : proposition d'action écrite soumise à validation humaine explicite (`Confirmer` / `Annuler`), désactivée après résolution.
6. **`error`** : message d'erreur avec bouton `Réessayer` relançant la dernière requête.

---

## 4. Architecture du service & raccordement `agentic/`

```text
frontend/src/
  layout/ChatbotWidget.jsx             # Bouton flottant + fenêtre popup (DRH, Recruteur, Éval. interne, Éval. op.)
  pages/responsable/ManagerAssistantPage.jsx  # Écran dédié Manager
  components/chat/                     # Sous-composants partagés (MessageList, CandidateCard, ConfirmationCard, Composer)
  services/assistant.js                # Point d'entrée unique async : sendAssistantPrompt({ role, prompt, actor })
  services/assistant/
    core.js                            # Normalisation, recherche CV, surlignage, banque de questions
    responsable.js                     # Brouillons de demande, statut, règles de grille
    drh.js                             # Briefing décisionnel, écarts, vieillissement
    recruteur.js                       # Sourcing preuves, pourquoi pas X, rejet groupé, dossiers incomplets
    evaluateurs.js                     # Planification sans conflit, reprogrammation, préparation d'entretien
```

### Contrat d'interface pour le remplacement par `agentic/`
Lors du raccordement au backend agentique (`Doax-team1/agentic/`), seul `sendAssistantPrompt({ role, prompt, actor })` dans `frontend/src/services/assistant.js` doit être basculé vers l'API HTTP/SSE :
- **Entrée** : `{ role: string, prompt: string, actor: { id, name, role }, context?: { recruitmentId?: string } }`
- **Sortie** : `Promise<Array<AssistantMessage>>` respectant le schéma `{ id, type: 'assistant' | 'candidate-card' | 'confirmation-card' | 'error', ... }`
- **Exécution des écritures confirmées** : toujours routée vers `confirmAiProposal()` (ou l'endpoint backend métier correspondant), jamais directement par l'agent LLM.
