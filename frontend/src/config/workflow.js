/**
 * Référentiel métier Doxa (Cahier des charges TC XIII + Brief fonctionnel).
 * Source unique de vérité : 9 étapes, 5 rôles internes, statuts, matrice d'autorisations.
 * Aucun espace candidat : les candidats sont des dossiers pilotés par les équipes internes.
 */

export const ROLES = {
  RESPONSABLE: 'responsable',
  DRH: 'drh',
  RECRUTEUR: 'recruteur',
  EVALUATEUR_INTERNE: 'evaluateur_interne',
  EVALUATEUR_OPERATIONNEL: 'evaluateur_operationnel',
};

export const ROLE_LABELS = {
  [ROLES.RESPONSABLE]: 'Responsable',
  [ROLES.DRH]: 'DRH',
  [ROLES.RECRUTEUR]: 'Recruteur',
  [ROLES.EVALUATEUR_INTERNE]: 'Évaluateur interne',
  [ROLES.EVALUATEUR_OPERATIONNEL]: 'Évaluateur opérationnel',
};

/** Les 9 étapes officielles du processus de recrutement Doxa. */
export const WORKFLOW_STEPS = [
  {
    step: 1,
    key: 'besoin',
    label: 'Expression du besoin',
    shortLabel: 'Besoin',
    actor: 'Responsable',
    description: 'Le responsable décrit le poste, le motif et les compétences indispensables.',
  },
  {
    step: 2,
    key: 'examen',
    label: 'Examen & lancement',
    shortLabel: 'Examen DRH',
    actor: 'DRH',
    description: 'La DRH approuve, renvoie pour précisions ou refuse la demande.',
  },
  {
    step: 3,
    key: 'profil',
    label: 'Profil, offre & grille',
    shortLabel: 'Profil & grille',
    actor: 'Recruteur · Responsable',
    description: "Le recruteur rédige l'offre, le responsable construit et verrouille la grille.",
  },
  {
    step: 4,
    key: 'strategie',
    label: 'Stratégie de recherche & diffusion',
    shortLabel: 'Stratégie',
    actor: 'Recruteur · DRH',
    description: 'Le recruteur propose les canaux et leur justification, la DRH valide.',
  },
  {
    step: 5,
    key: 'reception',
    label: 'Réception des candidatures',
    shortLabel: 'Réception',
    actor: 'Recruteur',
    description: 'Le recruteur traite les candidatures, signale les dossiers incomplets et présélectionne.',
  },
  {
    step: 6,
    key: 'preselection',
    label: "Présélection & plan d'évaluation",
    shortLabel: 'Présélection',
    actor: 'Responsable · Évaluateur interne',
    description: "Le responsable donne son avis, l'évaluateur interne affecte et planifie les entretiens.",
  },
  {
    step: 7,
    key: 'evaluation',
    label: 'Évaluations & entretiens',
    shortLabel: 'Évaluation',
    actor: 'Évaluateur interne · Évaluateur opérationnel',
    description: 'Les entretiens ont lieu, les fiches sont remplies à partir de la grille verrouillée.',
  },
  {
    step: 8,
    key: 'synthese',
    label: 'Synthèse comparative',
    shortLabel: 'Synthèse',
    actor: 'Recruteur',
    description: 'Le recruteur compile les évaluations et transmet sa synthèse à la DRH.',
  },
  {
    step: 9,
    key: 'decision',
    label: 'Décision finale conjointe',
    shortLabel: 'Décision finale',
    actor: 'DRH · Responsable',
    description: "La DRH propose ou enregistre, le responsable approuve : l'accord des deux est requis.",
  },
];

export const NO_CANDIDATE = 'NO_CANDIDATE';
export const ADDITIONAL_EVALUATION = 'ADDITIONAL_EVALUATION';

/** Motifs de besoin (MG1) — champs conditionnels du formulaire de demande. */
export const REQUEST_REASONS = {
  departure: {
    label: "Départ d'un collaborateur",
    hint: 'Précisez le poste libéré et la date de départ.',
    detailLabel: 'Poste libéré & date de départ',
  },
  new_post: {
    label: 'Création de poste',
    hint: 'Précisez le lien hiérarchique et les objectifs du nouveau poste.',
    detailLabel: 'Rattachement hiérarchique & objectifs',
  },
  workload: {
    label: "Hausse d'activité / charge",
    hint: "Chiffrez la hausse d'activité et son impact.",
    detailLabel: "Indicateurs de hausse d'activité",
  },
  new_initiative: {
    label: 'Nouveau projet / initiative',
    hint: 'Décrivez le projet et le calendrier prévisionnel.',
    detailLabel: 'Projet & calendrier prévisionnel',
  },
};

export const SKILL_TIERS = {
  MUST_HAVE: "Indispensable à l'arrivée",
  NICE_TO_HAVE: 'Souhaitable',
  LEARNABLE: 'Apprenable après embauche',
};

export const SKILL_TIER_KEYS = {
  must_have: SKILL_TIERS.MUST_HAVE,
  nice_to_have: SKILL_TIERS.NICE_TO_HAVE,
  learnable: SKILL_TIERS.LEARNABLE,
};

export const SKILL_TIER_OPTIONS = [
  { value: 'must_have', label: SKILL_TIERS.MUST_HAVE, tone: 'navy' },
  { value: 'nice_to_have', label: SKILL_TIERS.NICE_TO_HAVE, tone: 'purple' },
  { value: 'learnable', label: SKILL_TIERS.LEARNABLE, tone: 'neutral' },
];

export const EVIDENCE_TIERS = {
  PRO: 'Projet professionnel',
  ACADEMIC: 'Projet académique',
  TRAINING: 'Formation seule',
  MENTIONED: 'Mentionné seulement',
  NONE: 'Aucune preuve',
};

export const EVIDENCE_RANK = {
  [EVIDENCE_TIERS.PRO]: 4,
  [EVIDENCE_TIERS.ACADEMIC]: 3,
  [EVIDENCE_TIERS.TRAINING]: 2,
  [EVIDENCE_TIERS.MENTIONED]: 1,
  [EVIDENCE_TIERS.NONE]: 0,
};

export const EVIDENCE_BY_RANK = [
  EVIDENCE_TIERS.NONE,
  EVIDENCE_TIERS.MENTIONED,
  EVIDENCE_TIERS.TRAINING,
  EVIDENCE_TIERS.ACADEMIC,
  EVIDENCE_TIERS.PRO,
];

/** Statuts d'une demande / d'un recrutement. "returned" ≠ "rejected". */
export const RECRUITMENT_STATUSES = {
  progress: { label: 'En cours', badge: 'progress' },
  waiting: { label: 'En attente', badge: 'waiting' },
  returned: { label: 'Retournée pour précisions', badge: 'returned' },
  rejected: { label: 'Refusée', badge: 'rejected' },
  accepted: { label: 'Pourvue', badge: 'accepted' },
  closed: { label: 'Clôturée sans candidat', badge: 'closed' },
};

/** Statuts applicatifs (chaque candidature a son propre statut et son historique). */
export const APPLICATION_STAGES = {
  received: { label: 'Candidature reçue', badge: 'info' },
  incomplete: { label: 'Dossier incomplet', badge: 'warning' },
  review: { label: "En cours d'examen", badge: 'progress' },
  shortlisted: { label: 'Présélectionnée', badge: 'purple' },
  interview: { label: 'Entretien planifié', badge: 'info' },
  evaluated: { label: 'Évaluations complètes', badge: 'purple' },
  finalist: { label: 'Finaliste', badge: 'progress' },
  selected: { label: 'Retenue', badge: 'success' },
  not_selected: { label: 'Non retenue', badge: 'neutral' },
  rejected: { label: 'Écartée', badge: 'danger' },
  withdrawn: { label: 'Désistée', badge: 'neutral' },
};

export const INTERVIEW_STATUSES = {
  proposed: { label: 'Proposé — attente candidat', badge: 'warning' },
  confirmed: { label: 'Confirmé par le candidat', badge: 'success' },
  change_requested: { label: 'Autre créneau demandé', badge: 'warning' },
  needs_rescheduling: { label: 'À reprogrammer', badge: 'danger' },
  completed: { label: 'Réalisé', badge: 'neutral' },
  cancelled: { label: 'Annulé', badge: 'neutral' },
};

export const EVALUATION_STATUSES = {
  missing: { label: 'Manquante', badge: 'danger' },
  draft: { label: 'Brouillon', badge: 'progress' },
  submitted: { label: 'Soumise & verrouillée', badge: 'success' },
  flagged: { label: 'Version de grille obsolète', badge: 'warning' },
};

export const BADGE_TONES = [
  'progress',
  'waiting',
  'returned',
  'rejected',
  'accepted',
  'closed',
  'info',
  'success',
  'warning',
  'danger',
  'purple',
  'neutral',
];

export const REJECTION_REASON_CODES = [
  { code: 'must_have_missing', label: 'Compétence indispensable non démontrée' },
  { code: 'experience_insufficient', label: 'Expérience insuffisante' },
  { code: 'training_only', label: 'Formation seule, sans mise en pratique' },
  { code: 'documents_incomplete', label: 'Dossier incomplet après relance' },
  { code: 'role_mismatch', label: 'Adéquation insuffisante avec le poste' },
  { code: 'withdrawn', label: 'Désistement du candidat' },
  { code: 'other', label: 'Autre motif (à préciser)' },
];

/** Canaux de recherche (RC2) avec justification attendue. */
export const SEARCH_CHANNELS = [
  'Site carrières Doxa',
  'Cooptation interne',
  'LinkedIn',
  'Emploitic',
  'Réseau universitaire',
  'Communautés métier / associations',
  'Cabinet spécialisé',
];

/** Bibliothèque de modèles d'e-mails (I1). */
export const EMAIL_TEMPLATES = [
  {
    id: 'invite',
    label: 'Invitation entretien',
    subject: 'Doxa — Invitation à votre entretien',
    body: 'Bonjour,\n\nNous avons le plaisir de vous inviter à un entretien dans le cadre de votre candidature. Vous recevrez les modalités pratiques dans un message séparé.\n\nCordialement,\nL’équipe recrutement Doxa',
    description: 'Envoyée lors de la planification d’un entretien.',
  },
  {
    id: 'documents',
    label: 'Demande de documents complémentaires',
    subject: 'Doxa — Pièces manquantes à votre dossier',
    body: 'Bonjour,\n\nPour poursuivre l’examen de votre candidature, merci de nous transmettre les pièces manquantes listées dans votre espace.\n\nCordialement,\nL’équipe recrutement Doxa',
    description: 'Relance un dossier incomplet (documents manquants).',
  },
  {
    id: 'reject',
    label: 'Réponse négative après présélection',
    subject: 'Suite à votre candidature chez Doxa',
    body: 'Bonjour,\n\nNous vous remercions pour l’intérêt porté à Doxa. Après étude de votre dossier, nous ne poursuivrons pas votre candidature pour ce poste.\n\nNous vous souhaitons une pleine réussite dans vos recherches.\n\nCordialement,\nL’équipe recrutement Doxa',
    description: 'Envoyée uniquement après enregistrement d’un rejet motivé.',
  },
  {
    id: 'reschedule',
    label: 'Modification de créneau',
    subject: 'Doxa — Mise à jour de votre entretien',
    body: 'Bonjour,\n\nVotre entretien a été reprogrammé. Le nouveau créneau remplace définitivement l’ancien.\n\nCordialement,\nL’équipe recrutement Doxa',
    description: 'Un seul message consolidé par candidat lors d’une reprogrammation.',
  },
  {
    id: 'outcome',
    label: 'Issue finale de candidature',
    subject: 'Doxa — Issue de votre candidature',
    body: 'Bonjour,\n\nNous vous remercions pour votre démarche. Après notre processus de décision, votre candidature n’a pas été retenue pour ce poste.\n\nCordialement,\nL’équipe recrutement Doxa',
    description: 'Message respectueux après la décision finale enregistrée.',
  },
];

/**
 * Matrice d'autorisations : chaque action est réservée à des rôles précis.
 * Les préconditions d'étape / de statut sont vérifiées dans recruitmentService.
 */
export const PERMISSIONS = {
  'request.create': [ROLES.RESPONSABLE],
  'request.resubmit': [ROLES.RESPONSABLE],
  'request.review': [ROLES.DRH],
  'request.comment': [ROLES.RESPONSABLE, ROLES.DRH],

  'grid.update': [ROLES.RESPONSABLE],
  'grid.lock': [ROLES.RESPONSABLE],
  'shortlist.opinion': [ROLES.RESPONSABLE],

  'posting.save': [ROLES.RECRUTEUR],
  'posting.submit': [ROLES.RECRUTEUR],
  'posting.review': [ROLES.DRH],
  'strategy.submit': [ROLES.RECRUTEUR],
  'strategy.review': [ROLES.DRH],

  'candidate.screen': [ROLES.RECRUTEUR],
  'candidate.document_request': [ROLES.RECRUTEUR],
  'candidate.document_receive': [ROLES.RECRUTEUR],
  'candidate.email': [ROLES.RECRUTEUR],
  'shortlist.handover': [ROLES.RECRUTEUR],
  'candidate.withdraw': [ROLES.RECRUTEUR, ROLES.EVALUATEUR_INTERNE],
  'synthesis.submit': [ROLES.RECRUTEUR],

  'decision.propose': [ROLES.DRH],
  'decision.approve': [ROLES.RESPONSABLE],
  'decision.record': [ROLES.DRH],
  'decision.additional_evaluation': [ROLES.DRH],

  'evaluation.plan': [ROLES.EVALUATEUR_INTERNE],
  'interview.schedule': [ROLES.EVALUATEUR_INTERNE],
  'interview.reschedule': [ROLES.EVALUATEUR_INTERNE],
  'interview.reply': [ROLES.EVALUATEUR_INTERNE, ROLES.RECRUTEUR],
  'evaluation.remind': [ROLES.EVALUATEUR_INTERNE],
  'evaluation.close_phase': [ROLES.EVALUATEUR_INTERNE],

  'evaluation.save': [ROLES.EVALUATEUR_OPERATIONNEL],
  'evaluation.submit': [ROLES.EVALUATEUR_OPERATIONNEL],
  'evaluation.amend': [ROLES.EVALUATEUR_OPERATIONNEL],
  'availability.declare': [ROLES.EVALUATEUR_OPERATIONNEL],

  'users.manage': [ROLES.DRH],
  'assignment.manage': [ROLES.DRH],
  'audit.read': [ROLES.RESPONSABLE, ROLES.DRH],
};

/** Actions qu'un assistant IA ne peut jamais exécuter ni confirmer lui-même. */
export const AI_FORBIDDEN_ACTIONS = [
  'request.review',
  'grid.lock',
  'posting.review',
  'strategy.review',
  'decision.propose',
  'decision.approve',
  'decision.record',
  'decision.additional_evaluation',
  'evaluation.submit',
  'evaluation.close_phase',
];

export function getStepMeta(step) {
  return WORKFLOW_STEPS.find((s) => s.step === step) ?? WORKFLOW_STEPS[0];
}

export function canRole(role, action) {
  return (PERMISSIONS[action] || []).includes(role);
}

export function getTodayIso() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function daysBetween(fromIso, toIso = getTodayIso()) {
  if (!fromIso) return 0;
  const from = new Date(`${String(fromIso).slice(0, 10)}T00:00:00`);
  const to = new Date(`${toIso}T00:00:00`);
  if (Number.isNaN(from.getTime()) || Number.isNaN(to.getTime())) return 0;
  return Math.max(0, Math.round((to - from) / 86400000));
}
