import {
  REQUEST_REASONS,
  SKILL_TIER_OPTIONS,
  WORKFLOW_STEPS,
  getStepMeta,
} from '../../config/workflow.js';
import {
  assistantMessage,
  confirmationCard,
  normalizeText,
  includesAny,
  recruitmentStatusLabel,
} from './core.js';

/* -------------------------------------------------------------------------- */
/* Brouillon de demande de recrutement (MG1) — l'IA propose, l'humain confirme */
/* -------------------------------------------------------------------------- */

const SKILLS_DATA_ANALYST = [
  { name: 'SQL & modélisation', tier: 'must_have', weight: 40 },
  { name: 'Power BI / DataViz', tier: 'must_have', weight: 35 },
  { name: 'Python (pandas)', tier: 'nice_to_have', weight: 15 },
  { name: 'Communication métier', tier: 'learnable', weight: 10 },
];

const SKILLS_FULLSTACK = [
  { name: 'React & TypeScript', tier: 'must_have', weight: 40 },
  { name: 'Node.js / API REST', tier: 'must_have', weight: 35 },
  { name: 'Tests automatisés', tier: 'nice_to_have', weight: 15 },
  { name: 'Communication métier', tier: 'learnable', weight: 10 },
];

export function buildRequestDraft(prompt) {
  const p = normalizeText(prompt);
  const urgency = /urgent|critique|immediat/.test(p) ? 'Haute' : 'Normale';
  if (p.includes('developp') || p.includes('fullstack') || p.includes('full-stack') || p.includes('react')) {
    return {
      title: 'Développeur full-stack React / Node',
      department: 'Direction Produit & Technologie',
      location: 'Alger (Hydra)',
      contractType: 'CDI',
      urgency,
      headcount: 1,
      reasonType: 'new_initiative',
      reasonDetail:
        'Nouveau module client de suivi des dossiers (livraison prévue au T2 2027) — rattachement à la Direction Produit & Technologie.',
      justification:
        'Renforcer l’équipe produit pour livrer le nouveau portail client et sécuriser la qualité des développements React / Node.',
      skills: SKILLS_FULLSTACK,
    };
  }
  if (p.includes('charge') || p.includes('volume') || p.includes('croissance') || p.includes('hausse')) {
    return {
      title: 'Analyste de données junior',
      department: 'Direction Commerciale',
      location: 'Alger (Hydra)',
      contractType: 'CDI',
      urgency,
      headcount: 1,
      reasonType: 'workload',
      reasonDetail:
        'Hausse de +25 % du volume de dossiers clients au T4 (reportings hebdomadaires traités manuellement).',
      justification:
        'Renforcer le pilotage commercial B2B et absorber la hausse d’activité grâce à des tableaux de bord fiabilisés.',
      skills: SKILLS_DATA_ANALYST,
    };
  }
  // Reprise par défaut : data analyst junior sur motif « hausse d’activité »
  return {
    title: 'Analyste de données junior',
    department: 'Direction Commerciale',
    location: 'Alger (Hydra)',
    contractType: 'CDI',
    urgency,
    headcount: 1,
    reasonType: 'workload',
    reasonDetail:
      'Hausse de +25 % du volume de dossiers clients au T4 (reportings hebdomadaires automatisables).',
    justification:
      'Renforcer le pilotage commercial B2B et absorber la hausse d’activité par la fiabilisation des tableaux de bord hebdomadaires.',
    skills: SKILLS_DATA_ANALYST,
  };
}

function draftAnswer({ draft, prompt }) {
  const p = normalizeText(prompt);
  const matchesDefault = p.includes('data') || p.includes('analyste') || p.includes('besoin') || p.includes('demande') || p.includes('rédig') || p.includes('aide');
  const skillsLines = draft.skills
    .map((s) => `• ${s.name} — ${SKILL_TIER_OPTIONS.find((o) => o.value === s.tier)?.label ?? s.tier} (${s.weight} %)`)
    .join('\n');
  const reasonLabel = REQUEST_REASONS[draft.reasonType]?.label ?? draft.reasonType;
  const text =
    `${matchesDefault ? `Voici le brouillon de demande de recrutement préparé pour « ${draft.title} » :` : `Je n’ai pas identifié de poste précis dans votre message : voici un brouillon type que vous pouvez adapter, ou précisez-moi le métier (data, développement, relation client…).`}\n\n` +
    `Fiche de poste : ${draft.title} — ${draft.department}, ${draft.location} (${draft.contractType}, urgence ${draft.urgency}).\n` +
    `Motif : ${reasonLabel}.\n` +
    `${REQUEST_REASONS[draft.reasonType]?.detailLabel} : ${draft.reasonDetail}\n` +
    `Justification métier : ${draft.justification}\n` +
    `Compétences de la grille :\n${skillsLines}\n\n` +
    `Je ne soumets jamais une demande à votre place : relisez le brouillon puis confirmez-le ci-dessous pour le transmettre à la DRH (étape 2). Vous pourrez compléter le motif et la justification avant de confirmer.`;

  const action = {
    actionType: 'create_request',
    title: 'Créer et soumettre la demande de recrutement',
    summary: `Création de la demande « ${draft.title} » (${draft.department}) au statut « En attente » — transmise à la DRH pour examen (étape 2).`,
    payload: draft,
    defaultReason: draft.justification,
    reasonLabel: 'Justification métier (transmise à la DRH — modifiable)',
    effects: [
      'La demande est enregistrée à l’étape 2 (Examen DRH), statut « En attente », avec la balle chez la DRH.',
      'Les compétences et leur pondération initiales constituent la première version de la grille.',
      'L’action est tracée dans la piste d’audit (acteur, confirmation humaine, proposition IA, avant / après).',
    ],
    affectedItems: [
      `Intitulé : ${draft.title}`,
      `Service : ${draft.department} — Lieu : ${draft.location}`,
      `Motif : ${reasonLabel}`,
      `${draft.skills.length} compétence(s) : ${draft.skills.map((s) => s.name).join(', ')}`,
    ],
  };

  return [assistantMessage(text), confirmationCard(action)];
}

function statusAnswer({ who, snapshot }) {
  const mine = snapshot.recruitments
    .filter((r) => r.requestedBy === who.name)
    .sort((a, b) => a.id.localeCompare(b.id));
  if (mine.length === 0) {
    return [assistantMessage("Vous n’avez encore aucune demande de recrutement enregistrée. Demandez-moi de rédiger votre première demande pour commencer.")];
  }
  const lines = mine.map((r) => {
    const step = getStepMeta(r.currentStep);
    let extra = '';
    if (r.status === 'returned') {
      extra = `\n   ↩ Retournée pour précisions par la DRH (≠ refus) : « ${r.returnReason || '—'} ». À corriger puis resoumettre depuis « Mes demandes » (nouvelle version, historique conservé).`;
    } else if (r.status === 'rejected') {
      extra = `\n   ✖ Refusée par la DRH : « ${r.rejectionReason || '—'} » — dossier clos.`;
    } else if (r.finalDecision?.status === 'recorded') {
      extra = `\n   ✔ Décision finale enregistrée par la DRH : ${r.finalDecision.officialNote || 'accord conjoint DRH / Responsable'}.`;
    }
    return `• ${r.id} — ${r.title} : étape ${step.step}/9 (${step.shortLabel}) · ${recruitmentStatusLabel(r.status)} · qui a la balle : ${r.currentActor}${extra}`;
  });
  return [
    assistantMessage(
      `Suivi de vos demandes de recrutement :\n${lines.join('\n')}\n\nRappel : une demande « Retournée pour précisions » n’est pas un refus — vous pouvez la corriger et la resoumettre. Une demande « Refusée » est close.`,
    ),
  ];
}

function skillsAnswer() {
  const lines = WORKFLOW_STEPS.map((s) => `${s.step}. ${s.label} — ${s.actor}`);
  return [
    assistantMessage(
      `Pour construire votre grille (étape 3), classez chaque compétence dans l’un des 3 niveaux :\n` +
        `• ${SKILL_TIER_OPTIONS[0].label} (must have) : exigée dès l’arrivée — au moins une par grille ; une preuve absente sur ce niveau est éliminatoire en présélection.\n` +
        `• ${SKILL_TIER_OPTIONS[1].label} (nice to have) : valorisée mais non bloquante.\n` +
        `• ${SKILL_TIER_OPTIONS[2].label} : acquise après l’embauche (formation / tutorat).\n\n` +
        `Chaque compétence reçoit une pondération positive, ramenée à 100 %. Toute modification de la grille crée une nouvelle version (ex. v1.1 → v1.2) et signale les évaluations déjà établies sur une version antérieure. La grille doit être verrouillée (v1.x) pour que le recrutement passe à l’étape 4.\n\n` +
        `Rappel du parcours en 9 étapes :\n${lines.join('\n')}`,
    ),
  ];
}

export function handleResponsablePrompt({ prompt, who, snapshot }) {
  const p = normalizeText(prompt);

  if (includesAny(p, ['ou en sont', 'où en sont', 'avancement', 'statut', 'mes demandes', 'suivi', 'etat de', 'état de'])) {
    return statusAnswer({ who, snapshot });
  }
  if (includesAny(p, ['competence', 'compétence', 'grille', 'indispensable', 'ponderation', 'pondération', 'critere'])) {
    return skillsAnswer();
  }
  if (includesAny(p, ['demande', 'recrut', 'besoin', 'redig', 'rédig', 'aide', 'poste', 'embauch', 'creer', 'créer', 'propose'])) {
    const draft = buildRequestDraft(prompt);
    return draftAnswer({ who, draft, prompt });
  }
  return [
    assistantMessage(
      `Je suis l’assistant du Responsable. Je peux :\n` +
        `• préparer un brouillon de demande de recrutement (poste, motif conditionnel, compétences must have / nice to have / learnable) que vous confirmez ensuite ;\n` +
        `• faire le point sur l’avancement de vos demandes et indiquer qui a la balle ;\n` +
        `• expliquer les règles de la grille d’évaluation et le parcours en 9 étapes.\n\n` +
        `Exemples : « Aide-moi à rédiger une demande pour un analyste de données », « Où en sont mes demandes ? », « Quelles compétences sont indispensables dès l’arrivée ? »\n\n` +
        `Je ne peux ni approuver une demande, ni verrouiller une grille, ni apposer l’avis ou l’approbation finale à votre place.`,
    ),
  ];
}
