import { useState } from 'react';
import { Lock, Plus, Save } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { SKILL_TIER_KEYS, SKILL_TIER_OPTIONS } from '../../config/workflow.js';
import { updateEvaluationGrid, useRecruitmentStore } from '../../services/recruitmentService.js';

export default function ResponsableGridsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { recruitments } = useRecruitmentStore();
  const [selectedId, setSelectedId] = useState(recruitments[0]?.id ?? '');
  const [draftSkillsMap, setDraftSkillsMap] = useState({});
  const [newCritName, setNewCritName] = useState('');
  const [newCritTier, setNewCritTier] = useState('must_have');

  const rec = recruitments.find((r) => r.id === selectedId) ?? recruitments[0];
  if (!rec) {
    return (
      <div className="rc-page">
        <EmptyState
          title="Aucun recrutement disponible"
          description="Créez une demande de recrutement pour configurer sa grille d'évaluation."
        />
      </div>
    );
  }

  const skills =
    draftSkillsMap[rec.id] ??
    (rec.skills || []).map((s) => ({
      ...s,
      tier: SKILL_TIER_KEYS[s.tier] ? s.tier : 'nice_to_have',
    }));
  const totalWeight = skills.reduce((sum, s) => sum + Number(s.weight || 0), 0);

  function setWeight(index, weight) {
    if (rec.gridLocked) return;
    const updated = skills.map((s, idx) => (idx === index ? { ...s, weight: Number(weight) } : s));
    setDraftSkillsMap((prev) => ({ ...prev, [rec.id]: updated }));
  }

  function setTier(index, tier) {
    if (rec.gridLocked) return;
    const updated = skills.map((s, idx) => (idx === index ? { ...s, tier } : s));
    setDraftSkillsMap((prev) => ({ ...prev, [rec.id]: updated }));
  }

  function addCriterion() {
    if (rec.gridLocked || !newCritName.trim()) return;
    const validTier = SKILL_TIER_KEYS[newCritTier] ? newCritTier : 'must_have';
    const updated = [
      ...skills,
      { name: newCritName.trim(), tier: validTier, weight: 10 },
    ];
    setDraftSkillsMap((prev) => ({ ...prev, [rec.id]: updated }));
    setNewCritName('');
  }

  function saveGrid(lockGrid) {
    if (totalWeight !== 100) {
      showToast({
        message: `La somme des pondérations doit être égale à 100 % (actuellement ${totalWeight} %).`,
        tone: 'error',
      });
      return;
    }
    try {
      updateEvaluationGrid({
        id: rec.id,
        skills,
        lockGrid,
        actor: user || 'Nassim Benali',
      });
      showToast({
        message: lockGrid
          ? 'Grille verrouillée officiellement pour le lancement des entretiens.'
          : 'Nouvelle version de la grille enregistrée.',
        tone: 'success',
      });
    } catch (err) {
      showToast({
        message: err?.message || 'Impossible de mettre à jour la grille.',
        tone: 'error',
      });
    }
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Grilles d&apos;évaluation</h1>
          <p className="rc-page-header__subtitle">
            Critères pondérés (total 100 %) et verrouillage dès le début des entretiens.
          </p>
        </div>
      </div>

      <div className="rc-tabs">
        {recruitments.map((r) => (
          <button
            key={r.id}
            type="button"
            className={`rc-tab ${r.id === rec.id ? 'rc-tab--active' : ''}`}
            onClick={() => setSelectedId(r.id)}
          >
            {r.title}
          </button>
        ))}
      </div>

      <Card>
        <div className="rc-row-between" style={{ marginBottom: 'var(--space-4)' }}>
          <div className="rc-stack-sm">
            <div className="rc-row">
              <h2>{rec.title}</h2>
              <StatusBadge
                status={rec.gridLocked ? 'accepted' : 'progress'}
                label={rec.gridVersion || 'v0.1'}
              />
            </div>
            <p className="rc-muted">
              Pondération totale : <strong>{totalWeight} %</strong>
            </p>
          </div>

          {!rec.gridLocked ? (
            <div className="rc-row">
              <Button variant="secondary" icon={Save} onClick={() => saveGrid(false)}>
                Enregistrer version
              </Button>
              <Button variant="primary" icon={Lock} onClick={() => saveGrid(true)}>
                Verrouiller la grille
              </Button>
            </div>
          ) : (
            <span className="rc-pill">
              <Lock size={14} aria-hidden="true" />
              Grille verrouillée
            </span>
          )}
        </div>

        <div className="rc-stack">
          {skills.map((s, idx) => (
            <div
              key={`${s.name}-${idx}`}
              className="rc-row-between"
              style={{
                padding: 'var(--space-3) var(--space-4)',
                border: '1px solid var(--border)',
                borderRadius: 'var(--radius)',
              }}
            >
              <div>
                <strong>{s.name}</strong>
                <div className="rc-muted">
                  {SKILL_TIER_KEYS[s.tier] || 'Niveau non précisé'}
                </div>
              </div>
              <div className="rc-row" style={{ gap: 'var(--space-3)' }}>
                <select
                  className="rc-select-inline"
                  disabled={rec.gridLocked}
                  aria-label={`Niveau pour ${s.name}`}
                  value={s.tier}
                  onChange={(e) => setTier(idx, e.target.value)}
                >
                  {SKILL_TIER_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
                <label className="rc-row" style={{ gap: 'var(--space-2)' }}>
                  <span className="rc-kpi__label">Poids (%) :</span>
                  <input
                    type="number"
                    min={0}
                    max={100}
                    disabled={rec.gridLocked}
                    className="rc-input-inline"
                    style={{ width: 88 }}
                    value={s.weight ?? ''}
                    onChange={(e) => setWeight(idx, e.target.value)}
                  />
                </label>
              </div>
            </div>
          ))}

          {!rec.gridLocked ? (
            <div className="rc-row">
              <input
                type="text"
                className="rc-input-inline"
                style={{ flex: 1, minWidth: 220 }}
                placeholder="Ajouter un critère d'évaluation..."
                value={newCritName}
                onChange={(e) => setNewCritName(e.target.value)}
              />
              <select
                className="rc-select-inline"
                aria-label="Niveau du nouveau critère"
                value={newCritTier}
                onChange={(e) => setNewCritTier(e.target.value)}
              >
                {SKILL_TIER_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
              <Button variant="secondary" icon={Plus} onClick={addCriterion}>
                Ajouter critère
              </Button>
            </div>
          ) : null}
        </div>
      </Card>
    </div>
  );
}
