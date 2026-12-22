import {
  EVIDENCE_RANK,
  REJECTION_REASON_CODES,
  daysBetween,
} from '../../config/workflow.js';
import {
  assistantMessage,
  candidateCard,
  confirmationCard,
  normalizeText,
  includesAny,
  evidenceForSkill,
  gridSkillsOf,
  getSourcingVocabulary,
  extractRequestedSkills,
  searchCandidatesBySkills,
  stageLabel,
} from './core.js';

function evidenceOf(cand, skillName) {
  return evidenceForSkill(cand, skillName);
}

/** Compétences indispensables sans preuve de projet (Formation seule ou moins). */
export function mustHaveGaps(cand, rec) {
  const skills = gridSkillsOf(rec).filter((s) => s.tier === 'must_have');
  return skills
    .map((s) => ({ skill: s.name, evidence: evidenceOf(cand, s.name) }))
    .filter((g) => (EVIDENCE_RANK[g.evidence] ?? 0) <= 2);
}

function sourcingRecruitmentOf(snapshot, cand) {
  return snapshot.recruitments.find((r) => r.id === cand.recruitmentId);
}

function sourcingAnswer({ prompt, snapshot }) {
  const vocabulary = getSourcingVocabulary(snapshot);
  let requested = extractRequestedSkills(prompt, vocabulary);
  const p = normalizeText(prompt);
  if (requested.length === 0) {
    if (p.includes('data') || p.includes('analyste') || p.includes('bi') || p.includes('reporting')) {
      requested = vocabulary.filter((s) => /sql|power bi|python|communication/i.test(s));
    } else if (p.includes('client') || p.includes('commercial') || p.includes('vente')) {
      requested = vocabulary.filter((s) => /objections|indicateurs crm|rigueur administrative/i.test(s));
    }
  }
  if (requested.length === 0) {
    return [
      assistantMessage(
        `Indiquez-moi les compétences recherchées (par exemple « SQL et Power BI », « Python », « gestion des objections clients ») : je croise votre demande avec les preuves déclarées dans les CV des candidatures actives.\n\nCompétences présentes dans les grilles en cours : ${vocabulary.slice(0, 12).join(', ')}${vocabulary.length > 12 ? '…' : ''}.`,
      ),
    ];
  }
  const results = searchCandidatesBySkills(snapshot, requested, { limit: 4 });
  const skillsText = requested.join(', ');
  if (results.length === 0) {
    return [
      assistantMessage(
        `Aucune candidature active ne présente de preuve sur « ${skillsText} ». Élargissez la recherche (une seule compétence) ou vérifiez les dossiers « Reçue / En cours d’examen ».`,
      ),
    ];
  }
  const lines = results.map((r) => {
    const tiers = r.criteria.map((c) => `${c.label} : ${c.evidence}`).join(' · ');
    return `• ${r.name} (${r.recruitmentTitle}) — ${r.matchLabel} — ${tiers}`;
  });
  return [
    assistantMessage(
      `Recherche CV intelligente — compétences demandées : ${skillsText}.\n${results.length} candidature(s) classée(s) par niveau de preuve (Projet professionnel > Projet académique > Formation seule > Mentionné seulement > Aucune preuve) :\n${lines.join('\n')}\n\nChaque carte ci-dessous montre l’extrait de CV le plus pertinent (surligné) et le niveau de preuve par compétence. La présélection reste un acte humain : « Proposer la présélection » prépare une confirmation que vous validez avec votre justification.`,
    ),
    ...results.map((r) =>
      candidateCard({
        ...r,
        candidateId: r.id,
        excerpt: r.excerpt,
        keywords: r.keywords,
      }),
    ),
  ];
}

function findCandidateFromPrompt(snapshot, prompt) {
  const p = ` ${normalizeText(prompt)} `;
  const candidates = snapshot.candidates;
  let best = null;
  candidates.forEach((cand) => {
    const nameNorm = normalizeText(cand.name);
    if (p.includes(` ${nameNorm} `)) {
      best = cand;
      return;
    }
    const tokens = nameNorm.split(' ').filter((t) => t.length >= 3);
    if (tokens.length > 0 && tokens.every((t) => p.includes(t))) best = cand;
  });
  return best;
}

function whyNotAnswer({ prompt, snapshot }) {
  const mentioned = findCandidateFromPrompt(snapshot, prompt);
  if (!mentioned) {
    return [
      assistantMessage(
        `Je n’ai pas identifié le candidat cité. Précisez son nom (par exemple « Pourquoi Walid Hamadi n’est-il pas dans la liste ? »).\n\nRègle appliquée en présélection : une compétence « Indispensable à l’arrivée » (must have) n’est considérée comme démontrée que par un projet professionnel ou académique. Les niveaux « Formation seule », « Mentionné seulement » et « Aucune preuve » ne suffisent pas.`,
      ),
    ];
  }
  const cand = mentioned;
  const rec = sourcingRecruitmentOf(snapshot, cand);
  const grid = gridSkillsOf(rec);
  const mustHaves = grid.filter((s) => s.tier === 'must_have');
  const gaps = mustHaveGaps(cand, rec);
  const evidenceLine = mustHaves
    .map((s) => `${s.name} : ${evidenceOf(cand, s.name)}`)
    .join(' · ');
  const parts = [];
  parts.push(`Analyse de ${cand.name} — ${rec?.title || 'recrutement'} (statut actuel : ${stageLabel(cand.stage)}).`);
  parts.push(`Preuves sur les compétences indispensables : ${evidenceLine}.`);
  if (gaps.length > 0) {
    parts.push(
      `Motif de non-présélection : aucune preuve par un projet (professionnel ou académique) sur ${gaps
        .map((g) => `${g.skill} (${g.evidence})`)
        .join(', ')}.`,
    );
  } else {
    parts.push(
      'Toutes les compétences indispensables sont démontrées par un projet : aucun motif de rejet sur les must have.',
    );
  }
  if (cand.stage === 'rejected') {
    const code = REJECTION_REASON_CODES.find((c) => c.code === cand.rejectionCode);
    parts.push(`Décision déjà enregistrée : écartée${code ? ` — ${code.label}` : ''}${cand.rejectionReason ? ` — « ${cand.rejectionReason} »` : ''}.`);
    const last = (cand.history || [])[0];
    if (last) parts.push(`Dernière trace (${last.date}, ${last.actor}) : ${last.reason}`);
  } else if (cand.stage === 'incomplete') {
    const missing = (cand.documents || []).filter((d) => d.status !== 'received').map((d) => d.name);
    parts.push(`Dossier incomplet : pièces manquantes — ${missing.join(', ') || '—'}. À compléter avant toute présélection.`);
  } else if (cand.stage === 'shortlisted') {
    parts.push(`Cette candidature est déjà présélectionnée${cand.shortlistJustification ? ` — justification : « ${cand.shortlistJustification} »` : ''}.`);
  } else if (['interview', 'evaluated', 'finalist'].includes(cand.stage)) {
    parts.push('Cette candidature a dépassé la présélection et poursuit le processus d’évaluation.');
  } else {
    parts.push(
      gaps.length === 0
        ? 'Elle remplit les critères de preuve : elle peut être présélectionnée depuis la carte « Candidatures ».'
        : `Elle figure parmi les profils sans preuve suffisante : un rejet motivé (code « ${gaps.length === mustHaves.length ? 'must_have_missing' : 'experience_insufficient'} ») peut être proposé, avec confirmation humaine obligatoire.`,
    );
  }
  return [assistantMessage(parts.join('\n'))];
}

function bulkRejectAnswer({ prompt, snapshot }) {
  const p = normalizeText(prompt);
  const openStages = ['received', 'review', 'incomplete'];
  const step5 = snapshot.recruitments.filter((r) => r.status === 'progress' && r.currentStep === 5);
  const candidates = snapshot.candidates.filter(
    (c) => openStages.includes(c.stage) && step5.some((r) => r.id === c.recruitmentId),
  );
  const juniorOnly = /sans experience|sans expérience|junior|debutant|débutant|peu d'experience|peu d’expérience/.test(p);
  const withGaps = candidates
    .map((c) => {
      const rec = sourcingRecruitmentOf(snapshot, c);
      return { cand: c, rec, gaps: mustHaveGaps(c, rec) };
    })
    .filter((x) => x.gaps.length > 0)
    .filter((x) => !juniorOnly || (Number(x.cand.experienceYears) || 0) <= 1);

  if (withGaps.length === 0) {
    return [
      assistantMessage(
        "Aucun profil actif ne correspond à ce motif (candidatures ouvertes des recrutements à l’étape 5, avec une compétence indispensable non démontrée par un projet). Aucune proposition de rejet groupé n’est donc formulée.",
      ),
    ];
  }
  const targets = withGaps;
  const detail = targets
    .map(
      (t) =>
        `${t.cand.name} (${t.rec.title} — ${Number(t.cand.experienceYears) || 0} an(s)) : ${t.gaps
          .map((g) => `${g.skill} = ${g.evidence}`)
          .join(', ')}`,
    )
    .join(' ; ');
  const defaultReason =
    `Compétence(s) indispensable(s) non démontrée(s) par un projet professionnel ou académique — ${targets
      .map((t) => `${t.cand.name} : ${t.gaps.map((g) => `${g.skill} (${g.evidence.toLowerCase()})`).join(', ')}`)
      .join(' ; ')}.`;

  const action = {
    actionType: 'bulk_reject',
    title: `Rejet groupé proposé — ${targets.length} candidature(s)`,
    summary: `${targets.length} candidature(s) seraient écartées avec un motif documenté partagé, un e-mail de réponse négative par candidat et une trace dans l’historique propre de chaque candidature.`,
    payload: {
      candidateIds: targets.map((t) => t.cand.id),
      rejectionCode: 'must_have_missing',
    },
    defaultReason,
    reasonLabel: 'Motif de rejet documenté (obligatoire — règle 3, modifiable)',
    effects: [
      'Chaque candidature passe au statut « Écartée » avec le code « Compétence indispensable non démontrée ».',
      'Un e-mail de réponse négative est journalisé par candidat (jamais avant l’enregistrement du motif).',
      'L’historique propre de chaque candidature et la piste d’audit conservent le motif, l’auteur et la confirmation humaine.',
    ],
    affectedItems: targets.map((t) => `${t.cand.name} — ${t.rec.title}`),
  };

  return [
    assistantMessage(
      `J’ai identifié ${targets.length} candidature(s) ouverte(s) dont au moins une compétence indispensable n’est démontrée par aucun projet (niveau « Formation seule » ou inférieur)${juniorOnly ? ', avec 1 an d’expérience ou moins' : ''} :\n${detail}\n\nJe vous propose un rejet groupé motivé (code « Compétence indispensable non démontrée »). Relisez et adaptez le motif, puis confirmez : rien n’est enregistré sans votre validation explicite.`,
    ),
    confirmationCard(action),
  ];
}

function missingDocsAnswer({ snapshot }) {
  const openStages = ['received', 'incomplete', 'review', 'shortlisted'];
  const targets = snapshot.candidates.filter((c) => {
    if (!openStages.includes(c.stage)) return false;
    const rec = sourcingRecruitmentOf(snapshot, c);
    if (!rec || rec.status !== 'progress') return false;
    return (
      c.stage === 'incomplete' ||
      c.documentsRequestedAt ||
      (c.documents || []).some((d) => d.status !== 'received')
    );
  });
  if (targets.length === 0) {
    return [assistantMessage('Aucun dossier incomplet en cours : toutes les pièces attendues ont été reçues.')];
  }
  const lines = targets.map((c) => {
    const rec = sourcingRecruitmentOf(snapshot, c);
    const missing = (c.documents || []).filter((d) => d.status !== 'received').map((d) => d.name);
    const since = c.documentsRequestedAt ? `relance du ${c.documentsRequestedAt} (${daysBetween(c.documentsRequestedAt)} j)` : 'aucune relance tracée';
    return `• ${c.name} — ${rec?.title || ''} : ${stageLabel(c.stage)} — manquant : ${missing.join(', ') || '—'} · ${since}`;
  });
  return [
    assistantMessage(
      `Suivi des dossiers incomplets (${targets.length}) :\n${lines.join('\n')}\n\nDepuis « Suivi candidats » (ou la fiche du candidat), relancez les pièces manquantes (modèle « Demande de documents complémentaires ») puis enregistrez leur réception : le dossier repasse alors « En cours d’examen ».`,
    ),
  ];
}

export function handleRecruteurPrompt({ prompt, snapshot }) {
  const p = normalizeText(prompt);

  if (p.includes('pourquoi')) {
    return whyNotAnswer({ prompt, snapshot });
  }
  if (includesAny(p, ['rejet', 'rejeter', 'ecart', 'écart', 'motif', 'sans experience', 'sans expérience', 'profils sans', 'bulk'])) {
    return bulkRejectAnswer({ prompt, snapshot });
  }
  if (includesAny(p, ['document', 'documents', 'incomplet', 'piece', 'pièce', 'relance'])) {
    return missingDocsAnswer({ snapshot });
  }
  if (includesAny(p, ['cv', 'trouver', 'correspond', 'recherche', 'sourcing', 'profil', 'profils', 'candidat', 'candidats', 'competence', 'compétence', 'sql', 'python', 'power bi', 'data'])) {
    return sourcingAnswer({ prompt, snapshot });
  }
  return [
    assistantMessage(
      `Je suis l’assistant du Recruteur. Je peux :\n` +
        `• rechercher des CV par compétences (niveaux de preuve : Projet professionnel, Projet académique, Formation seule, Mentionné seulement, Aucune preuve) avec l’extrait surligné ;\n` +
        `• expliquer pourquoi un candidat n’est pas dans la short-list (preuves manquantes sur les must have) ;\n` +
        `• rédiger un motif de rejet documenté et proposer un rejet groupé soumis à votre confirmation ;\n` +
        `• faire le point sur les dossiers incomplets et les relances.\n\n` +
        `Exemples : « Trouver les CV correspondant à SQL et Power BI », « Pourquoi Walid Hamadi n’est-il pas dans la liste ? », « Rédiger un motif de rejet pour les profils sans expérience », « Où en sont les candidatures manquant de documents ? »\n\n` +
        `Je ne présélectionne, ne rejette et n’envoie d’e-mail qu’après votre confirmation explicite.`,
    ),
  ];
}
