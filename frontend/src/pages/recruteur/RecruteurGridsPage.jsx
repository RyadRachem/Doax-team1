import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowRight, Lock, Plus, Save, Trash2, Users } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { SKILL_TIER_KEYS } from '../../config/workflow.js';
import { updateEvaluationGrid, useRecruitmentStore } from '../../services/recruitmentService.js';

/*
 * Stage 3, recruiter: once HR approves the request, the assigned recruiter turns the manager's
 * requirements into the weighted evaluation grid. The offer is then written from it, and the CVs
 * received are filtered by the same requirements (Candidatures).
 */

const TIERS = ['must_have', 'learnable', 'nice_to_have'];
const SHARE = { must_have: 3, learnable: 2, nice_to_have: 1 };
const fold = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();

/** First proposal: the manager's skills weighted by tier (indispensable 3, apprenable 2, souhaitable 1), total 100. */
function proposal(rec) {
  const skills = [...(rec.skills || [])].sort((a, b) => TIERS.indexOf(a.tier) - TIERS.indexOf(b.tier));
  const total = skills.reduce((n, s) => n + (SHARE[s.tier] || 1), 0);
  if (!total) return [];
  const rows = skills.map((s) => ({
    name: s.name, weight: Math.max(1, Math.floor(((SHARE[s.tier] || 1) * 100) / total)),
  }));
  rows[0].weight += 100 - rows.reduce((n, r) => n + r.weight, 0);
  return rows;
}

/** The current grid's criteria, else the proposal built from the manager's requirements. */
function savedRows(rec) {
  const current = rec.gridVersions?.[0];
  if (current?.skills?.length) return current.skills.map((s) => ({ name: s.name, weight: Number(s.weight) || 0 }));
  return proposal(rec);
}

export default function RecruteurGridsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { recruitments } = useRecruitmentStore();
  const jobs = recruitments.filter((r) => !r.backendStatus || ['approved', 'closed'].includes(r.backendStatus));
  const [selectedId, setSelectedId] = useState(params.get('id') || '');
  const [drafts, setDrafts] = useState({});
  const [reasons, setReasons] = useState({});
  const [newName, setNewName] = useState('');
  const [saving, setSaving] = useState(false);

  const rec = jobs.find((r) => r.id === selectedId) ?? jobs.find((r) => !r.gridVersion) ?? jobs[0];
  if (!rec) {
    return (
      <div className="rc-page">
        <EmptyState
          title="Aucun recrutement à préparer"
          description="Dès que la DRH approuve une demande et vous l'affecte, sa grille d'évaluation se construit ici."
        />
      </div>
    );
  }

  const tierOf = new Map((rec.skills || []).map((s) => [fold(s.name), s.tier]));
  const rows = drafts[rec.id] ?? savedRows(rec);
  const reason = reasons[rec.id] ?? '';
  const kept = rows.filter((r) => Number(r.weight) > 0);
  const total = kept.reduce((n, r) => n + Number(r.weight || 0), 0);
  const closed = rec.backendStatus === 'closed';
  const locked = Boolean(rec.gridLocked);
  const hasGrid = Boolean(rec.gridVersion);
  const byTier = Object.fromEntries(TIERS.map((t) => [t, (rec.skills || []).filter((s) => s.tier === t).map((s) => s.name)]));

  function edit(next) {
    setDrafts((prev) => ({ ...prev, [rec.id]: next }));
  }

  function setWeight(index, value) {
    const weight = Math.max(0, Math.min(100, Math.round(Number(value) || 0)));
    edit(rows.map((r, i) => (i === index ? { ...r, weight } : r)));
  }

  function addCriterion() {
    const name = newName.trim();
    if (!name) return;
    if (rows.some((r) => fold(r.name) === fold(name))) {
      showToast({ message: `« ${name} » est déjà dans la grille.`, tone: 'error' });
      return;
    }
    edit([...rows, { name, weight: 10 }]);
    setNewName('');
  }

  async function save() {
    if (!kept.length) {
      showToast({ message: 'Gardez au moins un critère avec un poids supérieur à 0.', tone: 'error' });
      return;
    }
    if (total !== 100) {
      showToast({ message: `La somme des poids doit être égale à 100 % (actuellement ${total} %).`, tone: 'error' });
      return;
    }
    if (locked && !reason.trim()) {
      showToast({ message: 'La grille est verrouillée : indiquez le motif de la nouvelle version.', tone: 'error' });
      return;
    }
    setSaving(true);
    try {
      await updateEvaluationGrid({ id: rec.id, skills: kept, changeNote: locked ? reason : '', actor: user, lockGrid: false });
      setDrafts((prev) => ({ ...prev, [rec.id]: undefined }));
      setReasons((prev) => ({ ...prev, [rec.id]: '' }));
      showToast({
        message: locked
          ? `Nouvelle version de la grille enregistrée pour « ${rec.title} ».`
          : `Grille enregistrée pour « ${rec.title} ». Étape suivante : l'offre d'emploi.`,
        tone: 'success',
      });
    } catch (err) {
      showToast({ message: err?.message || "Impossible d'enregistrer la grille.", tone: 'error' });
    } finally {
      setSaving(false);
    }
  }

  const postingApproved = rec.posting?.status === 'approved';

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Grilles d&apos;évaluation</h1>
          <p className="rc-page-header__subtitle">
            Après l&apos;approbation de la DRH : les exigences du manager deviennent des critères pondérés (total
            100 %). L&apos;offre est rédigée à partir de cette grille, puis les CV reçus sont filtrés selon ces exigences.
          </p>
        </div>
      </div>

      <div className="rc-tabs">
        {jobs.map((r) => (
          <button
            key={r.id}
            type="button"
            className={`rc-tab ${r.id === rec.id ? 'rc-tab--active' : ''}`}
            onClick={() => setSelectedId(r.id)}
          >
            {r.title}
            {r.gridVersion ? '' : ' · à construire'}
          </button>
        ))}
      </div>

      <Card>
        <div className="rc-row-between" style={{ marginBottom: 'var(--space-4)' }}>
          <div className="rc-stack-sm">
            <div className="rc-row">
              <h2>{rec.title}</h2>
              <StatusBadge
                status={!hasGrid ? 'waiting' : locked ? 'accepted' : 'progress'}
                label={!hasGrid ? 'Grille à construire' : `${rec.gridVersion} · ${locked ? 'verrouillée' : 'modifiable'}`}
              />
            </div>
            <p className="rc-muted">
              Demandé par {rec.requestedBy || 'le manager'} · Pondération retenue : <strong>{total} %</strong>
            </p>
          </div>
          {locked ? (
            <span className="rc-pill">
              <Lock size={14} aria-hidden="true" />
              Verrouillée depuis la planification du premier entretien
            </span>
          ) : null}
        </div>

        <div className="rc-stack-sm" style={{ marginBottom: 'var(--space-4)' }}>
          <strong>Exigences du manager</strong>
          {TIERS.map((t) => (
            <div key={t} className="rc-row" style={{ flexWrap: 'wrap', gap: 'var(--space-2)' }}>
              <span className="rc-muted" style={{ minWidth: 220 }}>{SKILL_TIER_KEYS[t]}</span>
              {byTier[t].length ? byTier[t].map((name) => <span key={name} className="rc-pill">{name}</span>)
                : <span className="rc-muted">—</span>}
            </div>
          ))}
        </div>

        <div className="rc-stack">
          {rows.map((r, idx) => {
            const tier = tierOf.get(fold(r.name));
            return (
              <div
                key={`${r.name}-${idx}`}
                className="rc-row-between"
                style={{
                  padding: 'var(--space-3) var(--space-4)',
                  border: '1px solid var(--border)',
                  borderRadius: 'var(--radius)',
                  opacity: Number(r.weight) > 0 ? 1 : 0.6,
                }}
              >
                <div>
                  <strong>{r.name}</strong>
                  <div className="rc-muted">
                    {tier ? SKILL_TIER_KEYS[tier] : 'Critère ajouté par le recrutement'}
                    {Number(r.weight) > 0 ? '' : ' · non retenu (poids 0)'}
                  </div>
                </div>
                <div className="rc-row" style={{ gap: 'var(--space-3)' }}>
                  <label className="rc-row" style={{ gap: 'var(--space-2)' }}>
                    <span className="rc-kpi__label">Poids (%) :</span>
                    <input
                      type="number"
                      min={0}
                      max={100}
                      disabled={closed}
                      className="rc-input-inline"
                      style={{ width: 88 }}
                      value={r.weight}
                      onChange={(e) => setWeight(idx, e.target.value)}
                      aria-label={`Poids de ${r.name}`}
                    />
                  </label>
                  {!closed && !tier ? (
                    <Button variant="ghost" size="sm" icon={Trash2} aria-label={`Retirer ${r.name}`}
                      onClick={() => edit(rows.filter((_, i) => i !== idx))} />
                  ) : null}
                </div>
              </div>
            );
          })}

          {!closed ? (
            <div className="rc-row">
              <input
                type="text"
                className="rc-input-inline"
                style={{ flex: 1, minWidth: 220 }}
                placeholder="Ajouter un critère (ex. Communication, Mise en situation)…"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addCriterion(); } }}
              />
              <Button variant="secondary" icon={Plus} onClick={addCriterion}>
                Ajouter critère
              </Button>
            </div>
          ) : null}

          {locked && !closed ? (
            <textarea
              className="rc-input-inline"
              rows={2}
              placeholder="Motif de la nouvelle version (obligatoire : les évaluations déjà saisies restent sur l'ancienne version)"
              value={reason}
              onChange={(e) => setReasons((prev) => ({ ...prev, [rec.id]: e.target.value }))}
            />
          ) : null}

          <p className="rc-muted">
            Un poids à 0 retire le critère. La grille se verrouille automatiquement au premier entretien
            planifié ; ensuite, toute modification crée une nouvelle version motivée.
          </p>

          <div className="rc-row" style={{ justifyContent: 'flex-end', flexWrap: 'wrap' }}>
            {!closed ? (
              <Button variant={hasGrid ? 'secondary' : 'primary'} icon={Save} onClick={save} disabled={saving}>
                {locked ? 'Créer une nouvelle version' : hasGrid ? 'Enregistrer les modifications' : 'Enregistrer la grille'}
              </Button>
            ) : null}
            {hasGrid && !postingApproved ? (
              <Button variant="primary" icon={ArrowRight} onClick={() => navigate(`/offres-et-strategies?id=${encodeURIComponent(rec.id)}`)}>
                Rédiger l&apos;offre à partir de la grille
              </Button>
            ) : null}
            {postingApproved && [5, 6].includes(rec.currentStep) ? (
              <Button variant="primary" icon={Users} onClick={() => navigate(`/candidatures?id=${encodeURIComponent(rec.id)}`)}>
                Examiner les CV filtrés
              </Button>
            ) : null}
          </div>
        </div>
      </Card>
    </div>
  );
}
