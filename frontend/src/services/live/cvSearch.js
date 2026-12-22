/* Recruiter CV evidence search (live only). The agent asks the backend for the user's scope on every call
   (GET /requests/{id}/agent-access); nothing here decides what may be read. */
import { agent, backend } from '../agentApi.js';

export const EVIDENCE_KIND = {
  professional: 'Expérience professionnelle',
  internship: 'Stage',
  academic: 'Projet académique',
  certification: 'Certification',
  training: 'Formation',
  mention: 'Simple mention',
};

// "missing" means the CV does not document it: never "absent" or "does not know".
export const CHECK_STATUS = {
  met: { label: 'Documenté', tone: 'accepted' },
  weak: { label: 'Preuve partielle', tone: 'waiting' },
  missing: { label: 'Non documenté dans le CV', tone: 'neutral' },
  review: { label: 'À vérifier manuellement', tone: 'waiting' },
  conflict: { label: 'Contredit un critère exclu', tone: 'rejected' },
};

export const CV_REASON = {
  unsupported_format: 'format non pris en charge (PDF uniquement)',
  download_failed: 'téléchargement impossible',
  encrypted: 'PDF protégé par mot de passe',
  invalid_pdf: 'PDF illisible', invalid_header: 'PDF illisible', invalid_extension: 'format non pris en charge',
  too_large: 'fichier trop volumineux', oversize_scan: 'scan trop volumineux', oversize_text: 'texte trop long',
  no_readable_text: 'aucun texte lisible (scan sans OCR)', ocr_unavailable: 'OCR indisponible',
  no_indexable_passages: 'aucun passage exploitable', digest_mismatch: 'fichier modifié pendant le transfert',
  processing_failed: 'échec du traitement',
};

export const cvSearchStatus = (requestId) => agent(`/cv-search/${encodeURIComponent(requestId)}`);
export const cvSearchSync = (requestId) => agent(`/cv-search/${encodeURIComponent(requestId)}/sync`, {});

export function searchEvidence({ requestId, question }) {
  return agent('/evidence/agent/evidence', { request_id: requestId, question, tool: 'search_cvs' });
}

export function explainGaps({ requestId, applicationId, question }) {
  return agent('/evidence/agent/evidence', {
    request_id: requestId, question, tool: 'why_not', application_id: applicationId,
  });
}

/** Question the evidence search understands, from the chosen job skills. */
export function questionFor(skills) {
  return skills.length ? `Qui a utilisé ${skills.join(' et ')} ?` : '';
}

const fold = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();

/**
 * The manager's requirements for this job, limited to the skills the search can verify in a CV:
 * indispensables stay required; apprenables and appréciées only rank the CVs (a plus, never a filter).
 */
export function requirementGroups(rec, searchable) {
  const known = new Map((searchable || []).map((s) => [fold(s), s]));
  const pick = (tiers) => (rec?.skills || [])
    .filter((s) => tiers.includes(s.tier))
    .map((s) => known.get(fold(s.name)))
    .filter(Boolean);
  const must = [...new Set(pick(['must_have']))];
  const plus = [...new Set(pick(['learnable', 'nice_to_have']))].filter((s) => !must.includes(s));
  const unverifiable = (rec?.skills || []).filter((s) => !known.has(fold(s.name))).map((s) => s.name);
  return { must, plus, unverifiable };
}

/** "Python et FastAPI indispensables ; Docker un plus": the priority words the agent's parser reads. */
export function requirementsQuestion({ must, plus }) {
  const parts = [];
  if (must.length) parts.push(`${must.join(' et ')} ${must.length > 1 ? 'indispensables' : 'indispensable'}`);
  if (plus.length) parts.push(`${plus.join(' et ')} un plus`);
  return parts.join(' ; ');
}

/** Opens the candidate's CV in a new tab, read with the user's own session. */
export async function openCv(applicationId) {
  const tab = window.open('', '_blank');
  try {
    const app = await backend(`/applications/${encodeURIComponent(applicationId)}`);
    const doc = (app.documents || []).find((d) => d.doc_type === 'cv');
    if (!doc) throw new Error('Aucun CV dans ce dossier.');
    const blob = await backend(`/applications/${encodeURIComponent(applicationId)}/documents/${encodeURIComponent(doc.id)}/content`, { as: 'blob' });
    const url = URL.createObjectURL(blob);
    if (tab) tab.location.href = url;
    else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) {
    if (tab) tab.close();
    throw error;
  }
}

/** Per-application processing state for display. */
export function cvState(app) {
  const docs = app?.documents || [];
  if (!docs.length) return { key: 'pending', label: 'CV non analysé' };
  const failed = docs.find((d) => d.status === 'failed');
  if (failed) return { key: 'failed', label: `Analyse impossible : ${CV_REASON[failed.reason] || CV_REASON.processing_failed}` };
  return { key: 'indexed', label: 'CV analysé' };
}
