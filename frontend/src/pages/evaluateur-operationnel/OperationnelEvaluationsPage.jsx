import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { CheckCircle2, Lock, Save, Send } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { ROLES } from '../../config/workflow.js';
import { saveEvaluationSheet, useRecruitmentStore } from '../../services/recruitmentService.js';
import { demo } from '../../services/agentApi.js';
import { joinMeta } from '../../utils/displayRef';

// Live: the backend grid scores each criterion with a whole number from 1 to 5.
const SCALE = demo ? { min: 0, max: 20, step: 0.5 } : { min: 1, max: 5, step: 1 };
const clampScore = (v) => Math.min(SCALE.max, Math.max(SCALE.min, demo ? Number(v) : Math.round(Number(v))));

export default function OperationnelEvaluationsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { evaluations, interviews } = useRecruitmentStore();
  const [params] = useSearchParams();
  const [selectedId, setSelectedId] = useState(params.get('fiche') || '');
  const [drafts, setDrafts] = useState({});
  const unsaved = Object.keys(drafts).length > 0;

  // Unsaved scores or observations: the browser asks before leaving or reloading the page.
  useEffect(() => {
    if (!unsaved) return undefined;
    const warn = (e) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [unsaved]);

  function forget(id) {
    setDrafts((prev) => { const next = { ...prev }; delete next[id]; return next; });
  }

  const isAuthorizedRole = user?.role === ROLES.EVALUATEUR_OPERATIONNEL;
  const myEvaluations = isAuthorizedRole
    ? evaluations.filter((e) => e.evaluatorName === user?.name)
    : [];

  if (!isAuthorizedRole) {
    return (
      <div className="rc-page">
        <EmptyState
          title="Accès non autorisé"
          description="Seul un évaluateur opérationnel habilité peut consulter et remplir ses fiches d'évaluation."
        />
      </div>
    );
  }

  const activeEval =
    myEvaluations.find((e) => e.id === selectedId) ?? myEvaluations[0] ?? null;

  if (!activeEval) {
    return (
      <div className="rc-page">
        <EmptyState
          title="Aucune fiche assignée"
          description="Vous n'avez aucune fiche d'évaluation assignée pour le moment."
        />
      </div>
    );
  }

  const currentData = drafts[activeEval.id] ?? {
    criteria: (activeEval.criteria || []).map((c) => ({ ...c })),
    globalComment: activeEval.globalComment || '',
    recommendation: activeEval.recommendation || 'favorable',
  };

  function updateCriterion(index, field, value) {
    if (activeEval.locked || activeEval.evaluatorName !== user?.name) return;
    const nextCriteria = currentData.criteria.map((item, idx) =>
      idx === index ? { ...item, [field]: value } : item,
    );
    setDrafts((prev) => ({
      ...prev,
      [activeEval.id]: { ...currentData, criteria: nextCriteria },
    }));
  }

  async function handleSaveDraft() {
    if (activeEval.evaluatorName !== user?.name) {
      showToast({
        message: 'Action refusée : cette fiche est assignée à un autre évaluateur.',
        tone: 'error',
      });
      return;
    }
    try {
      await saveEvaluationSheet({
        evaluationId: activeEval.id,
        criteria: currentData.criteria,
        globalComment: currentData.globalComment,
        recommendation: currentData.recommendation,
        submit: false,
        actor: user,
      });
      forget(activeEval.id);
      showToast({
        message: `Brouillon enregistré pour ${activeEval.candidateName}.`,
        tone: 'info',
      });
    } catch (err) {
      showToast({
        message: err?.message || 'Impossible de sauvegarder le brouillon.',
        tone: 'error',
      });
    }
  }

  async function handleSubmitEvaluation() {
    if (activeEval.evaluatorName !== user?.name) {
      showToast({
        message: 'Action refusée : cette fiche est assignée à un autre évaluateur.',
        tone: 'error',
      });
      return;
    }
    const missingScore = currentData.criteria.some(
      (c) => c.score === null || c.score === '' || Number.isNaN(Number(c.score)),
    );
    const missingObs = currentData.criteria.some((c) => !(c.observation || '').trim());

    if (missingScore || missingObs) {
      showToast({
        message: `Chaque critère doit avoir une note (${SCALE.min} à ${SCALE.max}) et une observation avant soumission.`,
        tone: 'error',
      });
      return;
    }

    try {
      await saveEvaluationSheet({
        evaluationId: activeEval.id,
        criteria: currentData.criteria,
        globalComment: currentData.globalComment,
        recommendation: currentData.recommendation,
        submit: true,
        actor: user,
      });
      forget(activeEval.id);
      showToast({
        message: `Fiche soumise et verrouillée pour ${activeEval.candidateName}.`,
        tone: 'success',
      });
    } catch (err) {
      showToast({
        message: err?.message || 'Impossible de soumettre la fiche.',
        tone: 'error',
      });
    }
  }

  const weightedAverage = (() => {
    const totalWeight = currentData.criteria.reduce((acc, c) => acc + Number(c.weight || 0), 0);
    if (!totalWeight) {
      // Live sheets carry no weights: plain average of the criteria already scored.
      const scored = currentData.criteria.filter((c) => c.score !== null && c.score !== '' && !Number.isNaN(Number(c.score)));
      if (!scored.length) return '—';
      return `${(scored.reduce((acc, c) => acc + Number(c.score), 0) / scored.length).toFixed(1)} / ${SCALE.max}`;
    }
    const sum = currentData.criteria.reduce(
      (acc, c) => acc + Number(c.score || 0) * Number(c.weight || 0),
      0,
    );
    return `${(sum / totalWeight).toFixed(1)} / ${SCALE.max}`;
  })();

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Fiches d&apos;évaluation</h1>
          <p className="rc-page-header__subtitle">
            Fiches assignées à {user?.name} : notes par critère, observations obligatoires et verrouillage après soumission.
            {' '}Les notes sont saisies uniquement par vous : l’IA ne remplit jamais la fiche.
          </p>
        </div>
      </div>

      <div className="rc-tabs" role="tablist" aria-label="Sélection de fiche d'évaluation">
        {myEvaluations.map((ev) => (
          <button
            key={ev.id}
            type="button"
            role="tab"
            aria-selected={ev.id === activeEval.id}
            className={`rc-tab ${ev.id === activeEval.id ? 'rc-tab--active' : ''}`}
            onClick={() => setSelectedId(ev.id)}
          >
            {ev.candidateName} ({ev.status === 'submitted' ? 'Soumise' : ev.status === 'draft' ? 'Brouillon' : 'À remplir'})
          </button>
        ))}
      </div>

      <Card>
        <div className="rc-row-between" style={{ marginBottom: 'var(--space-4)' }}>
          <div className="rc-stack-sm">
            <div className="rc-row">
              <h2>{activeEval.candidateName}</h2>
              <StatusBadge
                status={
                  activeEval.locked
                    ? 'accepted'
                    : activeEval.status === 'draft'
                      ? 'progress'
                      : 'waiting'
                }
                label={
                  activeEval.locked
                    ? 'Soumise & verrouillée'
                    : activeEval.status === 'draft'
                      ? 'Brouillon sauvegardé'
                      : 'À compléter'
                }
              />
            </div>
            <p className="rc-muted">
              {joinMeta(
                demo ? `Dossier ${activeEval.recruitmentId}` : interviews.find((i) => i.id === activeEval.interviewId)?.jobTitle,
                `Moyenne : ${weightedAverage}`,
                activeEval.updatedAt ? `Dernière sauvegarde : ${activeEval.updatedAt}` : '',
              )}
            </p>
            {drafts[activeEval.id] && !activeEval.locked ? (
              <span className="rc-pill rc-pill--warning">Modifications non enregistrées</span>
            ) : null}
          </div>

          {activeEval.locked ? (
            <span className="rc-pill">
              <Lock size={14} aria-hidden="true" />
              Fiche verrouillée
            </span>
          ) : (
            <div className="rc-row">
              <Button variant="secondary" icon={Save} onClick={handleSaveDraft}>
                Sauvegarder
              </Button>
              <Button variant="primary" icon={Send} onClick={handleSubmitEvaluation}>
                Soumettre et verrouiller
              </Button>
            </div>
          )}
        </div>

        {activeEval.locked ? (
          <div className="rc-alert rc-alert--success" style={{ marginBottom: 'var(--space-4)' }}>
            <CheckCircle2 size={18} aria-hidden="true" />
            <span>
              Cette fiche a été soumise officiellement et ne peut plus être modifiée afin de garantir l’intégrité de la synthèse.
            </span>
          </div>
        ) : null}

        <div className="rc-stack">
          {currentData.criteria.map((crit, index) => (
            <div
              key={crit.name}
              style={{
                padding: 'var(--space-4)',
                border: '1px solid var(--border)',
                borderRadius: 'var(--radius)',
                background: 'var(--bg)',
              }}
            >
              <div className="rc-row-between" style={{ marginBottom: 'var(--space-3)' }}>
                <div>
                  <strong>{crit.name}</strong>
                  {Number(crit.weight) > 0 ? (
                    <span className="rc-muted" style={{ marginLeft: 'var(--space-2)' }}>
                      (Pondération : {crit.weight} %)
                    </span>
                  ) : null}
                </div>
                <label className="rc-row" style={{ gap: 'var(--space-2)' }}>
                  <span className="rc-kpi__label">Note / {SCALE.max} :</span>
                  <input
                    type="number"
                    min={SCALE.min}
                    max={SCALE.max}
                    step={SCALE.step}
                    disabled={activeEval.locked}
                    className="rc-input-inline"
                    style={{ width: 92 }}
                    value={crit.score ?? ''}
                    onChange={(e) =>
                      updateCriterion(
                        index,
                        'score',
                        e.target.value === '' ? '' : clampScore(e.target.value),
                      )
                    }
                  />
                </label>
              </div>

              <label className="rc-stack-sm">
                <span className="rc-kpi__label">Observation obligatoire :</span>
                <textarea
                  className="rc-textarea"
                  disabled={activeEval.locked}
                  placeholder="Décrivez les éléments factuels observés pendant l'entretien..."
                  value={crit.observation}
                  onChange={(e) => updateCriterion(index, 'observation', e.target.value)}
                />
              </label>
            </div>
          ))}

          <label className="rc-stack-sm">
            <span className="rc-kpi__label">Recommandation :</span>
            <select
              className="rc-select-inline"
              disabled={activeEval.locked}
              value={currentData.recommendation}
              onChange={(e) =>
                setDrafts((prev) => ({
                  ...prev,
                  [activeEval.id]: { ...currentData, recommendation: e.target.value },
                }))
              }
            >
              <option value="favorable">Favorable</option>
              <option value="reservations">Avec réserves</option>
              <option value="unfavorable">Défavorable</option>
            </select>
          </label>

          <label className="rc-stack-sm">
            <span className="rc-kpi__label">Avis global de l&apos;évaluateur :</span>
            <textarea
              className="rc-textarea"
              disabled={activeEval.locked}
              placeholder="Synthèse générale, points forts et points de vigilance..."
              value={currentData.globalComment}
              onChange={(e) => {
                setDrafts((prev) => ({
                  ...prev,
                  [activeEval.id]: { ...currentData, globalComment: e.target.value },
                }));
              }}
            />
          </label>
        </div>
      </Card>
    </div>
  );
}
