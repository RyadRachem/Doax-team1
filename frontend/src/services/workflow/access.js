import { getState, commit, requireRole, nowStamp, todayIso, addDaysIso } from '../store.js';
import { ROLES, ROLE_LABELS } from '../../config/workflow.js';
import {
  audit,
  validationError,
  requireText,
  stateError,
  isIsoDate,
  forbiddenError,
} from './helpers.js';

/* -------------------------------------------------------------------------- */
/* Règles d'expiration (règle 12 : l'accès prend fin avec l'affectation)      */
/* -------------------------------------------------------------------------- */

export function isDelegationActive(delegation, referenceDate = todayIso()) {
  if (!delegation || delegation.active === false) return false;
  return String(delegation.endDate || '') >= referenceDate;
}

export function isAssignmentActive(assignment, referenceDate = todayIso()) {
  if (!assignment) return false;
  return assignment.startDate <= referenceDate && assignment.endDate >= referenceDate;
}

/* -------------------------------------------------------------------------- */
/* Délégations temporaires (DRH)                                               */
/* -------------------------------------------------------------------------- */

export function createDelegation({ fromUser, toUser, scope, endDate, actor }) {
  const who = requireRole(actor, 'assignment.manage');
  const target = getState().users.find((u) => u.name === toUser);
  if (!target) throw validationError('Sélectionnez un utilisateur interne connu pour la délégation.');
  const cleanScope = requireText(scope, 'Le périmètre de la délégation est obligatoire.');
  if (!isIsoDate(endDate)) throw validationError("Renseignez une date de fin valide pour la délégation.");
  if (endDate < todayIso()) throw validationError('La date de fin de la délégation ne peut pas être passée.');
  const id = `DEL-${Math.max(0, ...getState().delegations.map((d) => Number(String(d.id).replace(/\D/g, '')) || 0)) + 1}`;
  const delegation = {
    id,
    fromUser: fromUser || who.name,
    toUser: target.name,
    scope: cleanScope,
    endDate,
    active: true,
    createdAt: nowStamp(),
  };
  getState().delegations = [delegation, ...getState().delegations];
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.DRH],
    recruitmentId: 'Accès',
    action: `Délégation temporaire ${id} accordée à ${target.name} (${cleanScope})`,
    before: `Aucune délégation pour ${target.name} sur ce périmètre`,
    after: `Délégation active jusqu'au ${endDate} — expiration automatique de l'accès à cette date`,
  });
  commit();
  return delegation;
}

export function revokeDelegation(idOrPayload, maybeActor) {
  const id = typeof idOrPayload === 'string' ? idOrPayload : idOrPayload?.id;
  const actor = typeof idOrPayload === 'string' ? maybeActor : idOrPayload?.actor;
  const who = requireRole(actor, 'assignment.manage');
  const delegation = getState().delegations.find((d) => d.id === id);
  if (!delegation) throw stateError('Délégation introuvable.');
  if (!isDelegationActive(delegation)) {
    throw stateError("Cette délégation n'est déjà plus active.");
  }
  delegation.active = false;
  delegation.revokedAt = nowStamp();
  delegation.revokedBy = who.name;
  getState().delegations = [...getState().delegations];
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.DRH],
    recruitmentId: 'Accès',
    action: `Révocation immédiate de la délégation ${delegation.id} (${delegation.toUser})`,
    before: `Délégation active jusqu'au ${delegation.endDate} — ${delegation.scope}`,
    after: 'Délégation révoquée — accès expiré immédiatement',
  });
  commit();
  return delegation;
}

/* -------------------------------------------------------------------------- */
/* Affectations aux recrutements (DRH)                                         */
/* -------------------------------------------------------------------------- */

export function saveAssignment({
  id,
  recruitmentId,
  userName,
  role,
  startDate,
  endDate,
  note = '',
  actor,
}) {
  const who = requireRole(actor, 'assignment.manage');
  const rec = getState().recruitments.find((r) => r.id === recruitmentId);
  if (!rec) throw validationError('Sélectionnez un recrutement existant.');
  const user = getState().users.find((u) => u.name === userName);
  if (!user) throw validationError('Sélectionnez un utilisateur interne connu.');
  if (!isIsoDate(startDate) || !isIsoDate(endDate)) {
    throw validationError('Renseignez des dates de début et de fin valides.');
  }
  if (endDate < startDate) {
    throw validationError("La date de fin d'affectation doit être postérieure ou égale à la date de début.");
  }
  const cleanRole = role || ROLE_LABELS[user.role];
  const existing = id ? getState().assignments.find((a) => a.id === id) : null;
  if (id && !existing) throw stateError('Affectation introuvable.');

  let saved;
  if (existing) {
    saved = {
      ...existing,
      recruitmentId: rec.id,
      userName: user.name,
      role: cleanRole,
      startDate,
      endDate,
      note: String(note || '').trim(),
    };
    getState().assignments = getState().assignments.map((a) => (a.id === id ? saved : a));
  } else {
    const nextId = `ASG-${Math.max(0, ...getState().assignments.map((a) => Number(String(a.id).replace(/\D/g, '')) || 0)) + 1}`;
    saved = {
      id: nextId,
      recruitmentId: rec.id,
      userName: user.name,
      role: cleanRole,
      startDate,
      endDate,
      note: String(note || '').trim(),
    };
    getState().assignments = [...getState().assignments, saved];
  }
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.DRH],
    recruitmentId: rec.id,
    action: existing
      ? `Mise à jour de l'affectation ${saved.id} de ${saved.userName} (${saved.role})`
      : `Nouvelle affectation ${saved.id} : ${saved.userName} (${saved.role})`,
    before: existing
      ? `${existing.startDate} → ${existing.endDate}${existing.note ? ` — ${existing.note}` : ''}`
      : 'Aucune affectation',
    after: `${saved.startDate} → ${saved.endDate}. Accès limité à la mission et expirant automatiquement après le ${saved.endDate}${saved.note ? ` — ${saved.note}` : ''}`,
  });
  commit();
  return saved;
}

export function endAssignment({ id, actor }) {
  const who = requireRole(actor, 'assignment.manage');
  const existing = getState().assignments.find((a) => a.id === id);
  if (!existing) throw stateError('Affectation introuvable.');
  if (!isAssignmentActive(existing)) {
    throw stateError("Cette affectation n'est déjà plus active.");
  }
  const today = todayIso();
  const yesterday = addDaysIso(today, -1);
  const endDate = yesterday;
  const startDate = existing.startDate > endDate ? endDate : existing.startDate;
  const saved = { ...existing, startDate, endDate, endedAt: nowStamp(), endedBy: who.name };
  getState().assignments = getState().assignments.map((a) => (a.id === id ? saved : a));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.DRH],
    recruitmentId: existing.recruitmentId,
    action: `Fin d'affectation ${existing.id} de ${existing.userName} (${existing.role})`,
    before: `Affectation active jusqu'au ${existing.endDate}`,
    after: `Affectation clôturée au ${endDate} — accès expiré immédiatement`,
  });
  commit();
  return saved;
}

/* -------------------------------------------------------------------------- */
/* Utilisateurs & rôles (DRH)                                                  */
/* -------------------------------------------------------------------------- */

export function updateUserRole({ userId, role, jobTitle, actor }) {
  const who = requireRole(actor, 'users.manage');
  const user = getState().users.find((u) => u.id === userId);
  if (!user) throw stateError('Utilisateur introuvable.');
  if (!Object.values(ROLES).includes(role)) throw validationError('Rôle interne inconnu.');
  if (user.id === who.id && role !== user.role) {
    throw forbiddenError('Vous ne pouvez pas modifier votre propre rôle DRH.');
  }
  const before = `${ROLE_LABELS[user.role]}${user.jobTitle ? ` — ${user.jobTitle}` : ''}`;
  user.role = role;
  if (jobTitle !== undefined) user.jobTitle = String(jobTitle || '').trim();
  getState().users = [...getState().users];
  getState().assignments = getState().assignments.map((a) =>
    a.userName === user.name ? { ...a, role: ROLE_LABELS[role] } : a,
  );
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.DRH],
    recruitmentId: 'Utilisateurs',
    action: `Mise à jour des accès de ${user.name}`,
    before,
    after: `${ROLE_LABELS[role]}${user.jobTitle ? ` — ${user.jobTitle}` : ''}`,
  });
  commit();
  return user;
}
