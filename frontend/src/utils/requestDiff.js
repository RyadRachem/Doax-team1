/** Request versions: French labels and the differences between two submitted snapshots. */
export const REASONS = { departure: 'Départ', new_position: 'Création de poste', workload: 'Surcroît d’activité', new_initiative: 'Nouveau projet' };
const CATEGORY = { must: 'Indispensable à l’arrivée', learnable: 'Acquérable après l’embauche', nice: 'Optionnelle' };
const LABELS = {
  title: 'Intitulé', reason: 'Motif', reason_details: 'Justification', start_date: 'Date de début',
  responsibilities: 'Missions', department: 'Département', experience: 'Expérience requise',
  additional_info: 'Informations complémentaires', languages: 'Langues', tools: 'Outils et technologies', positions: 'Postes',
};

export const frDay = (iso) => (iso && /^\d{4}-\d{2}-\d{2}/.test(iso)
  ? new Date(`${iso.slice(0, 10)}T00:00:00Z`).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })
  : iso || '');

const asText = (key, value) => {
  if (value == null || value === '' || (Array.isArray(value) && !value.length)) return '—';
  if (key === 'reason') return REASONS[value] || value;
  if (key === 'start_date') return frDay(value);
  if (key === 'positions') return value.map((p) => `${p.count || '?'} à ${p.location || '?'}`).join(' · ');
  if (Array.isArray(value)) return value.join(', ');
  return String(value);
};

/** Differences between two submitted versions (snapshots stored by the backend at each submission). */
export function diffSnapshots(before, after) {
  const changes = [];
  const same = (x) => JSON.stringify(x ?? null).replace(/[’']/g, "'");  // typographic apostrophes are not a change
  for (const key of Object.keys(LABELS)) {
    const a = same(before?.[key]);
    const b = same(after?.[key]);
    if (a !== b) changes.push({ key, label: LABELS[key], before: asText(key, before?.[key]), after: asText(key, after?.[key]) });
  }
  const norm = (s) => s.name.trim().toLowerCase();
  const old = new Map((before?.skills || []).map((s) => [norm(s), s]));
  const now = new Map((after?.skills || []).map((s) => [norm(s), s]));
  for (const [k, s] of now) {
    if (!old.has(k)) changes.push({ key: `skill+${k}`, label: 'Compétence ajoutée', before: '—', after: `${s.name} (${CATEGORY[s.category] || s.category})` });
    else if (old.get(k).category !== s.category) {
      changes.push({ key: `skill~${k}`, label: `Compétence « ${s.name} »`, before: CATEGORY[old.get(k).category] || old.get(k).category, after: CATEGORY[s.category] || s.category });
    }
  }
  for (const [k, s] of old) {
    if (!now.has(k)) changes.push({ key: `skill-${k}`, label: 'Compétence retirée', before: `${s.name} (${CATEGORY[s.category] || s.category})`, after: '—' });
  }
  return changes;
}

