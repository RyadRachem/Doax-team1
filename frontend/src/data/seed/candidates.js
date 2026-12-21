import { EVIDENCE_BY_RANK, EVIDENCE_TIERS } from '../../config/workflow.js';

/* ============================================================================
 * Candidatures de démonstration.
 * Un candidat = une candidature (un même candidat peut postuler à 2 offres :
 * chaque candidature possède son propre statut et son propre historique).
 * ========================================================================== */

function emailFor(name) {
  const clean = name
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z]+/g, '.');
  return `${clean}@mail.dz`;
}

let historySeq = 0;
function h(date, actor, stage, reason) {
  historySeq += 1;
  return { id: `CH-${String(historySeq).padStart(3, '0')}`, date, actor, stage, reason };
}

function docs(extra = []) {
  return [
    { name: 'CV', status: 'received' },
    { name: 'Lettre de motivation', status: 'received' },
    ...extra,
  ];
}

const completeDocs = () => docs([{ name: 'Copie du diplôme', status: 'received' }]);

function evidences(levels, names = ['SQL & modélisation', 'Power BI / DataViz', 'Python (pandas)', 'Communication métier']) {
  return names.map((skill, idx) => ({ skill, level: levels[idx] ?? EVIDENCE_TIERS.NONE }));
}

function baseCandidate(overrides) {
  return {
    id: '',
    recruitmentId: '',
    name: '',
    email: '',
    phone: '+213 550 00 00 00',
    city: 'Alger',
    experienceYears: 3,
    source: 'LinkedIn',
    matchScore: 70,
    stage: 'review',
    appliedAt: '2026-12-08',
    cvSummary: '',
    skillsEvidence: [],
    shortlistJustification: '',
    rejectionReason: '',
    rejectionCode: '',
    responsableOpinion: null,
    documents: completeDocs(),
    documentsRequestedAt: null,
    documentsReceivedAt: null,
    history: [],
    ...overrides,
  };
}

const authoredCandidates = [
  /* ------------------------------- REC-2026-041 ------------------------------- */
  baseCandidate({
    id: 'cand-104',
    recruitmentId: 'REC-2026-041',
    name: 'Lina Cherifi',
    email: emailFor('Lina Cherifi'),
    phone: '+213 550 42 18 90',
    city: 'Alger',
    experienceYears: 5,
    source: 'LinkedIn',
    matchScore: 91,
    stage: 'interview',
    appliedAt: '2026-12-04',
    cvSummary:
      '5 ans d’expérience chez Mobilis Services. Conception de 4 tableaux de bord Power BI sur des flux de ventes mensuels (120 000 lignes) et requêtes SQL d’audit qualité. Formation Python appliquée à la préparation de données.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.ACADEMIC, EVIDENCE_TIERS.PRO],
    ),
    shortlistJustification:
      'Preuves professionnelles sur SQL et Power BI (tableaux de bord en production) ; très bonne capacité de restitution auprès des métiers.',
    responsableOpinion: {
      decision: 'favorable',
      comment: 'Profil très structuré, à confirmer en entretien technique.',
      actor: 'Nassim Benali',
      date: '2026-12-14 09:20',
    },
    documentsReceivedAt: '2026-12-05',
    history: [
      h('2026-12-18 11:00', 'Amel Khelifi', 'interview', 'Entretien technique réalisé (INT-903).'),
      h('2026-12-10 09:15', 'Inès Mansouri', 'interview', 'Entretien planifié le 2026-12-18 à 11:00 (INT-903).'),
      h('2026-12-09 16:40', 'Inès Mansouri', 'shortlisted', 'SQL et Power BI démontrés sur des projets professionnels chiffrés.'),
      h('2026-12-06 10:05', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-12-04 14:22', 'Inès Mansouri', 'received', 'Candidature reçue via LinkedIn.'),
    ],
  }),
  baseCandidate({
    id: 'cand-224',
    recruitmentId: 'REC-2026-041',
    name: 'Sofiane Mokrani',
    email: emailFor('Sofiane Mokrani'),
    phone: '+213 770 81 22 10',
    city: 'Alger',
    experienceYears: 4,
    source: 'Cooptation interne',
    matchScore: 87,
    stage: 'interview',
    appliedAt: '2026-12-05',
    cvSummary:
      'Analyste BI dans le secteur bancaire : automatisation des reportings réglementaires sous SQL Server et Power BI (direction financière, 4 agences). Notions de Python (pandas) vues en formation.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.MENTIONED, EVIDENCE_TIERS.PRO],
    ),
    shortlistJustification:
      'Automatisation de reportings réglementaires en production sous SQL Server / Power BI ; coopté par l’équipe data.',
    responsableOpinion: {
      decision: 'favorable',
      comment: 'Bon profil bancaire, à recevoir en entretien technique.',
      actor: 'Nassim Benali',
      date: '2026-12-14 09:25',
    },
    documentsReceivedAt: '2026-12-06',
    history: [
      h('2026-12-19 10:10', 'Amel Khelifi', 'interview', 'Entretien planifié le 2026-12-26 à 10:00 (INT-904).'),
      h('2026-12-09 17:05', 'Inès Mansouri', 'shortlisted', 'Reporting réglementaire SQL Server / Power BI en production.'),
      h('2026-12-06 11:30', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-12-05 09:40', 'Inès Mansouri', 'received', 'Candidature reçue via cooptation interne.'),
    ],
  }),
  baseCandidate({
    id: 'cand-219',
    recruitmentId: 'REC-2026-041',
    name: 'Riad Benkhelifa',
    email: emailFor('Riad Benkhelifa'),
    phone: '+213 661 19 04 33',
    city: 'Blida',
    experienceYears: 2,
    source: 'Emploitic',
    matchScore: 76,
    stage: 'shortlisted',
    appliedAt: '2026-12-06',
    cvSummary:
      'Projet de fin d’études sur la segmentation clientèle avec PostgreSQL. Power BI cité dans la rubrique compétences techniques, sans réalisation détaillée.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.ACADEMIC, EVIDENCE_TIERS.MENTIONED, EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.ACADEMIC],
    ),
    shortlistJustification:
      'Projet académique PostgreSQL solide ; Power BI mentionné seulement — à vérifier en entretien.',
    responsableOpinion: {
      decision: 'reservations',
      comment: 'Profil junior : vérifier la pratique réelle de Power BI avant l’entretien.',
      actor: 'Nassim Benali',
      date: '2026-12-14 09:30',
    },
    documentsReceivedAt: '2026-12-07',
    history: [
      h('2026-12-09 17:20', 'Inès Mansouri', 'shortlisted', 'Projet académique SQL ; Power BI à confirmer.'),
      h('2026-12-07 09:15', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-12-06 16:48', 'Inès Mansouri', 'received', 'Candidature reçue via Emploitic.'),
    ],
  }),
  baseCandidate({
    id: 'cand-231',
    recruitmentId: 'REC-2026-041',
    name: 'Meriem Kaci',
    email: emailFor('Meriem Kaci'),
    phone: '+213 552 90 11 45',
    city: 'Tipaza',
    experienceYears: 1,
    source: 'Site carrières Doxa',
    matchScore: 54,
    stage: 'rejected',
    appliedAt: '2026-12-07',
    cvSummary: 'Jeune diplômée en informatique décisionnelle, stage de 3 mois sur Excel avancé et notions SQL.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.NONE, EVIDENCE_TIERS.NONE, EVIDENCE_TIERS.ACADEMIC],
    ),
    rejectionCode: 'experience_insufficient',
    rejectionReason: 'Expérience SQL insuffisante sur environnement de production (formation seule).',
    documentsReceivedAt: '2026-12-07',
    history: [
      h('2026-12-18 17:30', 'Inès Mansouri', 'rejected', 'Motif : expérience SQL insuffisante sur environnement de production (formation seule).'),
      h('2026-12-08 10:12', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-12-07 11:25', 'Inès Mansouri', 'received', 'Candidature reçue via le site carrières Doxa.'),
    ],
  }),
  baseCandidate({
    id: 'cand-233',
    recruitmentId: 'REC-2026-041',
    name: 'Anis Ferhat',
    email: emailFor('Anis Ferhat'),
    phone: '+213 559 07 31 62',
    city: 'Boumerdès',
    experienceYears: 3,
    source: 'LinkedIn',
    matchScore: 49,
    stage: 'rejected',
    appliedAt: '2026-12-08',
    cvSummary:
      'Développeur Java / Spring depuis 3 ans. Aucune expérience de data visualisation ni de modélisation décisionnelle.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.NONE, EVIDENCE_TIERS.MENTIONED, EVIDENCE_TIERS.MENTIONED],
    ),
    rejectionCode: 'role_mismatch',
    rejectionReason: 'Candidature orientée développement Java sans expérience concrète en BI ou reporting.',
    documentsReceivedAt: '2026-12-08',
    history: [
      h('2026-12-17 15:10', 'Inès Mansouri', 'rejected', 'Motif : candidature orientée développement Java sans expérience concrète en BI.'),
      h('2026-12-09 09:05', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-12-08 13:55', 'Inès Mansouri', 'received', 'Candidature reçue via LinkedIn.'),
    ],
  }),

  /* ------------------------------- REC-2026-040 ------------------------------- */
  baseCandidate({
    id: 'cand-400',
    recruitmentId: 'REC-2026-040',
    name: 'Lina Cherifi',
    email: emailFor('Lina Cherifi'),
    phone: '+213 550 42 18 90',
    city: 'Alger',
    experienceYears: 5,
    source: 'LinkedIn',
    matchScore: 90,
    stage: 'shortlisted',
    appliedAt: '2026-12-09',
    cvSummary:
      '5 ans d’expérience chez Mobilis Services. 4 tableaux de bord Power BI sur flux de ventes mensuels (120 000 lignes) et requêtes SQL d’audit qualité ; Python (pandas) en projet académique.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.ACADEMIC, EVIDENCE_TIERS.PRO],
    ),
    shortlistJustification:
      'Preuves professionnelles SQL & Power BI — profil senior pour le pôle reporting Oran. Seconde candidature de la candidate, distincte de REC-2026-041.',
    documentsReceivedAt: '2026-12-10',
    history: [
      h('2026-12-12 11:20', 'Inès Mansouri', 'shortlisted', 'Preuves professionnelles SQL & Power BI ; profil senior pour le pôle reporting Oran.'),
      h('2026-12-10 09:30', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-12-09 10:15', 'Inès Mansouri', 'received', 'Candidature reçue via LinkedIn.'),
    ],
  }),
  baseCandidate({
    id: 'cand-401',
    recruitmentId: 'REC-2026-040',
    name: 'Rania Bouzid',
    email: emailFor('Rania Bouzid'),
    phone: '+213 551 74 02 18',
    city: 'Oran',
    experienceYears: 3,
    source: 'Cooptation interne',
    matchScore: 88,
    stage: 'shortlisted',
    appliedAt: '2026-12-10',
    cvSummary:
      '3 ans en BI retail : conception de 6 tableaux de bord Power BI (ventes et stocks) et modélisation SQL en étoile. Python utilisé en formation seulement.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.PRO],
    ),
    shortlistJustification:
      'Dashboards Power BI en production dans le retail et modélisation SQL en étoile ; bonne culture métier commerciale.',
    documentsReceivedAt: '2026-12-11',
    history: [
      h('2026-12-13 10:05', 'Inès Mansouri', 'shortlisted', 'Dashboards Power BI en production (retail) et modélisation SQL en étoile.'),
      h('2026-12-11 09:25', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-12-10 15:40', 'Inès Mansouri', 'received', 'Candidature reçue via cooptation interne.'),
    ],
  }),
  baseCandidate({
    id: 'cand-402',
    recruitmentId: 'REC-2026-040',
    name: 'Walid Hamadi',
    email: emailFor('Walid Hamadi'),
    phone: '+213 660 22 81 47',
    city: 'Oran',
    experienceYears: 4,
    source: 'Emploitic',
    matchScore: 82,
    stage: 'incomplete',
    appliedAt: '2026-12-11',
    cvSummary:
      '4 ans en analyse de données logistique : requêtes SQL complexes et reporting Power BI. Projet académique de prévision avec Python.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.ACADEMIC, EVIDENCE_TIERS.ACADEMIC, EVIDENCE_TIERS.PRO],
    ),
    documents: docs([
      { name: 'Copie du diplôme', status: 'missing' },
      { name: 'Attestation de travail', status: 'missing' },
    ]),
    documentsRequestedAt: '2026-12-14 10:00',
    history: [
      h('2026-12-14 10:00', 'Inès Mansouri', 'incomplete', 'Relance documents envoyée : copie du diplôme et attestation de travail manquantes.'),
      h('2026-12-12 09:10', 'Inès Mansouri', 'review', 'Dossier en cours d’examen.'),
      h('2026-12-11 17:02', 'Inès Mansouri', 'received', 'Candidature reçue via Emploitic.'),
    ],
  }),
  baseCandidate({
    id: 'cand-403',
    recruitmentId: 'REC-2026-040',
    name: 'Nesrine Ait Ali',
    email: emailFor('Nesrine Ait Ali'),
    phone: '+213 554 90 12 03',
    city: 'Oran',
    experienceYears: 2,
    source: 'Emploitic',
    matchScore: 71,
    stage: 'review',
    appliedAt: '2026-12-12',
    cvSummary:
      '2 ans en contrôle de gestion : reporting Excel avancé, projet académique SQL, formation Power BI de 3 jours. Python découvert en autoformation.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.ACADEMIC, EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.ACADEMIC],
    ),
    documentsReceivedAt: '2026-12-12',
    history: [
      h('2026-12-13 09:40', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-12-12 11:15', 'Inès Mansouri', 'received', 'Candidature reçue via Emploitic.'),
    ],
  }),
  baseCandidate({
    id: 'cand-404',
    recruitmentId: 'REC-2026-040',
    name: 'Bilal Zerrouki',
    email: emailFor('Bilal Zerrouki'),
    phone: '+213 553 20 78 94',
    city: 'Sidi Bel Abbès',
    experienceYears: 2,
    source: 'Site carrières Doxa',
    matchScore: 48,
    stage: 'rejected',
    appliedAt: '2026-12-12',
    cvSummary:
      '2 ans support applicatif. Formation SQL de 5 jours et sensibilisation Power BI ; aucune réalisation de projet data.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.NONE, EVIDENCE_TIERS.NONE, EVIDENCE_TIERS.MENTIONED],
    ),
    rejectionCode: 'must_have_missing',
    rejectionReason: 'Compétence SQL non démontrée sur projet professionnel (formation seule).',
    documentsReceivedAt: '2026-12-12',
    history: [
      h('2026-12-16 14:20', 'Inès Mansouri', 'rejected', 'Proposition IA confirmée par Inès Mansouri — SQL non démontré sur projet professionnel (formation seule).'),
      h('2026-12-13 09:15', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-12-12 16:05', 'Inès Mansouri', 'received', 'Candidature reçue via le site carrières Doxa.'),
    ],
  }),
  baseCandidate({
    id: 'cand-405',
    recruitmentId: 'REC-2026-040',
    name: 'Kenza Meziane',
    email: emailFor('Kenza Meziane'),
    phone: '+213 662 31 09 85',
    city: 'Oran',
    experienceYears: 3,
    source: 'LinkedIn',
    matchScore: 79,
    stage: 'withdrawn',
    appliedAt: '2026-12-13',
    cvSummary:
      '3 ans en marketing digital : tableaux de bord Power BI académiques et requêtes SQL académiques ; formation Python.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.ACADEMIC, EVIDENCE_TIERS.ACADEMIC, EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.PRO],
    ),
    rejectionReason: 'Désistement transmis par e-mail le 16/12 (a accepté un autre poste).',
    documentsReceivedAt: '2026-12-13',
    history: [
      h('2026-12-16 09:50', 'Inès Mansouri', 'withdrawn', 'Désistement enregistré (autre poste accepté).'),
      h('2026-12-14 10:30', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-12-13 12:05', 'Inès Mansouri', 'received', 'Candidature reçue via LinkedIn.'),
    ],
  }),
  baseCandidate({
    id: 'cand-406',
    recruitmentId: 'REC-2026-040',
    name: 'Yacine Ould',
    email: emailFor('Yacine Ould'),
    phone: '+213 558 63 41 27',
    city: 'Oran',
    experienceYears: 1,
    source: 'Site carrières Doxa',
    matchScore: 55,
    stage: 'received',
    appliedAt: '2026-12-19',
    cvSummary: '1 an en assistance administrative. Compétences SQL mentionnées en liste sans réalisation décrite.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.MENTIONED, EVIDENCE_TIERS.NONE, EVIDENCE_TIERS.NONE, EVIDENCE_TIERS.ACADEMIC],
    ),
    history: [h('2026-12-19 08:45', 'Inès Mansouri', 'received', 'Candidature reçue via le site carrières Doxa.')],
  }),

  /* ------------------------------- REC-2026-038 ------------------------------- */
  baseCandidate({
    id: 'cand-250',
    recruitmentId: 'REC-2026-038',
    name: 'Karim Boudiaf',
    email: emailFor('Karim Boudiaf'),
    phone: '+213 555 31 09 77',
    city: 'Oran',
    experienceYears: 6,
    source: 'Emploitic',
    matchScore: 89,
    stage: 'interview',
    appliedAt: '2026-11-22',
    cvSummary:
      '6 ans en gestion de portefeuille PME dans les télécoms à Oran. Taux de rétention de 94 % sur 2025, suivi quotidien du CRM et gestion des réclamations grands comptes.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.PRO],
      ['Gestion des objections clients', 'Maîtrise des indicateurs CRM', 'Rigueur administrative'],
    ),
    shortlistJustification:
      'Portefeuille PME de 120 clients, rétention 94 % : preuves professionnelles sur les 3 critères.',
    responsableOpinion: {
      decision: 'favorable',
      comment: 'Très bon relationnel B2B et suivi CRM éprouvé.',
      actor: 'Nassim Benali',
      date: '2026-12-15 10:05',
    },
    documentsReceivedAt: '2026-11-23',
    history: [
      h('2026-12-16 09:30', 'Inès Mansouri', 'interview', 'Entretien confirmé par le candidat — 2026-12-22 à 10:00 (INT-901).'),
      h('2026-12-15 11:20', 'Inès Mansouri', 'shortlisted', 'Présélection remise au responsable et à l’évaluateur interne.'),
      h('2026-12-12 15:20', 'Inès Mansouri', 'shortlisted', 'Portefeuille PME, rétention 94 % — preuves professionnelles.'),
      h('2026-11-24 10:10', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-11-22 14:05', 'Inès Mansouri', 'received', 'Candidature reçue via Emploitic.'),
    ],
  }),
  baseCandidate({
    id: 'cand-251',
    recruitmentId: 'REC-2026-038',
    name: 'Salima Brahimi',
    email: emailFor('Salima Brahimi'),
    phone: '+213 662 44 18 02',
    city: 'Oran',
    experienceYears: 4,
    source: 'LinkedIn',
    matchScore: 84,
    stage: 'interview',
    appliedAt: '2026-11-24',
    cvSummary:
      'Chargée de comptes entreprises : déploiement HubSpot, suivi des contrats annuels et pilotage des indicateurs de renouvellement.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.ACADEMIC],
      ['Gestion des objections clients', 'Maîtrise des indicateurs CRM', 'Rigueur administrative'],
    ),
    shortlistJustification:
      'Déploiement HubSpot et suivi de contrats annuels : solide sur les indicateurs CRM.',
    responsableOpinion: {
      decision: 'favorable',
      comment: 'Solide sur le suivi CRM et la rigueur contractuelle.',
      actor: 'Nassim Benali',
      date: '2026-12-15 10:08',
    },
    documentsReceivedAt: '2026-11-25',
    history: [
      h('2026-12-16 10:05', 'Amel Khelifi', 'interview', 'Entretien planifié le 2026-12-23 à 09:30 (INT-902).'),
      h('2026-12-15 11:20', 'Inès Mansouri', 'shortlisted', 'Présélection remise au responsable et à l’évaluateur interne.'),
      h('2026-12-12 15:35', 'Inès Mansouri', 'shortlisted', 'Déploiement HubSpot et contrats annuels — preuves professionnelles.'),
      h('2026-11-25 09:25', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-11-24 11:40', 'Inès Mansouri', 'received', 'Candidature reçue via LinkedIn.'),
    ],
  }),
  baseCandidate({
    id: 'cand-252',
    recruitmentId: 'REC-2026-038',
    name: 'Souad Benali',
    email: emailFor('Souad Benali'),
    phone: '+213 771 45 20 36',
    city: 'Oran',
    experienceYears: 3,
    source: 'Emploitic',
    matchScore: 66,
    stage: 'rejected',
    appliedAt: '2026-11-25',
    cvSummary: '3 ans en relation client télécom, expérience CRM intermédiaire. Dossier incomplet après relances.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.ACADEMIC, EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.TRAINING],
      ['Gestion des objections clients', 'Maîtrise des indicateurs CRM', 'Rigueur administrative'],
    ),
    documents: docs([
      { name: 'Copie du diplôme', status: 'missing' },
      { name: 'Attestation de travail', status: 'missing' },
    ]),
    documentsRequestedAt: '2026-11-30 09:00',
    rejectionCode: 'documents_incomplete',
    rejectionReason: 'Dossier incomplet après deux relances (copie du diplôme et attestation de travail non fournies).',
    history: [
      h('2026-12-08 15:30', 'Inès Mansouri', 'rejected', 'Motif : dossier incomplet après deux relances.'),
      h('2026-11-30 09:00', 'Inès Mansouri', 'incomplete', 'Relance documents envoyée (diplôme, attestation de travail).'),
      h('2026-11-26 10:15', 'Inès Mansouri', 'review', 'Dossier en cours d’examen.'),
      h('2026-11-25 16:05', 'Inès Mansouri', 'received', 'Candidature reçue via Emploitic.'),
    ],
  }),
  baseCandidate({
    id: 'cand-253',
    recruitmentId: 'REC-2026-038',
    name: 'Nabil Kacem',
    email: emailFor('Nabil Kacem'),
    phone: '+213 557 80 13 64',
    city: 'Oran',
    experienceYears: 1,
    source: 'Site carrières Doxa',
    matchScore: 52,
    stage: 'rejected',
    appliedAt: '2026-11-26',
    cvSummary: '1 an en télévente B2C, découverte du CRM. Expérience B2B insuffisante.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.ACADEMIC, EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.MENTIONED],
      ['Gestion des objections clients', 'Maîtrise des indicateurs CRM', 'Rigueur administrative'],
    ),
    rejectionCode: 'experience_insufficient',
    rejectionReason: 'Expérience B2B insuffisante (1 an en télévente B2C) au regard des 3 ans requis.',
    documentsReceivedAt: '2026-11-26',
    history: [
      h('2026-12-01 11:15', 'Inès Mansouri', 'rejected', 'Motif : expérience B2B insuffisante (1 an en télévente B2C).'),
      h('2026-11-27 09:10', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-11-26 14:30', 'Inès Mansouri', 'received', 'Candidature reçue via le site carrières Doxa.'),
    ],
  }),

  /* ------------------------------- REC-2026-033 ------------------------------- */
  baseCandidate({
    id: 'cand-301',
    recruitmentId: 'REC-2026-033',
    name: 'Yasmine Taleb',
    email: emailFor('Yasmine Taleb'),
    phone: '+213 551 77 65 20',
    city: 'Alger',
    experienceYears: 6,
    source: 'LinkedIn',
    matchScore: 93,
    stage: 'finalist',
    appliedAt: '2026-10-28',
    cvSummary:
      'Product Manager B2B depuis 6 ans sur des plateformes SaaS RH et finance. Lancement de 3 produits majeurs, animation de squads pluridisciplinaires, suivi des métriques d’adoption.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.PRO],
      ['Discovery & cadrage produit', 'Analyse de métriques', 'Animation transversale'],
    ),
    shortlistJustification:
      '3 lancements produits B2B réussis et animation de squads UX/Tech : preuves professionnelles sur les 3 critères.',
    responsableOpinion: {
      decision: 'favorable',
      comment: 'Recommandée en #1 pour le poste.',
      actor: 'Nassim Benali',
      date: '2026-11-30 10:10',
    },
    documentsReceivedAt: '2026-10-29',
    history: [
      h('2026-12-09 10:00', 'Amel Khelifi', 'finalist', 'Évaluations complètes — finaliste transmise à la synthèse.'),
      h('2026-12-05 11:00', 'Amel Khelifi', 'interview', 'Entretien de cadrage produit réalisé (INT-910).'),
      h('2026-11-29 10:30', 'Inès Mansouri', 'shortlisted', 'Présélection remise au responsable et à l’évaluateur interne.'),
      h('2026-11-25 14:10', 'Inès Mansouri', 'shortlisted', '3 lancements produits B2B — preuves professionnelles.'),
      h('2026-10-30 09:15', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-10-28 15:40', 'Inès Mansouri', 'received', 'Candidature reçue via LinkedIn.'),
    ],
  }),
  baseCandidate({
    id: 'cand-302',
    recruitmentId: 'REC-2026-033',
    name: 'Adel Mansouri',
    email: emailFor('Adel Mansouri'),
    phone: '+213 771 02 98 11',
    city: 'Alger',
    experienceYears: 5,
    source: 'Site carrières Doxa',
    matchScore: 86,
    stage: 'finalist',
    appliedAt: '2026-10-29',
    cvSummary:
      'Product Owner sur des applications mobiles grand public, forte maîtrise des métriques et des tests A/B. Animation d’ateliers discovery en rôle secondaire.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.ACADEMIC],
      ['Discovery & cadrage produit', 'Analyse de métriques', 'Animation transversale'],
    ),
    shortlistJustification:
      'Excellente maîtrise des métriques et des tests A/B ; discovery produit solide mais animation transversale à confirmer.',
    responsableOpinion: {
      decision: 'reservations',
      comment: 'Bon profil analytique, moins orienté discovery produit.',
      actor: 'Nassim Benali',
      date: '2026-11-30 10:15',
    },
    documentsReceivedAt: '2026-10-30',
    history: [
      h('2026-12-09 10:05', 'Amel Khelifi', 'finalist', 'Évaluations complètes — finaliste transmise à la synthèse.'),
      h('2026-12-05 15:00', 'Amel Khelifi', 'interview', 'Entretien de cadrage produit réalisé (INT-911).'),
      h('2026-11-29 10:35', 'Inès Mansouri', 'shortlisted', 'Présélection remise au responsable et à l’évaluateur interne.'),
      h('2026-11-25 14:30', 'Inès Mansouri', 'shortlisted', 'Tests A/B et métriques — preuves professionnelles.'),
      h('2026-10-31 09:40', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-10-29 10:05', 'Inès Mansouri', 'received', 'Candidature reçue via le site carrières Doxa.'),
    ],
  }),
  baseCandidate({
    id: 'cand-303',
    recruitmentId: 'REC-2026-033',
    name: 'Meriem Djeddi',
    email: emailFor('Meriem Djeddi'),
    phone: '+213 552 38 71 09',
    city: 'Alger',
    experienceYears: 2,
    source: 'Emploitic',
    matchScore: 51,
    stage: 'rejected',
    appliedAt: '2026-10-30',
    cvSummary: '2 ans en marketing produit orienté communication, peu de discovery et pas de pilotage de backlog.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.ACADEMIC],
      ['Discovery & cadrage produit', 'Analyse de métriques', 'Animation transversale'],
    ),
    rejectionCode: 'role_mismatch',
    rejectionReason: 'Expérience de chef de produit insuffisante : profil orienté communication marketing.',
    documentsReceivedAt: '2026-10-30',
    history: [
      h('2026-11-20 16:20', 'Inès Mansouri', 'rejected', 'Motif : expérience de chef de produit insuffisante (communication marketing).'),
      h('2026-11-02 09:15', 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'),
      h('2026-10-30 11:35', 'Inès Mansouri', 'received', 'Candidature reçue via Emploitic.'),
    ],
  }),

  /* ------------------- REC-2026-030 (clôturé sans candidat) ------------------- */
  baseCandidate({
    id: 'cand-305',
    recruitmentId: 'REC-2026-030',
    name: 'Hakim Larbi',
    email: emailFor('Hakim Larbi'),
    phone: '+213 550 71 08 24',
    city: 'Alger',
    experienceYears: 4,
    source: 'LinkedIn',
    matchScore: 62,
    stage: 'not_selected',
    appliedAt: '2026-10-08',
    cvSummary: '4 ans en comptabilité générale, notions de paie externe. Aucune expérience de paie algérienne en production.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.ACADEMIC, EVIDENCE_TIERS.MENTIONED, EVIDENCE_TIERS.PRO],
      ['Droit social & paie', 'SIRH', 'Rigueur & confidentialité'],
    ),
    shortlistJustification: 'Connaissances comptables correctes mais pas de preuve sur la paie algérienne.',
    responsableOpinion: {
      decision: 'reservations',
      comment: 'Aucune preuve concrète sur la paie algérienne.',
      actor: 'Nassim Benali',
      date: '2026-10-24 10:00',
    },
    documentsReceivedAt: '2026-10-09',
    history: [
      h('2026-11-28 09:20', 'Samira Haddad', 'not_selected', 'Décision finale : aucun candidat retenu pour le poste.'),
      h('2026-10-24 10:00', 'Amel Khelifi', 'evaluated', 'Évaluation complétée — non retenu.'),
      h('2026-10-20 11:00', 'Inès Mansouri', 'shortlisted', 'Présélection remise.'),
      h('2026-10-09 09:00', 'Inès Mansouri', 'review', 'Dossier complet.'),
      h('2026-10-08 14:25', 'Inès Mansouri', 'received', 'Candidature reçue via LinkedIn.'),
    ],
  }),
  baseCandidate({
    id: 'cand-306',
    recruitmentId: 'REC-2026-030',
    name: 'Sonia Merabet',
    email: emailFor('Sonia Merabet'),
    phone: '+213 661 02 77 51',
    city: 'Blida',
    experienceYears: 3,
    source: 'Emploitic',
    matchScore: 58,
    stage: 'not_selected',
    appliedAt: '2026-10-09',
    cvSummary: '3 ans en assistance RH, paie en cabinet externe. Preuves insuffisantes sur les déclarations sociales.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.TRAINING, EVIDENCE_TIERS.ACADEMIC, EVIDENCE_TIERS.PRO],
      ['Droit social & paie', 'SIRH', 'Rigueur & confidentialité'],
    ),
    shortlistJustification: 'Expérience paie partielle, pas de preuves sur les déclarations sociales.',
    responsableOpinion: {
      decision: 'unfavorable',
      comment: 'Ne couvre pas les critères indispensables.',
      actor: 'Nassim Benali',
      date: '2026-10-24 10:05',
    },
    documentsReceivedAt: '2026-10-10',
    history: [
      h('2026-11-28 09:20', 'Samira Haddad', 'not_selected', 'Décision finale : aucun candidat retenu pour le poste.'),
      h('2026-10-24 10:05', 'Amel Khelifi', 'evaluated', 'Évaluation complétée — non retenue.'),
      h('2026-10-20 11:05', 'Inès Mansouri', 'shortlisted', 'Présélection remise.'),
      h('2026-10-10 09:10', 'Inès Mansouri', 'review', 'Dossier complet.'),
      h('2026-10-09 14:05', 'Inès Mansouri', 'received', 'Candidature reçue via Emploitic.'),
    ],
  }),

  /* ------------------- REC-2026-029 (pourvu, décision enregistrée) ------------------- */
  baseCandidate({
    id: 'cand-310',
    recruitmentId: 'REC-2026-029',
    name: 'Nadia Hamdi',
    email: emailFor('Nadia Hamdi'),
    phone: '+213 551 88 40 12',
    city: 'Alger',
    experienceYears: 4,
    source: 'Emploitic',
    matchScore: 91,
    stage: 'selected',
    appliedAt: '2026-10-10',
    cvSummary:
      '4 ans en comptabilité fournisseurs : contrôle et comptabilisation de 900 factures/mois, rapprochements et Excel avancé.',
    skillsEvidence: evidences(
      [EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.PRO, EVIDENCE_TIERS.PRO],
      ['Comptabilité générale', 'Contrôle des factures', 'Excel avancé'],
    ),
    shortlistJustification: 'Preuves professionnelles sur les 3 critères ; volume de factures et qualité de rapprochement démontrés.',
    responsableOpinion: {
      decision: 'favorable',
      comment: 'Profil complet, preuves chiffrées.',
      actor: 'Nassim Benali',
      date: '2026-10-24 09:30',
    },
    documentsReceivedAt: '2026-10-11',
    history: [
      h('2026-11-20 11:05', 'Samira Haddad', 'selected', 'Décision finale enregistrée : Nadia Hamdi retenue.'),
      h('2026-11-10 15:00', 'Inès Mansouri', 'finalist', 'Synthèse transmise à la DRH.'),
      h('2026-10-25 10:00', 'Amel Khelifi', 'evaluated', 'Évaluation complète — recommandation favorable.'),
      h('2026-10-22 09:20', 'Inès Mansouri', 'shortlisted', 'Présélection remise.'),
      h('2026-10-12 09:10', 'Inès Mansouri', 'review', 'Dossier complet.'),
      h('2026-10-10 13:45', 'Inès Mansouri', 'received', 'Candidature reçue via Emploitic.'),
    ],
  }),
];

/* --------------------- Candidatures générées pour REC-2026-040 --------------------- */
const GENERATED_NAMES = [
  'Amira Bensalem', 'Youssef Khelifi', 'Sara Mansour', 'Mehdi Aït Ahmed', 'Nour Belhadj',
  'Anis Bouzid', 'Imene Chergui', 'Rachid Taleb', 'Hafida Saadi', 'Omar Lounis',
  'Sabrina Aouadi', 'Fares Belaid', 'Katia Meddah', 'Sofiane Ghezal', 'Lynda Boukhalfa',
  'Reda Hamdi', 'Mounia Saidi', 'Idir Amrouche', 'Dounia Lahlou', 'Karim Sadaoui',
  'Asma Bencheikh', 'Younes Rahal', 'Chahrazed Ferhat', 'Samir Belkacem', 'Rania Guerroudj',
  'Nassim Kaci', 'Farida Bouzidi', 'Wassim Meziane', 'Siham Tounsi', 'Brahim Djellali',
  'Hana Benyahia', 'Zinedine Khelil', 'Meriem Ziani', 'Adel Mokdad', 'Souad Hachemi',
  'Tarek Belhadj', 'Lamia Chorfi', 'Mourad Seghir', 'Imane Bouchama', 'Djamel Ouali',
  'Rym Benali', 'Khaled Mebarki', 'Salim Zitouni', 'Amel Bensaid',
];

const SKILL_NAMES_BI = ['SQL & modélisation', 'Power BI / DataViz', 'Python (pandas)', 'Communication métier'];
const SOURCES = ['LinkedIn', 'Emploitic', 'Site carrières Doxa', 'Cooptation interne'];

function buildGeneratedCandidate(i) {
  const name = GENERATED_NAMES[i];
  const bucket = i % 9;
  let stage = 'review';
  if (bucket === 0 || bucket === 5) stage = 'incomplete';
  else if (bucket === 1 || bucket === 2 || bucket === 6) stage = 'rejected';
  else if (bucket === 3) stage = 'received';
  else if (i % 17 === 4) stage = 'withdrawn';

  const experienceYears = 1 + (i % 6);
  const matchScore = 52 + ((i * 7) % 40);
  const source = SOURCES[i % SOURCES.length];
  const appliedDay = 8 + (i % 12);
  const appliedAt = `2026-12-${String(appliedDay).padStart(2, '0')}`;
  const reviewDate = `2026-12-${String(Math.min(20, appliedDay + 1)).padStart(2, '0')} 10:${String(10 + (i % 40)).padStart(2, '0')}`;

  const evidenceLevels = SKILL_NAMES_BI.map((_, idx) => {
    let rank = (i + idx * 2) % 5;
    if (idx === 0 && i % 4 === 0) rank = 4; // quelques profils avec preuve pro SQL
    if (idx === 1 && i % 5 === 0) rank = 4;
    return EVIDENCE_BY_RANK[rank];
  });
  const skillsEvidence = SKILL_NAMES_BI.map((skill, idx) => ({ skill, level: evidenceLevels[idx] }));

  const cvSummary =
    `${experienceYears} an${experienceYears > 1 ? 's' : ''} d’expérience en analyse de données et reporting. ` +
    `Éléments déclarés : ${skillsEvidence
      .map((s) => `${s.skill} — ${s.level.toLowerCase()}`)
      .join(' ; ')}.`;

  let rejectionCode = '';
  let rejectionReason = '';
  if (stage === 'rejected') {
    rejectionCode = bucket === 1 || i % 2 === 0 ? 'must_have_missing' : 'experience_insufficient';
    rejectionReason =
      rejectionCode === 'must_have_missing'
        ? 'Compétence SQL non démontrée sur un projet professionnel (formation ou mention seulement).'
        : 'Expérience insuffisante en analyse de données en environnement de production.';
  }
  if (stage === 'withdrawn') {
    rejectionReason = 'Désistement du candidat (a accepté une autre offre).';
  }

  const history = [];
  if (stage === 'incomplete') {
    history.push(
      h(`2026-12-${String(Math.min(20, appliedDay + 3)).padStart(2, '0')} 09:30`, 'Inès Mansouri', 'incomplete', 'Relance documents envoyée (copie du diplôme et attestation de travail manquantes).'),
    );
  }
  if (stage === 'rejected') {
    history.push(
      h(`2026-12-${String(Math.min(20, appliedDay + 4)).padStart(2, '0')} 15:20`, 'Inès Mansouri', 'rejected', `Motif : ${rejectionReason}`),
    );
  }
  if (stage === 'withdrawn') {
    history.push(h(`2026-12-${String(Math.min(20, appliedDay + 3)).padStart(2, '0')} 11:45`, 'Inès Mansouri', 'withdrawn', rejectionReason));
  }
  if (stage !== 'received') {
    history.push(h(reviewDate, 'Inès Mansouri', 'review', 'Dossier complet — en cours d’examen.'));
  }
  history.push(h(`${appliedAt} 14:${String(10 + (i % 45)).padStart(2, '0')}`, 'Inès Mansouri', 'received', `Candidature reçue via ${source}.`));

  const candidateDocs =
    stage === 'incomplete'
      ? docs([
          { name: 'Copie du diplôme', status: 'missing' },
          { name: 'Attestation de travail', status: 'missing' },
        ])
      : completeDocs();

  return baseCandidate({
    id: `cand-${410 + i}`,
    recruitmentId: 'REC-2026-040',
    name,
    email: emailFor(name),
    phone: `+213 5${String(50 + (i % 9))} ${String(10 + (i % 80)).padStart(2, '0')} ${String(10 + ((i * 3) % 80)).padStart(2, '0')} ${String(10 + ((i * 7) % 80)).padStart(2, '0')}`,
    city: ['Oran', 'Oran', 'Alger', 'Sidi Bel Abbès', 'Tlemcen', 'Mostaganem'][i % 6],
    experienceYears,
    source,
    matchScore,
    stage,
    appliedAt,
    cvSummary,
    skillsEvidence,
    rejectionCode,
    rejectionReason,
    documents: candidateDocs,
    documentsRequestedAt: stage === 'incomplete' ? '2026-12-16 09:30' : null,
    documentsReceivedAt: stage === 'received' ? null : `${appliedAt} 16:00`,
    history,
  });
}

const generatedCandidates = GENERATED_NAMES.map((_, i) => buildGeneratedCandidate(i));

export const INITIAL_CANDIDATES = [...authoredCandidates, ...generatedCandidates];
