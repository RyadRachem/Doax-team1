import {
  EVIDENCE_TIERS,
  EVIDENCE_RANK,
  EVALUATION_STATUSES,
  INTERVIEW_STATUSES,
  REQUEST_REASONS,
  SKILL_TIERS,
  APPLICATION_STAGES,
  RECRUITMENT_STATUSES,
} from '../../config/workflow.js';
import { EVALUATOR_PROFILES } from '../../data/mockRecruitmentData.js';

/* -------------------------------------------------------------------------- */
/* Utilitaires texte                                                           */
/* -------------------------------------------------------------------------- */

export function createMessageId(prefix = 'msg') {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

export function normalizeText(value) {
  return String(value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[’‘]/g, "'")
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim();
}

export function assistantMessage(text) {
  return { id: createMessageId('ast'), type: 'assistant', text };
}

export function candidateCard(candidate) {
  return { id: createMessageId('cand'), type: 'candidate-card', candidate };
}

export function confirmationCard(action) {
  return { id: createMessageId('conf'), type: 'confirmation-card', action };
}

export function includesAny(text, keywords) {
  return keywords.some((k) => text.includes(k));
}

/* -------------------------------------------------------------------------- */
/* Preuves & compétences                                                       */
/* -------------------------------------------------------------------------- */

export function evidenceRank(level) {
  return EVIDENCE_RANK[level] ?? 0;
}

export function evidenceForSkill(cand, skillName) {
  const entry = (cand.skillsEvidence || []).find((e) => e.skill === skillName);
  return entry?.level || EVIDENCE_TIERS.NONE;
}

/** Retourne les compétences de la version courante de la grille. */
export function gridSkillsOf(rec) {
  if (!rec) return [];
  const version = (rec.gridVersions || []).find((g) => g.version === rec.gridVersion);
  return version?.skills ?? rec.skills ?? [];
}

export function stageLabel(stage) {
  return APPLICATION_STAGES[stage]?.label ?? stage;
}

export function recruitmentStatusLabel(status) {
  return RECRUITMENT_STATUSES[status]?.label ?? status;
}

export function evaluationStatusLabel(status) {
  return EVALUATION_STATUSES[status]?.label ?? status;
}

export function interviewStatusLabel(status) {
  return INTERVIEW_STATUSES[status]?.label ?? status;
}

export function requestReasonLabel(reasonType) {
  return REQUEST_REASONS[reasonType]?.label ?? reasonType;
}

export function tierLabel(tier) {
  return SKILL_TIERS[tier] ?? tier;
}

export function evidenceTone(evidence) {
  switch (evidence) {
    case EVIDENCE_TIERS.PRO:
      return 'rc-evidence--pro';
    case EVIDENCE_TIERS.ACADEMIC:
      return 'rc-evidence--academic';
    case EVIDENCE_TIERS.TRAINING:
      return 'rc-evidence--training';
    case EVIDENCE_TIERS.MENTIONED:
      return 'rc-evidence--mentioned';
    default:
      return 'rc-evidence--none';
  }
}

const STOPWORDS = new Set([
  'les', 'des', 'de', 'du', 'la', 'le', 'un', 'une', 'et', 'ou', 'pour', 'avec', 'dans',
  'sur', 'aux', 'au', 'en', 'est', 'ce', 'cette', 'qui', 'que', 'quoi', 'plus', 'par',
  'pas', 'non', 'senior', 'junior', 'cv', 'cvs', 'poste', 'profil', 'profils', 'candidat',
  'candidats', 'candidature', 'candidatures', 'offre', 'emploi', 'mission', 'missions',
  'comme', 'leur', 'leurs', 'nous', 'vous', 'je', 'me', 'mon', 'ma', 'mes', 'son', 'sa',
  'ses', 'tous', 'toutes', 'tout', 'toute', 'tres', 'bien', 'bon', 'bonne', 'afin', 'dont',
  'sans', 'avoir', 'etre', 'faire', 'faut', 'peux', 'peut', 'pourquoi', 'quel', 'quelle',
  'quels', 'quelles', 'comment', 'combien', 'quand', 'the', 'and', 'for', 'with',
]);

export function tokenize(value) {
  return normalizeText(value)
    .split(/[^a-z0-9]+/)
    .filter((token) => token.length >= 2 && !STOPWORDS.has(token) && !/^\d+$/.test(token));
}

export function skillTokens(skillName) {
  const full = normalizeText(skillName);
  const tokens = tokenize(skillName);
  return { full, tokens };
}

/** Extrait de la requête les compétences (parmi un vocabulaire donné) mentionnées par l'utilisateur. */
export function extractRequestedSkills(prompt, vocabulary) {
  const p = normalizeText(prompt);
  const pTokens = new Set(tokenize(prompt));
  const found = [];
  vocabulary.forEach((skillName) => {
    const { full, tokens } = skillTokens(skillName);
    const exact = p.includes(full);
    const tokenHit = tokens.length > 0 && tokens.some((t) => pTokens.has(t));
    if (exact || tokenHit) found.push(skillName);
  });
  return found;
}

/** Sépare un résumé CV en phrases. */
export function splitSentences(text) {
  return String(text || '')
    .split(/(?<=[.!?])\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

/** Choisit la phrase du CV la plus pertinente pour les compétences demandées. */
export function bestExcerpt(cvSummary, skills) {
  const sentences = splitSentences(cvSummary);
  if (sentences.length === 0) return { excerpt: '', keywords: [] };
  const keywords = [...new Set(skills.flatMap((s) => tokenize(s)))];
  let best = sentences[0];
  let bestHits = [];
  sentences.forEach((sentence) => {
    const sNorm = normalizeText(sentence);
    const sTokens = tokenize(sentence);
    const hits = keywords.filter((k) => sNorm.includes(k) || sTokens.includes(k));
    if (hits.length > bestHits.length) {
      best = sentence;
      bestHits = hits;
    }
  });
  return { excerpt: best, keywords: bestHits.length ? bestHits : keywords.slice(0, 2) };
}

/** Découpe un extrait en segments surlignés / normaux (surlignage des preuves). */
export function highlightSegments(text, keywords = []) {
  if (!text) return [];
  if (!keywords || keywords.length === 0) return [{ text, hit: false }];
  const escaped = keywords
    .filter(Boolean)
    .sort((a, b) => b.length - a.length)
    .map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  if (escaped.length === 0) return [{ text, hit: false }];
  const regex = new RegExp(`(${escaped.join('|')})`, 'gi');
  const parts = String(text).split(regex);
  return parts
    .filter((part) => part !== '')
    .map((part) => ({ text: part, hit: keywords.some((k) => k.toLowerCase() === part.toLowerCase()) }));
}

/* -------------------------------------------------------------------------- */
/* Recherche CV intelligente (I3) — preuves par compétence + extrait surligné  */
/* -------------------------------------------------------------------------- */

const ACTIVE_SEARCH_STAGES = ['received', 'incomplete', 'review', 'shortlisted', 'interview', 'evaluated', 'finalist'];

export function isSourcingRecruitment(rec) {
  return rec.status === 'progress' && rec.currentStep >= 5 && rec.currentStep <= 8;
}

export function getSourcingVocabulary(snapshot) {
  const names = new Set();
  snapshot.recruitments.filter(isSourcingRecruitment).forEach((rec) => {
    gridSkillsOf(rec).forEach((s) => names.add(s.name));
  });
  return [...names];
}

export function matchLabelFor(score) {
  if (score >= 80) return 'Forte adéquation';
  if (score >= 60) return 'Adéquation solide';
  if (score >= 40) return 'Adéquation partielle';
  return 'Preuves faibles';
}

/**
 * Recherche les candidatures dont les preuves (CV analysé) correspondent aux compétences demandées.
 * Chaque preuve est classée : Projet professionnel > Projet académique > Formation seule > Mentionné seulement > Aucune preuve.
 */
export function searchCandidatesBySkills(snapshot, requestedSkills, { recruitmentId = null, limit = 4 } = {}) {
  const skills = requestedSkills.filter(Boolean);
  if (skills.length === 0) return [];
  const results = [];
  snapshot.candidates.forEach((cand) => {
    if (!ACTIVE_SEARCH_STAGES.includes(cand.stage)) return;
    const rec = snapshot.recruitments.find((r) => r.id === cand.recruitmentId);
    if (!rec || !isSourcingRecruitment(rec)) return;
    if (recruitmentId && rec.id !== recruitmentId) return;
    const criteria = skills.map((skillName) => ({
      label: skillName,
      evidence: evidenceForSkill(cand, skillName),
    }));
    const totalRank = criteria.reduce((sum, c) => sum + evidenceRank(c.evidence), 0);
    const maxRank = skills.length * 4;
    const evidenceScore = Math.round((totalRank / maxRank) * 100);
    if (totalRank === 0) return;
    const matchScore = evidenceScore;
    const { excerpt, keywords } = bestExcerpt(cand.cvSummary, skills);
    results.push({
      id: cand.id,
      recruitmentId: rec.id,
      recruitmentTitle: rec.title,
      name: cand.name,
      role: rec.title,
      stage: cand.stage,
      matchScore,
      matchLabel: `${matchLabelFor(matchScore)} · ${matchScore} %`,
      criteria,
      excerpt,
      keywords,
      cvSummary: cand.cvSummary,
      experienceYears: cand.experienceYears,
      city: cand.city,
      source: cand.source,
      appliedAt: cand.appliedAt,
      documents: cand.documents || [],
      shortlistJustification: cand.shortlistJustification || '',
      canShortlist:
        ['received', 'review'].includes(cand.stage) && rec.currentStep <= 6 && rec.status === 'progress',
    });
  });
  results.sort((a, b) => b.matchScore - a.matchScore || a.name.localeCompare(b.name));
  return results.slice(0, limit);
}

/* -------------------------------------------------------------------------- */
/* Questions d'entretien par compétence (préparation évaluateur opérationnel)  */
/* -------------------------------------------------------------------------- */

const QUESTION_BANK = [
  {
    match: ['sql', 'modelis', 'donnees', 'data'],
    questions: [
      "Décrivez une requête SQL complexe écrite en production : jointures, agrégats, fenêtrage. Quelles difficultés avez-vous rencontrées ?",
      "Comment avez-vous fiabilisé ou audité la qualité de vos données (contrôles, modélisation en étoile, documentation) ?",
    ],
    look: 'Une réalisation concrète en production, pas seulement un cours.',
  },
  {
    match: ['power', 'bi', 'dataviz', 'dashboard', 'tableau'],
    questions: [
      "Présentez un tableau de bord Power BI que vous avez conçu : quelles mesures, pour quel public, quel impact mesurable ?",
      "Comment modélisez-vous les relations entre tables et optimisez-vous les performances d’un rapport ?",
    ],
    look: 'Un livrable réel, des choix de visualisation justifiés.',
  },
  {
    match: ['python', 'pandas'],
    questions: [
      "Sur quel projet avez-vous utilisé Python / pandas pour préparer ou analyser des données ?",
      "Comment structurez-vous une analyse reproductible (notebook, tests, versioning) ?",
    ],
    look: 'Une mise en pratique réelle, même académique, avec des données concrètes.',
  },
  {
    match: ['communication', 'relation', 'client'],
    questions: [
      "Comment avez-vous présenté une analyse ou défendu une position face à un public métier non technique ?",
      "Racontez une situation où vous avez dû convaincre un interlocuteur réticent.",
    ],
    look: 'La clarté du récit, l’écoute et l’adaptation au public.',
  },
  {
    match: ['objection', 'negociation', 'client'],
    questions: [
      "Racontez une négociation difficile avec un client : comment avez-vous traité l’objection ?",
      "Comment suivez-vous vos relances et vos engagements clients ?",
    ],
    look: 'Une méthode structurée et un résultat chiffré.',
  },
  {
    match: ['crm', 'indicateur', 'pilotage'],
    questions: [
      "Quels indicateurs CRM suivez-vous en priorité et comment les exploitez-vous au quotidien ?",
      "Comment détectez-vous un risque de perte d’un client à partir de vos indicateurs ?",
    ],
    look: 'La maîtrise concrète des indicateurs et leur usage décisionnel.',
  },
  {
    match: ['rigueur', 'administratif', 'conformite', 'contrat'],
    questions: [
      "Comment organisez-vous le suivi de dossiers contractuels sous délai contraint ?",
      "Donnez un exemple de contrôle qui vous a permis d’éviter une erreur administrative.",
    ],
    look: 'Des procédures précises et un exemple vécu.',
  },
  {
    match: ['discovery', 'cadrage', 'produit'],
    questions: [
      "Comment menez-vous une phase de discovery produit avec des utilisateurs ?",
      "Comment priorisez-vous un backlog face à des demandes contradictoires ?",
    ],
    look: 'Une démarche utilisateur structurée et des arbitrages argumentés.',
  },
  {
    match: ['metrique', 'analyse', 'kpi'],
    questions: [
      "Comment définissez-vous et suivez-vous une métrique produit ?",
      "Racontez un cas où une analyse de métriques a modifié une décision produit.",
    ],
    look: 'La rigueur du raisonnement et le lien entre mesure et décision.',
  },
  {
    match: ['animation', 'transverse', 'equipe'],
    questions: [
      "Comment animez-vous une équipe transverse sans lien hiérarchique ?",
      "Comment gérez-vous un désaccord entre parties prenantes en réunion ?",
    ],
    look: 'Des exemples concrets d’animation et de gestion de conflit.',
  },
];

export function buildSkillQuestions(skillName) {
  const norm = normalizeText(skillName);
  const matched = QUESTION_BANK.find((entry) => entry.match.some((m) => norm.includes(m)));
  if (matched) return { questions: matched.questions, look: matched.look };
  return {
    questions: [
      `${skillName} : décrivez un projet concret où vous avez mobilisé cette compétence et votre contribution exacte.`,
      `${skillName} : comment évalueriez-vous votre niveau de maîtrise et quelles preuves pouvez-vous en donner ?`,
    ],
    look: 'Des preuves concrètes (projet, résultat) et une auto-évaluation lucide.',
  };
}

export function evaluatorProfile(name) {
  return EVALUATOR_PROFILES.find((p) => p.name === name) ?? null;
}
