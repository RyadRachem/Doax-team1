import { getState, commit, requireRole, nowStamp, todayIso, emptyFinalDecision } from '../store.js';
import {
  ROLES,
  ROLE_LABELS,
  NO_CANDIDATE,
  ADDITIONAL_EVALUATION,
  REQUEST_REASONS,
  EMAIL_TEMPLATES,
} from '../../config/workflow.js';
import {
  audit,
  validationError,
  requireText,
  stateError,
  mustFindRec,
  mustFindCand,
  emptyPosting,
  emptyStrategy,
  emptySummary,
  nextRecruitmentId,
  normalizeSkills,
  nextGridVersion,
  criteriaFromSkills,
  pushCandidateHistory,
  getGridSkills,
} from './helpers.js';
import { addEmailLog } from '../store.js';

/* -------------------------------------------------------------------------- */
/* Statuts de décision finale (aide partagée UI / assistant)                  */
/* -------------------------------------------------------------------------- */

export const FINAL_DECISION_STATUSES = {
  idle: { label: 'Aucune proposition', tone: 'neutral' },
  waiting_drh: { label: 'Avis Responsable enregistré — proposition DRH attendue', tone: 'waiting' },
  waiting_responsable: { label: 'Proposition DRH — approbation Responsable attendue', tone: 'waiting' },
  agreed: { label: 'Accord conjoint — enregistrement DRH attendu', tone: 'success' },
  disagreement: { label: 'Désaccord — nouvelle proposition DRH requise', tone: 'danger' },
  recorded: { label: 'Décision enregistrée', tone: 'accepted' },
};

// Live mode: either side may propose (proposing counts as approving), only the DRH records.
export const LIVE_DECISION_LABELS = {
  waiting_drh: 'Approuvée par le Responsable — approbation DRH attendue',
  waiting_responsable: 'Approuvée par la DRH — approbation Responsable attendue',
  agreed: 'Approuvée par les deux parties — enregistrement DRH attendu',
  disagreement: 'Refusée — nouvelle proposition requise',
};

export function computeDecisionStatus(fd) {
  if (!fd) return 'idle';
  if (fd.status === 'recorded') return 'recorded';
  const drh = fd.drhVote || null;
  const resp = fd.responsableVote || null;
  if (drh && resp) return drh === resp ? 'agreed' : 'disagreement';
  if (drh) return 'waiting_responsable';
  if (resp) return 'waiting_drh';
  return 'idle';
}

export function getDecisionChoiceLabel(choice, candidates = []) {
  if (!choice) return '—';
  if (choice === NO_CANDIDATE) return 'Aucun candidat retenu';
  if (choice === ADDITIONAL_EVALUATION) return 'Évaluation complémentaire demandée';
  return candidates.find((c) => c.id === choice)?.name ?? choice;
}

/* -------------------------------------------------------------------------- */
/* Responsable — demande de recrutement                                       */
/* -------------------------------------------------------------------------- */

export function createRecruitmentRequest({
  title,
  department,
  location,
  contractType = 'CDI',
  urgency = 'Normale',
  headcount = 1,
  reasonType,
  reasonDetail,
  justification,
  skills,
  aiAssisted = false,
  actor,
}) {
  const who = requireRole(actor, 'request.create');
  const cleanTitle = requireText(title, "L'intitulé du poste est obligatoire.");
  const cleanDepartment = requireText(department, 'Le service / département est obligatoire.');
  const cleanLocation = requireText(location, 'Le lieu de travail est obligatoire.');
  if (!REQUEST_REASONS[reasonType]) {
    throw validationError('Sélectionnez le motif de la demande.');
  }
  const cleanReasonDetail = requireText(
    reasonDetail,
    `Précisez le motif : ${REQUEST_REASONS[reasonType].detailLabel.toLowerCase()}.`,
  );
  const cleanJustification = requireText(
    justification,
    'La justification métier de la demande est obligatoire.',
  );
  const cleanSkills = normalizeSkills(skills);

  const today = todayIso();
  const id = nextRecruitmentId();
  const item = {
    id,
    title: cleanTitle,
    department: cleanDepartment,
    location: cleanLocation,
    contractType,
    urgency,
    headcount: Math.max(1, Number(headcount) || 1),
    reasonType,
    reasonDetail: cleanReasonDetail,
    justification: cleanJustification,
    skills: cleanSkills,
    gridVersions: [],
    gridVersion: null,
    gridLocked: false,
    currentStep: 2,
    status: 'waiting',
    currentActor: 'DRH',
    requestedBy: who.name,
    requestedById: who.id ?? null,
    createdAt: today,
    updatedAt: today,
    pendingSince: today,
    returnReason: '',
    rejectionReason: '',
    requestVersions: [
      {
        version: 'v1.0',
        date: today,
        author: who.name,
        title: cleanTitle,
        justification: cleanJustification,
        reasonType,
        reasonDetail: cleanReasonDetail,
        skills: cleanSkills,
      },
    ],
    posting: emptyPosting(),
    strategy: emptyStrategy(),
    shortlistHandedOverAt: null,
    shortlistNote: '',
    summary: emptySummary(),
    finalDecision: emptyFinalDecision(),
    additionalEvaluation: null,
  };

  getState().recruitments = [item, ...getState().recruitments];
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RESPONSABLE],
    recruitmentId: id,
    action: `Création et soumission de la demande « ${cleanTitle} » à la DRH`,
    before: 'Aucune demande',
    after: `Demande ${id} créée — étape 2 (Examen DRH), statut « En attente »`,
    confirmedBy: aiAssisted ? who.name : null,
    aiAssisted,
    proposedBy: aiAssisted ? 'Assistant IA' : null,
  });
  commit();
  return item;
}

export function resubmitRecruitmentRequest({
  id,
  title,
  reasonType,
  reasonDetail,
  justification,
  skills,
  actor,
}) {
  const who = requireRole(actor, 'request.resubmit');
  const rec = mustFindRec(id);
  if (rec.status !== 'returned') {
    throw stateError(
      "Seule une demande retournée pour précisions par la DRH peut être resoumise (une demande refusée est close).",
    );
  }
  const cleanTitle = requireText(title ?? rec.title, "L'intitulé du poste est obligatoire.");
  const cleanReasonType = REQUEST_REASONS[reasonType] ? reasonType : rec.reasonType;
  const cleanReasonDetail = requireText(
    reasonDetail ?? rec.reasonDetail,
    `Précisez le motif : ${REQUEST_REASONS[cleanReasonType].detailLabel.toLowerCase()}.`,
  );
  const cleanJustification = requireText(
    justification ?? rec.justification,
    'La justification métier de la demande est obligatoire.',
  );
  const cleanSkills = normalizeSkills(skills ?? rec.skills);
  const today = todayIso();
  const previousReturnReason = rec.returnReason;
  const version = `v1.${(rec.requestVersions || []).length}`;
  const newVersion = {
    version,
    date: today,
    author: who.name,
    title: cleanTitle,
    justification: cleanJustification,
    reasonType: cleanReasonType,
    reasonDetail: cleanReasonDetail,
    skills: cleanSkills,
  };

  const updated = {
    ...rec,
    title: cleanTitle,
    reasonType: cleanReasonType,
    reasonDetail: cleanReasonDetail,
    justification: cleanJustification,
    skills: cleanSkills,
    requestVersions: [...(rec.requestVersions || []), newVersion],
    currentStep: 2,
    status: 'waiting',
    currentActor: 'DRH',
    returnReason: '',
    pendingSince: today,
    updatedAt: today,
  };
  getState().recruitments = getState().recruitments.map((r) => (r.id === id ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RESPONSABLE],
    recruitmentId: id,
    action: `Resoumission de la demande « ${cleanTitle} » (${version}) après retour pour précisions`,
    before: `Retournée pour précisions : ${previousReturnReason || '—'}`,
    after: `Nouvelle version ${version} soumise à la DRH — étape 2, statut « En attente » (versions précédentes conservées)`,
  });
  commit();
  return updated;
}

export function commentOnRequest({ id, text, actor }) {
  const who = requireRole(actor, 'request.comment');
  const rec = mustFindRec(id);
  const cleanText = requireText(text, 'Le commentaire ne peut pas être vide.');
  const comment = {
    id: `CMT-${getState().comments.length + 1}-${Date.now().toString().slice(-4)}`,
    recruitmentId: rec.id,
    author: who.name,
    role: ROLE_LABELS[who.role],
    text: cleanText,
    date: nowStamp(),
  };
  getState().comments = [...getState().comments, comment];
  audit({
    actor: who.name,
    role: ROLE_LABELS[who.role],
    recruitmentId: rec.id,
    action: 'Commentaire ajouté au fil contextuel de la demande',
    before: '',
    after: `Commentaire : « ${cleanText.slice(0, 140)}${cleanText.length > 140 ? '…' : ''} »`,
  });
  commit();
  return comment;
}

/* -------------------------------------------------------------------------- */
/* Responsable — avis sur la présélection (étape 6)                           */
/* -------------------------------------------------------------------------- */

export const OPINION_DECISIONS = {
  favorable: 'Avis favorable',
  reservations: 'Avis favorable avec réserves',
  unfavorable: 'Avis défavorable',
};

export function saveResponsableShortlistOpinion({ candidateId, decision, comment = '', actor }) {
  const who = requireRole(actor, 'shortlist.opinion');
  const cand = mustFindCand(candidateId);
  const rec = mustFindRec(cand.recruitmentId);
  if (rec.status !== 'progress' || rec.currentStep < 6 || rec.currentStep > 8) {
    throw stateError(
      "L'avis du Responsable sur la présélection intervient à l'étape 6 (présélection & plan d'évaluation), avant la décision finale.",
    );
  }
  if (!OPINION_DECISIONS[decision]) {
    throw validationError('Avis inconnu : choisissez favorable, réservations ou défavorable.');
  }
  if (['rejected', 'withdrawn', 'selected', 'not_selected'].includes(cand.stage)) {
    throw stateError(`La candidature de ${cand.name} est déjà clôturée (${cand.stage}).`);
  }
  const cleanComment = String(comment || '').trim();
  if (decision !== 'favorable') {
    requireText(comment, 'Précisez les réserves ou le motif de l’avis défavorable.');
  }
  const previous = cand.responsableOpinion;
  cand.responsableOpinion = {
    decision,
    comment: cleanComment,
    actor: who.name,
    date: nowStamp(),
  };
  pushCandidateHistory(cand, {
    actor: who.name,
    stage: cand.stage,
    reason: `${OPINION_DECISIONS[decision]} du Responsable${cleanComment ? ` : ${cleanComment}` : ''}`,
  });
  getState().candidates = [...getState().candidates];
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RESPONSABLE],
    recruitmentId: rec.id,
    action: `Avis du Responsable sur la présélection de ${cand.name} : ${OPINION_DECISIONS[decision]}`,
    before: previous ? `${OPINION_DECISIONS[previous.decision]} (${previous.actor}, ${previous.date})` : 'Aucun avis',
    after: `${OPINION_DECISIONS[decision]}${cleanComment ? ` — ${cleanComment}` : ''}`,
  });
  commit();
  return cand;
}

/* -------------------------------------------------------------------------- */
/* DRH — examen de la demande (étape 2)                                       */
/* -------------------------------------------------------------------------- */

export function reviewRecruitmentRequest({ id, decision, reason, actor }) {
  const who = requireRole(actor, 'request.review');
  const rec = mustFindRec(id);
  if (rec.status !== 'waiting' || rec.currentStep !== 2) {
    throw stateError(
      "Cette demande n'est pas en attente d'examen par la DRH (étape 2).",
    );
  }
  const today = todayIso();
  let updated;

  if (decision === 'approve') {
    updated = {
      ...rec,
      currentStep: 3,
      status: 'progress',
      currentActor: 'Recruteur · Responsable',
      returnReason: '',
      pendingSince: today,
      updatedAt: today,
    };
  } else if (decision === 'return') {
    const cleanReason = requireText(
      reason,
      'Précisez les informations demandées au responsable (motif de retour obligatoire).',
    );
    updated = {
      ...rec,
      currentStep: 1,
      status: 'returned',
      currentActor: 'Responsable',
      returnReason: cleanReason,
      pendingSince: today,
      updatedAt: today,
    };
  } else if (decision === 'reject') {
    const cleanReason = requireText(
      reason,
      'Un motif documenté est obligatoire pour refuser une demande de recrutement.',
    );
    updated = {
      ...rec,
      status: 'rejected',
      currentActor: 'Clôturé',
      rejectionReason: cleanReason,
      pendingSince: today,
      updatedAt: today,
    };
  } else {
    throw validationError('Décision inconnue : utilisez « approuver », « retourner » ou « refuser ».');
  }

  const before = `Étape 2 — En attente d'examen DRH (${rec.status})`;
  let after;
  let action;
  if (decision === 'approve') {
    after = 'Demande approuvée — étape 3 (Profil, offre & grille), statut « En cours »';
    action = `Approbation de la demande « ${rec.title} »`;
  } else if (decision === 'return') {
    after = `Retournée pour précisions au Responsable (statut « Retournée pour précisions », ≠ refus) — étape 1. Question : ${updated.returnReason}`;
    action = `Retour pour précisions de la demande « ${rec.title} »`;
    // Le fil contextuel conserve la question de la DRH
    getState().comments = [
      ...getState().comments,
      {
        id: `CMT-${getState().comments.length + 1}-${Date.now().toString().slice(-4)}`,
        recruitmentId: rec.id,
        author: who.name,
        role: ROLE_LABELS[who.role],
        text: updated.returnReason,
        date: nowStamp(),
      },
    ];
  } else {
    after = `Demande refusée et clôturée. Motif : ${updated.rejectionReason}`;
    action = `Refus motivé de la demande « ${rec.title} »`;
  }

  getState().recruitments = getState().recruitments.map((r) => (r.id === id ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.DRH],
    recruitmentId: id,
    action,
    before,
    after,
  });
  commit();
  return updated;
}

/* -------------------------------------------------------------------------- */
/* Grille d'évaluation — construction, versions, verrouillage (étape 3+)      */
/* -------------------------------------------------------------------------- */

function maybeAdvanceFromStep3(rec) {
  if (rec.currentStep === 3 && rec.posting?.status === 'approved' && rec.gridLocked) {
    rec.currentStep = 4;
    rec.currentActor = 'Recruteur';
    rec.pendingSince = todayIso();
    rec.updatedAt = todayIso();
    return true;
  }
  return false;
}

export function updateEvaluationGrid({ id, skills, lockGrid = false, changeNote = '', actor }) {
  const who = requireRole(actor, 'grid.update');
  const rec = mustFindRec(id);
  if (['rejected', 'closed', 'accepted'].includes(rec.status)) {
    throw stateError('Grille non modifiable : ce recrutement est clôturé.');
  }
  if (rec.currentStep < 3) {
    throw stateError(
      "La grille d'évaluation se construit à partir de l'étape 3 (après approbation de la demande par la DRH).",
    );
  }
  const cleanSkills = normalizeSkills(skills);
  const currentSkills = getGridSkills(rec);
  const unchanged =
    rec.gridVersion &&
    JSON.stringify(cleanSkills) ===
      JSON.stringify(currentSkills.map(({ name, tier, weight }) => ({ name, tier, weight })));
  if (lockGrid && rec.gridLocked && unchanged) {
    throw stateError(
      `La grille ${rec.gridVersion} est déjà verrouillée. Toute évolution passe par une nouvelle version.`,
    );
  }
  const today = todayIso();
  const previousVersion = rec.gridVersion;
  const version = nextGridVersion(rec, lockGrid);
  const entry = {
    version,
    locked: Boolean(lockGrid),
    createdAt: today,
    lockedAt: lockGrid ? today : null,
    author: who.name,
    skills: cleanSkills,
    changeNote:
      String(changeNote || '').trim() ||
      (lockGrid ? 'Verrouillage de la version.' : 'Nouvelle version de la grille.'),
  };

  // Règle 10 : toute édition crée une version ; les évaluations des versions antérieures sont signalées.
  let flaggedCount = 0;
  let resetMissing = 0;
  getState().evaluations = getState().evaluations.map((ev) => {
    if (ev.recruitmentId !== id) return ev;
    if (ev.status === 'missing') {
      resetMissing += 1;
      return { ...ev, gridVersion: version, criteria: criteriaFromSkills(cleanSkills) };
    }
    if (ev.gridVersion !== version) {
      flaggedCount += 1;
      return {
        ...ev,
        flagged: true,
        flagNote: `Établie sur la grille ${ev.gridVersion} — version courante ${version} : à réviser.`,
      };
    }
    return ev;
  });

  const updated = {
    ...rec,
    skills: cleanSkills,
    gridVersions: [...(rec.gridVersions || []), entry],
    gridVersion: version,
    gridLocked: Boolean(lockGrid),
    updatedAt: today,
  };
  const advanced = maybeAdvanceFromStep3(updated);

  getState().recruitments = getState().recruitments.map((r) => (r.id === id ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RESPONSABLE],
    recruitmentId: id,
    action: lockGrid
      ? `Verrouillage de la grille d'évaluation ${version}`
      : `Nouvelle version de la grille d'évaluation ${version}`,
    before: previousVersion
      ? `Grille ${previousVersion} (${rec.gridLocked ? 'verrouillée' : 'non verrouillée'}) — ${getState().evaluations.filter((e) => e.recruitmentId === id).length} fiche(s) existante(s)`
      : 'Aucune grille',
    after: `Grille ${version} (${lockGrid ? 'verrouillée' : 'non verrouillée'}) — ${flaggedCount} évaluation(s) signalée(s) comme établie(s) sur une version antérieure${resetMissing ? `, ${resetMissing} fiche(s) vierge(s) alignée(s) sur la nouvelle grille` : ''}${advanced ? ' — passage à l’étape 4' : ''}. Note : ${entry.changeNote}`,
  });
  commit();
  return updated;
}

export function lockEvaluationGrid({ id, changeNote = '', actor }) {
  const rec = mustFindRec(id);
  return updateEvaluationGrid({ id, skills: rec.skills, lockGrid: true, changeNote, actor });
}

export function saveGridDraft({ id, skills, changeNote = '', actor }) {
  return updateEvaluationGrid({ id, skills, lockGrid: false, changeNote, actor });
}

/* -------------------------------------------------------------------------- */
/* Recruteur — offre (posting) et stratégie de recherche                      */
/* -------------------------------------------------------------------------- */

function normalizePostingContent(content, { partial = false } = {}) {
  const title = String(content?.title || '').trim();
  const responsibilities = String(content?.responsibilities || '').trim();
  const profile = String(content?.profile || '').trim();
  const terms = String(content?.terms || '').trim();
  if (!partial) {
    if (!title) throw validationError("L'intitulé de l'offre est obligatoire.");
    if (!responsibilities) throw validationError('Les missions / responsabilités sont obligatoires.');
    if (!profile) throw validationError('Le profil recherché est obligatoire.');
    if (!terms) throw validationError("Les conditions (contrat, lieu, rémunération) sont obligatoires.");
  }
  return { title, responsibilities, profile, terms };
}

export function savePostingDraft({ id, content, actor }) {
  const who = requireRole(actor, 'posting.save');
  const rec = mustFindRec(id);
  if (rec.currentStep !== 3) {
    throw stateError("L'offre se rédige à l'étape 3 (Profil, offre & grille).");
  }
  if (rec.status !== 'progress') {
    throw stateError("L'offre ne peut être modifiée que sur un recrutement en cours.");
  }
  const posting = rec.posting && rec.posting.status !== 'none' ? rec.posting : emptyPosting();
  if (['waiting', 'approved'].includes(posting.status)) {
    throw stateError(
      posting.status === 'waiting'
        ? "L'offre est en attente de validation DRH : elle ne peut plus être modifiée tant qu'elle n'est pas retournée."
        : "L'offre est déjà approuvée par la DRH.",
    );
  }
  const cleanContent = normalizePostingContent(content, { partial: true });
  const match = String(posting.version || '').match(/^v0\.(\d+)$/);
  const version = `v0.${(match ? Number(match[1]) : 0) + 1}`;
  const updated = {
    ...rec,
    posting: { ...posting, status: 'draft', version, content: cleanContent },
    updatedAt: todayIso(),
  };
  getState().recruitments = getState().recruitments.map((r) => (r.id === id ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId: id,
    action: `Brouillon d'offre enregistré (${version})`,
    before: posting.version ? `Offre ${posting.version} (${posting.status})` : 'Aucune offre',
    after: `Offre ${version} en brouillon`,
  });
  commit();
  return updated;
}

export function submitPosting({ id, content, actor }) {
  const who = requireRole(actor, 'posting.submit');
  const rec = mustFindRec(id);
  if (rec.currentStep !== 3) {
    throw stateError("L'offre se soumet à l'étape 3 (Profil, offre & grille).");
  }
  if (rec.status !== 'progress') {
    throw stateError("L'offre ne peut être soumise que sur un recrutement en cours.");
  }
  const posting = rec.posting || emptyPosting();
  if (posting.status === 'waiting') {
    throw stateError("L'offre est déjà en attente de validation par la DRH.");
  }
  if (posting.status === 'approved') {
    throw stateError("L'offre est déjà approuvée par la DRH.");
  }
  const cleanContent = normalizePostingContent(content ?? posting.content);
  const stamp = nowStamp();
  const round = (posting.versions || []).length;
  const version = `v1.${round}`;
  const roundEntry = {
    version,
    status: 'waiting',
    savedAt: stamp,
    savedBy: who.name,
    content: cleanContent,
    comment: '',
  };
  const updated = {
    ...rec,
    posting: {
      ...posting,
      status: 'waiting',
      version,
      content: cleanContent,
      submittedAt: stamp,
      submittedBy: who.name,
      reviewedAt: null,
      reviewedBy: null,
      drhComment: '',
      versions: [...(posting.versions || []), roundEntry],
    },
    currentActor: 'DRH',
    pendingSince: todayIso(),
    updatedAt: todayIso(),
  };
  getState().recruitments = getState().recruitments.map((r) => (r.id === id ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId: id,
    action: `Soumission de l'offre ${version} à la validation DRH`,
    before: posting.version ? `Offre ${posting.version} (${posting.status})` : 'Aucune offre',
    after: `Offre ${version} en attente de validation DRH`,
  });
  commit();
  return updated;
}

export function reviewPosting({ id, decision, comment, actor }) {
  const who = requireRole(actor, 'posting.review');
  const rec = mustFindRec(id);
  const posting = rec.posting;
  if (!posting || posting.status !== 'waiting') {
    throw stateError("Aucune offre n'est en attente de validation DRH pour ce recrutement.");
  }
  const stamp = nowStamp();
  const today = todayIso();
  const roundEntry = (posting.versions || [])[posting.versions.length - 1];
  let updated;

  if (decision === 'approve') {
    const cleanComment = String(comment || '').trim() || 'Offre validée.';
    const versions = (posting.versions || []).map((v, index) =>
      index === posting.versions.length - 1 ? { ...v, status: 'approved', comment: cleanComment } : v,
    );
    updated = {
      ...rec,
      posting: {
        ...posting,
        status: 'approved',
        reviewedAt: stamp,
        reviewedBy: who.name,
        drhComment: cleanComment,
        versions,
      },
      pendingSince: today,
      updatedAt: today,
    };
    if (updated.gridLocked && updated.currentStep === 3) {
      maybeAdvanceFromStep3(updated);
    } else if (updated.currentStep === 3) {
      updated.currentActor = 'Responsable · Recruteur';
    }
  } else if (decision === 'return') {
    const cleanComment = requireText(
      comment,
      "Précisez les corrections attendues (commentaire obligatoire pour retourner l'offre).",
    );
    const versions = (posting.versions || []).map((v, index) =>
      index === posting.versions.length - 1 ? { ...v, status: 'returned', comment: cleanComment } : v,
    );
    updated = {
      ...rec,
      posting: {
        ...posting,
        status: 'returned',
        reviewedAt: stamp,
        reviewedBy: who.name,
        drhComment: cleanComment,
        versions,
      },
      currentActor: 'Recruteur',
      pendingSince: today,
      updatedAt: today,
    };
  } else {
    throw validationError('Décision inconnue : utilisez « approve » ou « return ».');
  }

  getState().recruitments = getState().recruitments.map((r) => (r.id === id ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.DRH],
    recruitmentId: id,
    action:
      decision === 'approve'
        ? `Validation DRH de l'offre ${posting.version}`
        : `Retour de l'offre ${posting.version} au recruteur`,
    before: `Offre ${posting.version} (${posting.status}) — ${roundEntry?.savedBy || posting.submittedBy || '—'}`,
    after:
      decision === 'approve'
        ? `Offre ${posting.version} approuvée${updated.currentStep === 4 ? ' — passage à l’étape 4 (stratégie)' : ' — en attente de verrouillage de la grille'}`
        : `Offre ${posting.version} retournée : ${updated.posting.drhComment}`,
  });
  commit();
  return updated;
}

/** Alias historiques */
export const saveOfferDraft = savePostingDraft;

export function submitOfferStrategy({ id, summary = '', channels, actor }) {
  const who = requireRole(actor, 'strategy.submit');
  const rec = mustFindRec(id);
  if (rec.currentStep !== 4) {
    throw stateError(
      rec.currentStep < 4
        ? "La stratégie de recherche se propose à l'étape 4, une fois l'offre approuvée et la grille verrouillée."
        : "La stratégie de recherche a déjà été validée : le recrutement est passé à l'étape 5.",
    );
  }
  if (!Array.isArray(channels) || channels.length === 0) {
    throw validationError('Sélectionnez au moins un canal de recherche.');
  }
  const cleanChannels = channels.map((channel, index) => {
    const name = String(channel?.name || '').trim();
    if (!name) throw validationError(`Canal n°${index + 1} : le nom est obligatoire.`);
    const justification = String(channel?.justification || '').trim();
    if (!justification) {
      throw validationError(`Canal « ${name} » : la justification est obligatoire.`);
    }
    return { name, justification };
  });
  const strategy = rec.strategy && rec.strategy.status !== 'none' ? rec.strategy : emptyStrategy();
  if (strategy.status === 'waiting') {
    throw stateError('La stratégie est déjà en attente de validation DRH.');
  }
  if (strategy.status === 'accepted') {
    throw stateError('La stratégie est déjà validée par la DRH.');
  }
  const stamp = nowStamp();
  const today = todayIso();
  const round = (strategy.versions || []).length;
  const version = `v1.${round}`;
  const roundEntry = {
    version,
    status: 'waiting',
    savedAt: stamp,
    savedBy: who.name,
    channels: cleanChannels,
    summary: String(summary || '').trim(),
    comment: '',
  };
  const updated = {
    ...rec,
    strategy: {
      ...strategy,
      status: 'waiting',
      version,
      channels: cleanChannels,
      summary: roundEntry.summary,
      submittedAt: stamp,
      submittedBy: who.name,
      reviewedAt: null,
      reviewedBy: null,
      drhComment: '',
      versions: [...(strategy.versions || []), roundEntry],
    },
    currentStep: 4,
    currentActor: 'DRH',
    pendingSince: today,
    updatedAt: today,
  };
  getState().recruitments = getState().recruitments.map((r) => (r.id === id ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId: id,
    action: `Soumission de la stratégie de recherche ${version} (${cleanChannels.length} canal/canaux) à la validation DRH`,
    before: strategy.version ? `Stratégie ${strategy.version} (${strategy.status})` : 'Aucune stratégie',
    after: `Stratégie ${version} en attente de validation DRH`,
  });
  commit();
  return updated;
}

export const submitStrategy = submitOfferStrategy;

export function reviewStrategy({ id, decision, comment, actor }) {
  const who = requireRole(actor, 'strategy.review');
  const rec = mustFindRec(id);
  const strategy = rec.strategy;
  if (!strategy || strategy.status !== 'waiting') {
    throw stateError("Aucune stratégie de recherche n'est en attente de validation DRH.");
  }
  const stamp = nowStamp();
  const today = todayIso();
  const lastIndex = (strategy.versions || []).length - 1;
  let updated;

  if (decision === 'approve') {
    const cleanComment = String(comment || '').trim() || 'Stratégie validée.';
    const versions = (strategy.versions || []).map((v, index) =>
      index === lastIndex ? { ...v, status: 'accepted', comment: cleanComment } : v,
    );
    updated = {
      ...rec,
      strategy: {
        ...strategy,
        status: 'accepted',
        reviewedAt: stamp,
        reviewedBy: who.name,
        drhComment: cleanComment,
        versions,
      },
      currentStep: 5,
      status: 'progress',
      currentActor: 'Recruteur',
      pendingSince: today,
      updatedAt: today,
    };
  } else if (decision === 'return') {
    const cleanComment = requireText(
      comment,
      'Précisez les ajustements attendus (commentaire obligatoire pour retourner la stratégie).',
    );
    const versions = (strategy.versions || []).map((v, index) =>
      index === lastIndex ? { ...v, status: 'returned', comment: cleanComment } : v,
    );
    updated = {
      ...rec,
      strategy: {
        ...strategy,
        status: 'returned',
        reviewedAt: stamp,
        reviewedBy: who.name,
        drhComment: cleanComment,
        versions,
      },
      currentStep: 4,
      currentActor: 'Recruteur',
      pendingSince: today,
      updatedAt: today,
    };
  } else {
    throw validationError('Décision inconnue : utilisez « approve » ou « return ».');
  }

  getState().recruitments = getState().recruitments.map((r) => (r.id === id ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.DRH],
    recruitmentId: id,
    action:
      decision === 'approve'
        ? `Validation DRH de la stratégie de recherche ${strategy.version}`
        : `Retour de la stratégie ${strategy.version} au recruteur`,
    before: `Stratégie ${strategy.version} (${strategy.status})`,
    after:
      decision === 'approve'
        ? `Stratégie ${strategy.version} validée — passage à l'étape 5 (Réception des candidatures)`
        : `Stratégie ${strategy.version} retournée : ${updated.strategy.drhComment}`,
  });
  commit();
  return updated;
}

/* -------------------------------------------------------------------------- */
/* Décision finale (étape 9) : accord conjoint DRH + Responsable              */
/* -------------------------------------------------------------------------- */

function assertDecisionWorkspace(rec, { requireSummary = true } = {}) {
  if (['rejected', 'closed', 'accepted'].includes(rec.status)) {
    throw stateError('Ce recrutement est clôturé : la décision finale ne peut plus être modifiée.');
  }
  if (rec.currentStep !== 9) {
    throw stateError(
      "La décision finale intervient à l'étape 9, après transmission de la synthèse comparative par le recruteur.",
    );
  }
  if (requireSummary && rec.summary?.status !== 'submitted') {
    throw stateError(
      "La synthèse comparative du recruteur doit être transmise avant toute décision finale.",
    );
  }
  if (rec.finalDecision?.status === 'recorded') {
    throw stateError('La décision finale a déjà été enregistrée par la DRH.');
  }
}

function assertFinalChoice(rec, candidateId) {
  if (candidateId === NO_CANDIDATE) return NO_CANDIDATE;
  const cand = mustFindCand(candidateId);
  if (cand.recruitmentId !== rec.id) {
    throw validationError("Ce candidat n'appartient pas à ce recrutement.");
  }
  if (cand.stage !== 'finalist') {
    throw stateError(
      `Seul un candidat finaliste (étape 8) ou l'option « aucun candidat » peut faire l'objet de la décision finale (statut actuel : ${cand.stage}).`,
    );
  }
  return candidateId;
}

export function proposeFinalDecision({ id, candidateId, note, actor }) {
  const who = requireRole(actor, 'decision.propose');
  const rec = mustFindRec(id);
  assertDecisionWorkspace(rec);
  const choice = assertFinalChoice(rec, candidateId);
  const cleanNote = requireText(note, 'Argumentez votre proposition de décision finale (note obligatoire).');
  const stamp = nowStamp();
  const today = todayIso();
  const fd = rec.finalDecision;
  const previousStatus = computeDecisionStatus(fd);
  const candidates = getState().candidates.filter((c) => c.recruitmentId === rec.id);
  const choiceLabel = getDecisionChoiceLabel(choice, candidates);

  let nextFd = {
    ...fd,
    drhVote: choice,
    drhNote: cleanNote,
    drhProposedAt: stamp,
    history: [
      ...(fd.history || []),
      {
        date: stamp,
        actor: who.name,
        role: 'DRH',
        action: fd.responsableVote ? 'Proposition de décision finale (pour accord conjoint)' : 'Proposition de décision finale',
        choice,
        choiceLabel,
        note: cleanNote,
      },
    ],
  };
  const nextStatus = computeDecisionStatus(nextFd);
  nextFd = { ...nextFd, status: nextStatus };

  const updated = {
    ...rec,
    finalDecision: nextFd,
    currentActor: nextStatus === 'agreed' ? 'DRH (enregistrement)' : nextStatus === 'disagreement' ? 'DRH · Responsable' : 'Responsable',
    pendingSince: today,
    updatedAt: today,
  };
  getState().recruitments = getState().recruitments.map((r) => (r.id === id ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.DRH],
    recruitmentId: id,
    action: `Proposition de décision finale (DRH) : ${choiceLabel}`,
    before: `Décision ${previousStatus} — ${FINAL_DECISION_STATUSES[previousStatus].label}${fd.drhVote ? ` (proposition précédente : ${getDecisionChoiceLabel(fd.drhVote, candidates)})` : ''}`,
    after: `Décision ${nextStatus} — ${FINAL_DECISION_STATUSES[nextStatus].label}. Note DRH : ${cleanNote}`,
  });
  commit();
  return updated;
}

export function voteFinalDecision({ id, candidateId, note, actor }) {
  const who = requireRole(actor, 'decision.approve');
  const rec = mustFindRec(id);
  assertDecisionWorkspace(rec);
  const fd = rec.finalDecision;
  const requestedChoice =
    candidateId || (!fd.drhVote ? null : fd.drhVote);
  if (!requestedChoice) {
    throw validationError(
      "La DRH n'a pas encore proposé de candidat : indiquez explicitement le finaliste que vous approuvez (ou « aucun candidat »).",
    );
  }
  const choice = assertFinalChoice(rec, requestedChoice);
  const cleanNote = requireText(
    note,
    "Argumentez votre avis (note obligatoire : approbation de la proposition ou motivation de votre choix).",
  );
  const stamp = nowStamp();
  const today = todayIso();
  const previousStatus = computeDecisionStatus(fd);
  const candidates = getState().candidates.filter((c) => c.recruitmentId === rec.id);
  const choiceLabel = getDecisionChoiceLabel(choice, candidates);

  let historyAction;
  if (!fd.drhVote) historyAction = 'Avis favorable du Responsable (en attente de la proposition DRH)';
  else if (fd.drhVote === choice) historyAction = 'Approbation par le Responsable de la proposition DRH';
  else historyAction = 'Désaccord : le Responsable propose un autre choix que la DRH';

  let nextFd = {
    ...fd,
    responsableVote: choice,
    responsableNote: cleanNote,
    responsableVotedAt: stamp,
    history: [
      ...(fd.history || []),
      {
        date: stamp,
        actor: who.name,
        role: 'Responsable',
        action: historyAction,
        choice,
        choiceLabel,
        note: cleanNote,
      },
    ],
  };
  const nextStatus = computeDecisionStatus(nextFd);
  nextFd = { ...nextFd, status: nextStatus };

  const updated = {
    ...rec,
    finalDecision: nextFd,
    currentActor: nextStatus === 'agreed' ? 'DRH (enregistrement)' : nextStatus === 'disagreement' ? 'DRH · Responsable' : 'DRH',
    pendingSince: today,
    updatedAt: today,
  };
  getState().recruitments = getState().recruitments.map((r) => (r.id === id ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RESPONSABLE],
    recruitmentId: id,
    action: `Avis final du Responsable : ${choiceLabel} — ${historyAction}`,
    before: `Décision ${previousStatus} — ${FINAL_DECISION_STATUSES[previousStatus].label}`,
    after: `Décision ${nextStatus} — ${FINAL_DECISION_STATUSES[nextStatus].label}. Note Responsable : ${cleanNote}`,
  });
  commit();
  return updated;
}

export const approveFinalDecision = voteFinalDecision;

export function recordFinalDecision({ id, note = '', actor }) {
  const who = requireRole(actor, 'decision.record');
  const rec = mustFindRec(id);
  assertDecisionWorkspace(rec);
  const fd = rec.finalDecision;
  const status = computeDecisionStatus(fd);
  if (status === 'disagreement') {
    throw stateError(
      "Désaccord entre la DRH et le Responsable : aucune décision ne peut être enregistrée. La DRH doit proposer un choix consensuel ou demander une évaluation complémentaire.",
    );
  }
  if (status !== 'agreed') {
    throw stateError(
      `Accord conjoint incomplet (${FINAL_DECISION_STATUSES[status].label}) : la décision ne peut être enregistrée qu'après l'approbation de la DRH et du Responsable sur le même choix.`,
    );
  }
  const choice = fd.drhVote;
  const stamp = nowStamp();
  const today = todayIso();
  const candidates = getState().candidates.filter((c) => c.recruitmentId === rec.id);
  const choiceLabel = getDecisionChoiceLabel(choice, candidates);
  const officialNote =
    String(note || '').trim() ||
    fd.drhNote ||
    'Décision finale enregistrée après accord conjoint DRH / Responsable.';
  const finalStatus = choice === NO_CANDIDATE ? 'closed' : 'accepted';
  const outcomeTemplate = EMAIL_TEMPLATES.find((t) => t.id === 'outcome');

  // Mise à jour de chaque candidature concernée (règle 11 : statut & historique propres)
  const closeableStages = [
    'received',
    'incomplete',
    'review',
    'shortlisted',
    'interview',
    'evaluated',
    'finalist',
  ];
  const touched = [];
  candidates.forEach((cand) => {
    if (!closeableStages.includes(cand.stage)) return;
    const isChosen = choice !== NO_CANDIDATE && cand.id === choice;
    const nextStage = isChosen ? 'selected' : 'not_selected';
    const reason = isChosen
      ? `Décision finale conjointe : candidature retenue (${choiceLabel}).`
      : choice === NO_CANDIDATE
        ? 'Décision finale conjointe : aucun candidat retenu pour ce poste.'
        : `Décision finale conjointe : candidature non retenue (choix : ${choiceLabel}).`;
    cand.stage = nextStage;
    cand.rejectionCode = isChosen ? '' : 'other';
    cand.rejectionReason = isChosen ? '' : reason;
    pushCandidateHistory(cand, { actor: who.name, stage: nextStage, reason });
    addEmailLog({
      candidateName: cand.name,
      candidateEmail: cand.email,
      recruitmentId: rec.id,
      recruitmentTitle: rec.title,
      template: 'Issue finale de candidature',
      subject: isChosen
        ? `Doxa — Votre candidature est retenue (${rec.title})`
        : `Doxa — Issue de votre candidature (${rec.title})`,
      body: isChosen
        ? `Bonjour ${cand.name}, nous avons le plaisir de vous informer que votre candidature est retenue pour le poste « ${rec.title} ». Le service RH vous contactera pour la suite.`
        : `Bonjour ${cand.name}, ${outcomeTemplate?.body?.split('\n\n').slice(1, 2).join(' ') || 'Après notre processus de décision, votre candidature n’a pas été retenue pour ce poste.'}`,
      trigger: 'Décision finale enregistrée',
    });
    touched.push(cand.name);
  });
  getState().candidates = [...getState().candidates];

  const updated = {
    ...rec,
    status: finalStatus,
    currentActor: 'Clôturé',
    finalDecision: {
      ...fd,
      status: 'recorded',
      chosenCandidateId: choice,
      officialNote,
      recordedAt: stamp,
      recordedBy: who.name,
      history: [
        ...(fd.history || []),
        {
          date: stamp,
          actor: who.name,
          role: 'DRH',
          action: 'Enregistrement officiel de la décision finale (après accord conjoint)',
          choice,
          choiceLabel,
          note: officialNote,
        },
      ],
    },
    pendingSince: today,
    updatedAt: today,
  };
  getState().recruitments = getState().recruitments.map((r) => (r.id === id ? updated : r));

  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.DRH],
    recruitmentId: id,
    action: `Enregistrement officiel de la décision finale : ${choiceLabel}`,
    before: `Accord conjoint DRH (${getDecisionChoiceLabel(fd.drhVote, candidates)}) + Responsable (${getDecisionChoiceLabel(fd.responsableVote, candidates)})`,
    after: `Recrutement ${finalStatus === 'closed' ? 'clôturé sans candidat retenu (NO_CANDIDATE)' : `pourvu — ${choiceLabel} retenue`}. Candidatures mises à jour : ${touched.length} (${touched.join(', ') || 'aucune'}). Notes : ${officialNote}`,
  });
  commit();
  return updated;
}

export function requestAdditionalEvaluation({ id, reason, actor }) {
  const who = requireRole(actor, 'decision.additional_evaluation');
  const rec = mustFindRec(id);
  assertDecisionWorkspace(rec, { requireSummary: false });
  const cleanReason = requireText(
    reason,
    'Un motif est obligatoire pour demander une évaluation complémentaire.',
  );
  const stamp = nowStamp();
  const today = todayIso();
  const fd = rec.finalDecision;
  const previousStatus = computeDecisionStatus(fd);
  const maxRound = getState()
    .interviews.filter((i) => i.recruitmentId === id)
    .reduce((max, i) => Math.max(max, Number(i.round) || 1), 1);
  const nextRound = maxRound + 1;
  const previousAdditional = rec.additionalEvaluation;

  const updated = {
    ...rec,
    currentStep: 6,
    status: 'progress',
    currentActor: 'Évaluateur interne',
    pendingSince: today,
    updatedAt: today,
    additionalEvaluation: {
      status: 'requested',
      reason: cleanReason,
      requestedBy: who.name,
      requestedAt: stamp,
      round: nextRound,
      history: [
        ...(previousAdditional?.history || []),
        { date: stamp, actor: who.name, reason: cleanReason, round: nextRound },
      ],
    },
    finalDecision: {
      ...emptyFinalDecision(),
      history: [
        ...(fd.history || []),
        {
          date: stamp,
          actor: who.name,
          role: 'DRH',
          action: 'Demande d’évaluation complémentaire (retour à l’étape 6)',
          choice: ADDITIONAL_EVALUATION,
          choiceLabel: `Tour d'évaluation complémentaire n°${nextRound}`,
          note: cleanReason,
        },
      ],
    },
  };

  getState().recruitments = getState().recruitments.map((r) => (r.id === id ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.DRH],
    recruitmentId: id,
    action: `Demande d'évaluation complémentaire (tour ${nextRound}) — retour à l'étape 6`,
    before: `Étape 9 — décision ${previousStatus} (${FINAL_DECISION_STATUSES[previousStatus].label})`,
    after: `Étape 6 (Présélection & plan d'évaluation) — évaluations et historique conservés, nouveau tour ${nextRound} à planifier. Motif : ${cleanReason}`,
  });
  commit();
  return updated;
}
