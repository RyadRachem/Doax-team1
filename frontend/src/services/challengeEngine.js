import { EVALUATOR_PROFILES } from '../data/seed/evaluations.js';
import { addDaysIso, todayIso } from './store.js';
import { findSlotConflicts } from './workflow/evaluations.js';
import { demo } from './agentApi.js';

export const SKILL_TIERS = {
  MUST_HAVE: "Indispensable à l'arrivée",
  NICE_TO_HAVE: 'Souhaitable',
  LEARNABLE: 'Apprenable',
};

export const EVIDENCE_TIER_RANK = {
  'Projet professionnel': 4,
  'Projet académique': 3,
  'Formation seule': 2,
  'Mentionné seulement': 1,
  'Aucune preuve': 0,
};

/**
 * Resilient wrapper for AI/async operations with timeout, rate-limit, and schema validation.
 */
export async function invokeAiWithResilience(fn, { timeoutMs = 4500, validate } = {}) {
  let timerId;
  try {
    const timeoutPromise = new Promise((_, reject) => {
      timerId = setTimeout(() => {
        const err = new Error('Délai dépassé lors de la sollicitation du service IA.');
        err.code = 'AI_TIMEOUT';
        reject(err);
      }, timeoutMs);
    });

    const result = await Promise.race([Promise.resolve().then(fn), timeoutPromise]);
    clearTimeout(timerId);

    if (validate && !validate(result)) {
      const err = new Error('Réponse IA invalide ou incomplète.');
      err.code = 'AI_INVALID_RESPONSE';
      throw err;
    }

    return { ok: true, data: result, error: null };
  } catch (err) {
    clearTimeout(timerId);
    const code = err?.code || (err?.status === 429 ? 'AI_RATE_LIMIT' : 'AI_UNAVAILABLE');
    return {
      ok: false,
      data: null,
      error: {
        code,
        message: err instanceof Error ? err.message : 'Service IA momentanément indisponible.',
      },
    };
  }
}

/* ============================================================================
 * SCENARIO 1 — Intelligent Job Request Assistant (RESPONSABLE)
 * ============================================================================ */

export function analyzeJobRequestDraft({ rawPrompt = '', answers = {} } = {}) {
  const text = `${rawPrompt} ${answers.missions || ''} ${answers.responsibilities || ''} ${answers.experience || ''} ${answers.skills || ''}`.trim();
  const lower = text.toLowerCase();

  const questions = [];
  if (!answers.missions?.trim() && text.length < 40) {
    questions.push({
      id: 'missions',
      label: 'Quelles seront les 2 ou 3 missions principales du poste au quotidien ?',
      placeholder: 'Ex: Piloter les reportings commerciaux, automatiser les tableaux de bord SQL/BI...',
    });
  }
  if (!answers.responsibilities?.trim() && text.length < 65) {
    questions.push({
      id: 'responsibilities',
      label: 'Quelles responsabilités clés ou livrables ce poste portera-t-il en autonomie ?',
      placeholder: 'Ex: Fiabiliser les données hebdomadaires, animer les revues avec la direction...',
    });
  }
  if (!answers.experience?.trim() && !/\d+\s*an/.test(lower)) {
    questions.push({
      id: 'experience',
      label: "Quel niveau d'expérience et d'autonomie est attendu dès l'arrivée ?",
      placeholder: 'Ex: 3 à 5 ans en environnement B2B ou production',
    });
  }
  if (!answers.skills?.trim() && text.length < 55) {
    questions.push({
      id: 'skills',
      label: 'Quelles compétences techniques ou métier sont indispensables dès le premier jour ?',
      placeholder: 'Ex: SQL, Power BI, gestion de la relation client...',
    });
  }

  let inferredTitle = 'Chargé de mission opérationnelle';
  let inferredDepartment = answers.department || 'Direction Commerciale';
  let classifiedSkills;

  if (lower.includes('data') || lower.includes('donnée') || lower.includes('sql') || lower.includes('bi') || lower.includes('analyste')) {
    inferredTitle = 'Analyste de données métier';
    classifiedSkills = [
      {
        name: 'SQL & modélisation de données',
        tier: 'must_have',
        level: SKILL_TIERS.MUST_HAVE,
        weight: 40,
        reason: 'Indispensable dès le premier jour pour extraire et fiabiliser les données de production.',
      },
      {
        name: 'Restitution Power BI / DataViz',
        tier: 'must_have',
        level: SKILL_TIERS.MUST_HAVE,
        weight: 30,
        reason: 'Requis immédiatement pour produire les tableaux de bord hebdomadaires.',
      },
      {
        name: 'Python (pandas)',
        tier: 'nice_to_have',
        level: SKILL_TIERS.NICE_TO_HAVE,
        weight: 15,
        reason: 'Accélère les analyses avancées mais peut être compensé par SQL au démarrage.',
      },
      {
        name: 'Connaissance du secteur & outils internes',
        tier: 'learnable',
        level: SKILL_TIERS.LEARNABLE,
        weight: 15,
        reason: "S'acquiert lors de l'intégration interne avec l'équipe.",
      },
    ];
  } else if (lower.includes('devops') || lower.includes('cloud') || lower.includes('infra') || lower.includes('docker')) {
    inferredTitle = 'Ingénieur DevOps Cloud';
    inferredDepartment = answers.department || 'Systèmes d’Information';
    classifiedSkills = [
      {
        name: 'Docker & Kubernetes',
        tier: 'must_have',
        level: SKILL_TIERS.MUST_HAVE,
        weight: 40,
        reason: 'Critique pour maintenir et déployer les services conteneurisés existants.',
      },
      {
        name: 'CI/CD & automatisation',
        tier: 'must_have',
        level: SKILL_TIERS.MUST_HAVE,
        weight: 30,
        reason: 'Nécessaire pour sécuriser les mises en production dès la prise de poste.',
      },
      {
        name: 'Terraform / IaC',
        tier: 'nice_to_have',
        level: SKILL_TIERS.NICE_TO_HAVE,
        weight: 15,
        reason: 'Apporte une forte valeur ajoutée mais peut être renforcé sur les premiers mois.',
      },
      {
        name: 'Architecture applicative Doxa',
        tier: 'learnable',
        level: SKILL_TIERS.LEARNABLE,
        weight: 15,
        reason: 'Spécifique à notre SI interne, transmis durant le parcours d’onboarding.',
      },
    ];
  } else {
    if (rawPrompt.trim().length >= 8 && rawPrompt.trim().length <= 60) {
      inferredTitle = rawPrompt.trim();
    }
    classifiedSkills = [
      {
        name: answers.skills?.split(',')[0]?.trim() || 'Maîtrise opérationnelle du cœur de métier',
        tier: 'must_have',
        level: SKILL_TIERS.MUST_HAVE,
        weight: 45,
        reason: "Socle indispensable à l'arrivée pour assurer la continuité de service.",
      },
      {
        name: 'Communication & coordination transverse',
        tier: 'nice_to_have',
        level: SKILL_TIERS.NICE_TO_HAVE,
        weight: 30,
        reason: 'Facilite la collaboration avec les équipes RH et métier.',
      },
      {
        name: 'Processus et outils internes Doxa',
        tier: 'learnable',
        level: SKILL_TIERS.LEARNABLE,
        weight: 25,
        reason: 'Compétence interne acquise par formation et compagnonnage.',
      },
    ];
  }

  const missionsText =
    answers.missions?.trim() ||
    `Piloter les activités liées au poste de ${inferredTitle}, structurer les livrables clés et contribuer aux objectifs trimestriels de la direction.`;
  const responsibilitiesText =
    answers.responsibilities?.trim() ||
    `Assurer la fiabilité des livrables, animer les points de suivi avec les parties prenantes et documenter les procédures.`;
  const experienceText = answers.experience?.trim() || '2 à 4 ans d’expérience opérationnelle souhaités.';
  const reasonType =
    lower.includes('départ') || lower.includes('remplac')
      ? 'departure'
      : lower.includes('projet') || lower.includes('nouveau')
        ? 'new_initiative'
        : lower.includes('création')
          ? 'new_post'
          : 'workload';
  const reasonDetail =
    reasonType === 'workload'
      ? "Hausse d'activité nécessitant un renfort opérationnel pour absorber la charge."
      : `Contexte identifié : ${rawPrompt.trim() || inferredTitle}.`;

  return {
    isVague: questions.length > 0,
    questions,
    draft: {
      title: inferredTitle,
      department: inferredDepartment,
      location: answers.location || 'Alger (Hydra)',
      contractType: answers.contractType || 'CDI',
      urgency: answers.urgency || 'Normale',
      headcount: Number(answers.headcount) || 1,
      reasonType,
      reasonDetail,
      missions: missionsText,
      responsibilities: responsibilitiesText,
      experience: experienceText,
      justification: `Missions : ${missionsText}\nResponsabilités : ${responsibilitiesText}\nExpérience attendue : ${experienceText}`,
      skills: classifiedSkills,
    },
  };
}

export function validateJobRequest({ title, justification, reasonType, reasonDetail, skills = [] }) {
  const errors = [];
  if (!title || !title.trim()) {
    errors.push("L'intitulé du poste est obligatoire.");
  }
  if (!justification || !justification.trim()) {
    errors.push('La justification / description du besoin est obligatoire.');
  }
  if (reasonType !== undefined && !reasonType) {
    errors.push('Le motif de la demande est obligatoire.');
  }
  if (reasonDetail !== undefined && !String(reasonDetail || '').trim()) {
    errors.push('Les précisions sur le motif sont obligatoires.');
  }
  const hasMustHave = skills.some(
    (s) => s.tier === 'must_have' || s.level === SKILL_TIERS.MUST_HAVE,
  );
  if (!hasMustHave) {
    errors.push("Au moins une compétence « Indispensable à l'arrivée » (Must-have) est requise.");
  }
  return { valid: errors.length === 0, errors };
}

/* ============================================================================
 * SCENARIO 2 — Evidence-Based CV Screening (RECRUTEUR)
 * ============================================================================ */

function extractPassageAndPage(candidate, skillName) {
  const summary = candidate.cvSummary || '';
  const sentences = summary.split(/(?<=[.;])\s+/).filter(Boolean);
  const tokens = skillName
    .toLowerCase()
    .split(/[^a-zàâçéèêëîïôûùüÿñæœ0-9]+/i)
    .filter((t) => t.length >= 2);

  const matchedSentence =
    sentences.find((s) => tokens.some((t) => s.toLowerCase().includes(t))) || sentences[0] || summary;

  return {
    passage: matchedSentence || 'Aucun passage explicite trouvé dans le CV.',
    pageRef: matchedSentence ? 'Page 1 · Expérience & Projets' : 'Non localisé',
  };
}

function resolveReqSkillLevel(reqSkill) {
  if (reqSkill?.level) return reqSkill.level;
  if (reqSkill?.tier === 'must_have') return SKILL_TIERS.MUST_HAVE;
  if (reqSkill?.tier === 'learnable') return SKILL_TIERS.LEARNABLE;
  return SKILL_TIERS.NICE_TO_HAVE;
}

export function screenCandidatesByQuery({ query = '', candidates = [], recruitments = [] }) {
  const q = query.trim().toLowerCase();
  const queryTokens = q
    .split(/[^a-zàâçéèêëîïôûùüÿñæœ0-9]+/i)
    .filter((t) => t.length >= 2);

  const analyzed = candidates.map((cand) => {
    const rec = recruitments.find((r) => r.id === cand.recruitmentId);
    const requiredSkills = rec?.skills || [];

    const criteria = requiredSkills.map((reqSkill) => {
      const ev = (cand.skillsEvidence || []).find(
        (item) => item.skill.toLowerCase() === reqSkill.name.toLowerCase(),
      );
      const level = ev?.level || 'Aucune preuve';
      const requiredLevel = resolveReqSkillLevel(reqSkill);
      // Live mode: only the backend's own quotation and page, never a sentence picked from the summary.
      const quoted = (cand.evidence || []).find((e) => sameLabel(e.skill, reqSkill.name) && e.quote);
      const { passage, pageRef } =
        level === 'Aucune preuve'
          ? { passage: 'Aucune preuve détectée dans le CV pour ce critère.', pageRef: '—' }
          : quoted
            ? { passage: quoted.quote, pageRef: quoted.page ? `Page ${quoted.page}` : 'Page non précisée' }
            : demo
              ? extractPassageAndPage(cand, reqSkill.name)
              : { passage: 'Niveau issu de l’import du CV, sans passage cité.', pageRef: 'Non localisé' };

      return {
        skill: reqSkill.name,
        requiredLevel,
        evidenceLevel: level,
        rank: EVIDENCE_TIER_RANK[level] ?? 0,
        passage,
        pageRef,
      };
    });

    const verifiedScore = criteria.reduce((acc, c) => acc + c.rank, 0);
    const missingMustHaves = criteria.filter(
      (c) => c.requiredLevel === SKILL_TIERS.MUST_HAVE && c.rank <= 1,
    );
    const strongMatches = criteria.filter((c) => c.rank >= 3).map((c) => c.skill);

    const matchesQuery =
      queryTokens.length === 0 ||
      queryTokens.some(
        (tok) =>
          cand.name.toLowerCase().includes(tok) ||
          cand.city.toLowerCase().includes(tok) ||
          (cand.cvSummary || '').toLowerCase().includes(tok) ||
          criteria.some((c) => c.skill.toLowerCase().includes(tok) && c.rank >= 2),
      );

    const matchExplanation =
      strongMatches.length > 0
        ? `Preuves pratiques vérifiées sur : ${strongMatches.join(', ')}.`
        : 'Aucune preuve pratique (projet pro/académique) sur les critères demandés.';

    return {
      candidate: cand,
      recruitment: rec,
      criteria,
      verifiedScore,
      missingMustHaves,
      matchesQuery,
      matchExplanation,
    };
  });

  return analyzed
    .filter((item) => item.matchesQuery)
    .sort((a, b) => {
      if (a.missingMustHaves.length !== b.missingMustHaves.length) {
        return a.missingMustHaves.length - b.missingMustHaves.length;
      }
      return b.verifiedScore - a.verifiedScore;
    });
}

export function answerCandidateGapQuestion({ candidate, recruitment, question = '' }) {
  if (!candidate) {
    return 'Sélectionnez un candidat pour analyser les preuves et les écarts.';
  }
  const required = recruitment?.skills || [];
  const gaps = required
    .map((reqSkill) => {
      const ev = (candidate.skillsEvidence || []).find(
        (e) => e.skill.toLowerCase() === reqSkill.name.toLowerCase(),
      );
      const level = ev?.level || 'Aucune preuve';
      return {
        skill: reqSkill.name,
        requiredLevel: resolveReqSkillLevel(reqSkill),
        level,
      };
    })
    .filter((g) => (EVIDENCE_TIER_RANK[g.level] ?? 0) <= 1);

  const lines = [
    `Analyse factuelle pour ${candidate.name} (${candidate.recruitmentId}) :`,
  ];

  if (candidate.stage === 'rejected' && candidate.rejectionReason) {
    lines.push(`• Statut actuel : Écarté — Motif enregistré : « ${candidate.rejectionReason} ».`);
  } else {
    lines.push(`• Statut actuel : ${candidate.stage}.`);
  }

  if (gaps.length === 0) {
    lines.push('• Aucune lacune majeure : tous les critères requis disposent au minimum d’une formation ou d’un projet.');
  } else {
    lines.push('• Critères sans preuve pratique suffisante :');
    for (const g of gaps) {
      lines.push(`  - ${g.skill} (${g.requiredLevel}) : niveau détecté « ${g.level} ».`);
    }
  }

  if (question.trim()) {
    lines.push(`• Question traitée : « ${question.trim()} »`);
  }

  return lines.join('\n');
}

/* ============================================================================
 * SCENARIO 3 — Intelligent Interview Rescheduling (EVALUATEUR_INTERNE)
 * ============================================================================ */

function isSlotFreeForEvaluator({
  evaluatorName,
  date,
  time,
  durationMinutes = 60,
  candidateId = null,
  ignoreInterviewId,
}) {
  try {
    const conflicts = findSlotConflicts({
      date,
      time,
      durationMinutes,
      evaluators: [evaluatorName],
      candidateId,
      excludeInterviewId: ignoreInterviewId,
    });
    return conflicts.length === 0;
  } catch {
    return false;
  }
}

function evaluatorSkillScore(evaluatorName, requiredSkills = []) {
  if (!requiredSkills || requiredSkills.length === 0) return 1;
  const profile = EVALUATOR_PROFILES.find((p) => p.name === evaluatorName);
  if (!profile) return 0;
  return requiredSkills.filter((s) => profile.skills.includes(s)).length;
}

export function proposeRescheduleOptions({
  interview,
  interviews = [],
  availabilities = [],
  users = [],
}) {
  if (!interview) return [];
  void interviews;
  void availabilities;

  const duration = Number(interview.durationMinutes) || 60;
  const requiredSkills = interview.assignedSkills || [];

  const options = [];

  // 1. Substitute evaluator at the same date & time (matching skills & no conflicts)
  const evaluatorPool = users
    .filter(
      (u) =>
        u.role === 'evaluateur_operationnel' &&
        !interview.evaluators.includes(u.name),
    )
    .map((u) => ({
      user: u,
      skillScore: evaluatorSkillScore(u.name, requiredSkills),
    }))
    .filter((entry) => entry.skillScore > 0 || requiredSkills.length === 0)
    .sort((a, b) => b.skillScore - a.skillScore);

  const substituteEntry = evaluatorPool.find((entry) =>
    isSlotFreeForEvaluator({
      evaluatorName: entry.user.name,
      date: interview.date,
      time: interview.time,
      durationMinutes: duration,
      candidateId: interview.candidateId,
      ignoreInterviewId: interview.id,
    }),
  );

  if (substituteEntry) {
    const freeExisting = interview.evaluators.filter((e) =>
      isSlotFreeForEvaluator({
        evaluatorName: e,
        date: interview.date,
        time: interview.time,
        durationMinutes: duration,
        candidateId: interview.candidateId,
        ignoreInterviewId: interview.id,
      }),
    );
    const nextEvaluators = [...freeExisting, substituteEntry.user.name];
    options.push({
      id: `opt-sub-${interview.id}`,
      priority: 1,
      strategy: 'replace_evaluator',
      title: `Option 1 · Évaluateur remplaçant au même créneau (${substituteEntry.user.name})`,
      description: `Conserve le créneau du ${interview.date} à ${interview.time} (${duration} min) — ${substituteEntry.skillScore}/${requiredSkills.length || 1} compétence(s) couverte(s), sans déplacer le candidat.`,
      before: {
        date: interview.date,
        time: interview.time,
        evaluators: [...interview.evaluators],
      },
      after: {
        date: interview.date,
        time: interview.time,
        evaluators: nextEvaluators,
      },
    });
  }

  // 2. Nearby available time slot with existing evaluators (checking duration & conflicts)
  const baseDate = interview.date >= todayIso() ? interview.date : todayIso();
  const candidateDates = [1, 2, 3, 4, 5, 6].map((d) => addDaysIso(baseDate, d));
  const candidateTimes = ['09:30', '11:00', '14:30', '16:00'];
  let foundSlot = null;

  for (const d of candidateDates) {
    for (const t of candidateTimes) {
      if (d === interview.date && t === interview.time) continue;
      try {
        const slotConflicts = findSlotConflicts({
          date: d,
          time: t,
          durationMinutes: duration,
          evaluators: interview.evaluators,
          candidateId: interview.candidateId,
          excludeInterviewId: interview.id,
        });
        if (slotConflicts.length === 0) {
          foundSlot = { date: d, time: t };
          break;
        }
      } catch {
        // skip invalid slot
      }
    }
    if (foundSlot) break;
  }

  if (foundSlot) {
    options.push({
      id: `opt-slot-${interview.id}`,
      priority: 2,
      strategy: 'move',
      title: `Option 2 · Créneau proche disponible (${foundSlot.date} à ${foundSlot.time})`,
      description: `Tous les évaluateurs initiaux et le candidat sont libres sur ce créneau (${duration} min).`,
      before: {
        date: interview.date,
        time: interview.time,
        evaluators: [...interview.evaluators],
      },
      after: {
        date: foundSlot.date,
        time: foundSlot.time,
        evaluators: [...interview.evaluators],
      },
    });
  }

  // 3. Request alternative availability from the candidate (limited-access RSVP link)
  const rsvpToken = interview.rsvpToken || `RSVP-${interview.id}-${Date.now().toString(36).slice(-4)}`;
  options.push({
    id: `opt-cand-${interview.id}`,
    priority: 3,
    strategy: 'ask_candidate',
    title: 'Option 3 · Solliciter de nouvelles disponibilités au candidat',
    description:
      `Libère l’ancien créneau et envoie un lien sécurisé à accès limité (/rsvp/${rsvpToken}) sans création de compte candidat.`,
    before: {
      date: interview.date,
      time: interview.time,
      evaluators: [...interview.evaluators],
    },
    after: {
      date: interview.date,
      time: interview.time,
      evaluators: [...interview.evaluators],
      candidateReply: 'change_requested',
      rsvpToken,
    },
  });

  return options;
}

/* ============================================================================
 * SCENARIO 4 — HR Decision Comparison Assistant (DRH)
 * ============================================================================ */

// Case-insensitive label match that tolerates missing labels (live data can omit one).
const sameLabel = (a, b) => Boolean(a) && Boolean(b) && String(a).toLowerCase() === String(b).toLowerCase();

export function buildDecisionComparison({ recruitment, candidates = [], evaluations = [] }) {
  if (!recruitment) return null;

  const recCandidates = candidates.filter((c) => c.recruitmentId === recruitment.id);
  const recEvaluations = evaluations.filter((e) => e.recruitmentId === recruitment.id);

  const versionMismatches = recEvaluations.filter(
    (ev) => ev.gridVersion && ev.gridVersion !== recruitment.gridVersion,
  );

  const missingSubmissions = recEvaluations.filter((ev) => ev.status !== 'submitted');

  const matrix = (recruitment.skills || []).map((skill) => {
    const byCandidate = recCandidates.map((cand) => {
      const candEvals = recEvaluations.filter((ev) => ev.candidateId === cand.id);
      const criterionScores = candEvals
        .map((ev) => {
          const crit = (ev.criteria || []).find(
            (c) => sameLabel(c.name, skill.name),
          );
          return crit
            ? {
                evaluatorName: ev.evaluatorName,
                score: crit.score,
                comment: crit.observation || crit.comment || '',
                evidence: crit.evidence || '',
                status: ev.status,
                gridVersion: ev.gridVersion,
              }
            : null;
        })
        .filter(Boolean);

      const evMatch = (cand.skillsEvidence || []).find(
        (se) => sameLabel(se.skill, skill.name),
      );

      return {
        candidateId: cand.id,
        candidateName: cand.name,
        responsableOpinion: cand.responsableOpinion || null,
        evidenceLevel: evMatch?.level || 'Aucune preuve',
        evaluations: criterionScores,
      };
    });

    return {
      skillName: skill.name,
      level: resolveReqSkillLevel(skill),
      weight: skill.weight,
      byCandidate,
    };
  });

  const unsupportedConclusions = [];
  const coverageGaps = [];

  for (const cand of recCandidates) {
    const candEvals = recEvaluations.filter((ev) => ev.candidateId === cand.id && ev.status === 'submitted');
    if (cand.responsableOpinion && candEvals.length === 0) {
      unsupportedConclusions.push(
        `Avis manager (« ${cand.responsableOpinion.decision} ») pour ${cand.name} sans aucune fiche d'évaluation soumise et verrouillée.`,
      );
    }
    const missingMustHave = (recruitment.skills || []).filter((sk) => {
      if (resolveReqSkillLevel(sk) !== SKILL_TIERS.MUST_HAVE) return false;
      const ev = (cand.skillsEvidence || []).find(
        (se) => sameLabel(se.skill, sk.name),
      );
      return !ev || (EVIDENCE_TIER_RANK[ev.level] ?? 0) <= 1;
    });
    if (missingMustHave.length > 0) {
      coverageGaps.push(
        `${cand.name} présente une lacune de preuve sur : ${missingMustHave.map((m) => m.name).join(', ')}.`,
      );
    }
  }

  const verificationPoints = [
    ...(versionMismatches.length > 0
      ? [`Vérifier ${versionMismatches.length} fiche(s) évaluée(s) sur une ancienne version de grille (${versionMismatches.map((v) => v.gridVersion).join(', ')} vs ${recruitment.gridVersion}).`]
      : []),
    ...(missingSubmissions.length > 0
      ? [`Compléter ou relancer ${missingSubmissions.length} fiche(s) d'évaluation non encore soumise(s).`]
      : []),
    ...unsupportedConclusions,
    ...coverageGaps,
  ];

  const suggestedQuestions = [
    'Pouvez-vous détailler un cas concret en production illustrant le critère le moins documenté ?',
    'Quelles conditions d’intégration seraient nécessaires si le candidat est retenu malgré une compétence à renforcer ?',
  ];

  return {
    candidates: recCandidates,
    matrix,
    versionMismatches,
    missingSubmissions,
    unsupportedConclusions,
    coverageGaps,
    verificationPoints,
    suggestedQuestions,
  };
}
