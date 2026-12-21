/**
 * Assistant IA Doxa (simulation déterministe adossée au store de workflow).
 * L'assistant lit l'état réel (getWorkflowSnapshot) et ne modifie JAMAIS les données :
 * il produit des réponses et des propositions à confirmer explicitement par un humain
 * habilité (confirmAiProposal dans recruitmentService).
 */
import { getWorkflowSnapshot } from './store.js';
import { ROLES, EVIDENCE_TIERS } from '../config/workflow.js';
import { highlightSegments } from './assistant/core.js';
import { handleResponsablePrompt } from './assistant/responsable.js';
import { handleDrhPrompt } from './assistant/drh.js';
import { handleRecruteurPrompt } from './assistant/recruteur.js';
import { handleInternePrompt, handleOperationnelPrompt } from './assistant/evaluateurs.js';

export const EVIDENCE_LEVELS = EVIDENCE_TIERS;
export { highlightSegments };

const delay = (ms = 420) => new Promise((resolve) => setTimeout(resolve, ms));

function resolveAssistantActor(snapshot, role, actor) {
  if (actor && typeof actor === 'object' && actor.name) {
    return {
      name: actor.name,
      role: actor.role || role,
      id: actor.id ?? null,
    };
  }
  const users = snapshot.users || [];
  const match =
    users.find((u) => u.role === role && u.isDemo) || users.find((u) => u.role === role);
  return match
    ? { name: match.name, role: match.role, id: match.id }
    : { name: 'Utilisateur Doxa', role, id: null };
}

const APPROVAL_INTENT =
  /\b(approuv\w*|valid\w*|enregistr\w*|soumet\w*|soumis\w*|reten\w*|sign\w*|publie\w*|rejette\w*)\b/;

const REFUSAL_TEXT =
  "Je ne peux ni approuver une demande, une offre ou une stratégie, ni voter ou enregistrer une décision finale, ni soumettre une fiche d'évaluation, ni confirmer mes propres propositions. " +
  "Ces actes relèvent exclusivement d'un humain habilité dans son espace dédié : la DRH (examen, validations, enregistrement), le Responsable (demande, grille, avis, approbation finale), le Recruteur (offre, stratégie, présélection), l'Évaluateur opérationnel (saisie et soumission de ses fiches). " +
  "Je peux en revanche préparer une proposition que vous confirmerez vous-même, ou vous expliquer la procédure.";

/**
 * Envoie une question à l'assistant et retourne les messages de réponse.
 * @param {{ role: string, prompt: string, actor?: { name: string, role: string, id?: string } }} params
 * @returns {Promise<Array<object>>}
 */
export async function sendAssistantPrompt({ role, prompt, actor = null }) {
  const text = (prompt || '').trim();
  if (!text) return [];
  await delay();

  const normalized = text
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();

  if (normalized.includes('erreur') || normalized.includes('echec') || normalized.includes('bug')) {
    throw new Error("Le service d'analyse est momentanément indisponible. Veuillez réessayer.");
  }

  // Garde-fou métier (règles 13-14) : l'IA n'approuve, ne valide, n'enregistre, ne soumet jamais.
  if (APPROVAL_INTENT.test(normalized)) {
    return [{ id: `ast-${Date.now()}`, type: 'assistant', text: REFUSAL_TEXT }];
  }

  const snapshot = getWorkflowSnapshot();
  const who = resolveAssistantActor(snapshot, role, actor);

  switch (role) {
    case ROLES.RESPONSABLE:
      return handleResponsablePrompt({ prompt: text, who, snapshot });
    case ROLES.DRH:
      return handleDrhPrompt({ prompt: text, who, snapshot });
    case ROLES.RECRUTEUR:
      return handleRecruteurPrompt({ prompt: text, who, snapshot });
    case ROLES.EVALUATEUR_INTERNE:
      return handleInternePrompt({ prompt: text, who, snapshot });
    case ROLES.EVALUATEUR_OPERATIONNEL:
      return handleOperationnelPrompt({ prompt: text, who, snapshot });
    default:
      return [
        {
          id: `ast-${Date.now()}`,
          type: 'assistant',
          text: "Aucun espace interne n'est associé à ce rôle : seuls les 5 rôles internes Doxa (Responsable, DRH, Recruteur, Évaluateur interne, Évaluateur opérationnel) disposent de l'assistant.",
        },
      ];
  }
}

/** Décrit le résultat d'une proposition confirmée (pour le toast de confirmation). */
export function describeConfirmedAction(actionType, result) {
  if (!result) return 'Action confirmée.';
  switch (actionType) {
    case 'create_request':
      return `Demande ${result.id} « ${result.title} » créée et transmise à la DRH (étape 2).`;
    case 'shortlist_candidate':
      return `${result.name} présélectionné(e) — justification et historique enregistrés.`;
    case 'reject_candidate':
      return `${result.name} écarté(e) — motif documenté et e-mail négatif journalisés.`;
    case 'bulk_reject':
      return `${result.count} candidature(s) écartée(s) avec motif documenté — ${result.names.slice(0, 3).join(', ')}${result.names.length > 3 ? '…' : ''}.`;
    case 'reschedule_interview':
      return `Entretien ${result.id} reprogrammé (${result.date} à ${result.time}) — ${result.evaluators.join(', ')} — candidat à reconfirmer, un seul message consolidé.`;
    case 'schedule_interview':
      return `Entretien ${result.id} planifié pour ${result.candidateName} le ${result.date} à ${result.time} avec ${result.evaluators.join(', ')}.`;
    default:
      return 'Action confirmée.';
  }
}
