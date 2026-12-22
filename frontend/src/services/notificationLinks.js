/**
 * Backend notification kinds → French title and the page that holds the record, for the user's role.
 * Kinds come from the backend's notify() calls (gestion_* services and services/workflow/notifications.py).
 */
const TITLES = {
  request_submitted: 'Nouvelle demande de recrutement à examiner',
  request_approved: 'Demande approuvée par la DRH',
  request_returned: 'Demande renvoyée pour modifications',
  request_rejected: 'Demande refusée par la DRH',
  request_cancelled: 'Recrutement annulé',
  request_closed: 'Recrutement clôturé',
  request_comment: 'Nouveau message sur une demande',
  posting_submitted: 'Offre d’emploi à valider',
  posting_approved: 'Offre d’emploi approuvée',
  posting_returned: 'Offre d’emploi renvoyée pour correction',
  posting_rejected: 'Offre d’emploi rejetée',
  strategy_submitted: 'Stratégie de recherche à valider',
  strategy_approved: 'Stratégie de recherche approuvée',
  strategy_returned: 'Stratégie de recherche renvoyée pour correction',
  strategy_rejected: 'Stratégie de recherche rejetée',
  assignment_created: 'Nouvelle affectation à un recrutement',
  application_received: 'Nouvelle candidature reçue',
  opinion_requested: 'Votre avis est demandé sur un candidat',
  opinion_given: 'Le responsable a donné son avis',
  shortlist_ready: 'Présélection prête',
  interview_proposed: 'Proposition d’entretien',
  interview_invited: 'Entretien planifié',
  proposal_accepted: 'Créneau d’entretien accepté',
  proposal_declined: 'Créneau d’entretien refusé',
  assessor_withdrew: 'Un évaluateur s’est désisté',
  reschedule_requested: 'Un candidat demande un autre créneau',
  evaluations_complete: 'Toutes les évaluations sont soumises',
  synthesis_forwarded: 'Synthèse transmise',
  decision_to_validate: 'Décision finale à approuver',
  decision_validated: 'Décision finale approuvée par les deux parties',
  decision_refused: 'Décision finale refusée',
  decision_recorded: 'Décision finale enregistrée — recrutement clôturé',
  complementary_evaluation: 'Évaluation complémentaire demandée',
};

export function notificationTitle(kind) {
  return TITLES[kind] || String(kind || 'Notification').replace(/_/g, ' ');
}

const ROLE_PAGE = {
  // role → { area: path }
  responsable: { request: '/mes-demandes', decision: '/decisions-finales', opinion: '/preselections', default: '/tableau-de-bord' },
  drh: { request: '/demandes', review: '/offres-et-strategies', decision: '/decisions-finales', default: '/tableau-de-bord' },
  recruteur: { review: '/offres-et-strategies', application: '/candidatures', opinion: '/candidatures', synthesis: '/syntheses', default: '/tableau-de-bord' },
  evaluateur_interne: { interview: '/planning', evaluation: '/suivi-evaluations', default: '/tableau-d-evaluation' },
  evaluateur_operationnel: { interview: '/mes-entretiens', default: '/mes-entretiens' },
};

const AREA = {
  request_submitted: 'request', request_approved: 'request', request_returned: 'request', request_rejected: 'request',
  request_comment: 'request', posting_submitted: 'review', posting_approved: 'review', posting_returned: 'review',
  posting_rejected: 'review', strategy_submitted: 'review', strategy_approved: 'review', strategy_returned: 'review',
  strategy_rejected: 'review', application_received: 'application', opinion_requested: 'opinion', opinion_given: 'opinion',
  shortlist_ready: 'opinion', interview_proposed: 'interview', interview_invited: 'interview', proposal_accepted: 'interview',
  proposal_declined: 'interview', assessor_withdrew: 'interview', reschedule_requested: 'interview',
  evaluations_complete: 'evaluation', synthesis_forwarded: 'decision', decision_to_validate: 'decision',
  decision_validated: 'decision', decision_refused: 'decision', decision_recorded: 'decision',
  complementary_evaluation: 'decision',
};

/** The page to open for a notification: the recruitment file when it is about a request, else the role's list. */
export function notificationPath(n, role) {
  const pages = ROLE_PAGE[role] || {};
  const area = AREA[n.kind];
  if (n.entity_type === 'request' && n.entity_id && ['request_closed', 'request_cancelled', 'assignment_created'].includes(n.kind)) {
    return `/recrutements/${n.entity_id}`;
  }
  if (area && pages[area]) return pages[area];
  if (n.entity_type === 'request' && n.entity_id) return `/recrutements/${n.entity_id}`;
  return pages.default || '/tableau-de-bord';
}
