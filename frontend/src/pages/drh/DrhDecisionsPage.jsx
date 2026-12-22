import { useState } from 'react';
import { demo } from '../../services/agentApi.js';
import { LiveDecisionPanel } from '../../components/decision/LiveDecisionPanel.jsx';
import {
  AlertTriangle,
  CheckCircle2,
  History,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  UserX,
} from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { NO_CANDIDATE } from '../../config/workflow.js';
import { buildDecisionComparison } from '../../services/challengeEngine.js';
import {
  FINAL_DECISION_STATUSES,
  LIVE_DECISION_LABELS,
  computeDecisionStatus,
  getDecisionChoiceLabel,
  proposeFinalDecision,
  recordFinalDecision,
  requestAdditionalEvaluation,
  useRecruitmentStore,
} from '../../services/recruitmentService.js';

export default function DrhDecisionsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { recruitments, candidates, evaluations } = useRecruitmentStore();
  const [notes, setNotes] = useState({});
  const [additionalReasons, setAdditionalReasons] = useState({});

  const finalCases = recruitments.filter((r) => r.currentStep >= 8);

  async function handlePropose(recId, choice) {
    const note = (notes[recId] || '').trim();
    if (!note) {
      showToast({
        message: 'Veuillez rédiger une note argumentée pour votre proposition DRH.',
        tone: 'error',
      });
      return;
    }
    try {
      await proposeFinalDecision({
        id: recId,
        candidateId: choice,
        note,
        actor: user || 'Samira Haddad',
      });
      showToast({
        message: 'Proposition DRH enregistrée. L’approbation du Responsable est requise avant l’enregistrement final.',
        tone: 'success',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Action impossible.', tone: 'error' });
    }
  }

  async function handleRecordOfficial(recId) {
    try {
      await recordFinalDecision({
        id: recId,
        note: notes[recId] || '',
        actor: user || 'Samira Haddad',
      });
      showToast({
        message: 'Décision finale officielle enregistrée après accord conjoint DRH / Responsable.',
        tone: 'success',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Enregistrement impossible.', tone: 'error' });
    }
  }

  async function handleAdditionalEval(recId) {
    const reason = (additionalReasons[recId] || '').trim();
    if (!reason) {
      showToast({
        message: 'Indiquez un motif pour demander une évaluation complémentaire.',
        tone: 'error',
      });
      return;
    }
    try {
      await requestAdditionalEvaluation({
        id: recId,
        reason,
        actor: user || 'Samira Haddad',
      });
      setAdditionalReasons((prev) => ({ ...prev, [recId]: '' }));
      showToast({
        message: `Évaluation complémentaire demandée pour ${recId} (retour à l'étape 6, historique conservé).`,
        tone: 'info',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Action impossible.', tone: 'error' });
    }
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Décisions finales &amp; Comparatif DRH</h1>
          <p className="rc-page-header__subtitle">
            Comparaison critère par critère, détection des écarts de grille, points à vérifier et accord conjoint DRH / Responsable.
          </p>
        </div>
      </div>

      <div className="rc-stack">
        {finalCases.length === 0 ? (
          <Card>
            <p className="rc-muted">Aucun recrutement n&apos;est encore en phase de synthèse ou décision.</p>
          </Card>
        ) : (
          finalCases.map((rec) => {
            const fd = rec.finalDecision || {};
            const decisionStatus = computeDecisionStatus(fd);
            const statusMeta = FINAL_DECISION_STATUSES[decisionStatus] || FINAL_DECISION_STATUSES.idle;
            const finalists = candidates.filter(
              (c) =>
                c.recruitmentId === rec.id &&
                !['rejected', 'withdrawn', 'incomplete'].includes(c.stage),
            );
            const comparison = buildDecisionComparison({
              recruitment: rec,
              candidates: finalists,
              evaluations,
            });
            const isRecorded = fd.status === 'recorded';

            return (
              <Card key={rec.id}>
                <div className="rc-row-between" style={{ marginBottom: 'var(--space-4)' }}>
                  <div>
                    <div className="rc-row">
                      <h2>{rec.title}</h2>
                      <StatusBadge status={statusMeta.tone} label={demo ? statusMeta.label : (LIVE_DECISION_LABELS[decisionStatus] || statusMeta.label)} />
                    </div>
                    {demo ? (
                      <p className="rc-muted">
                        {rec.id} · Grille active : <strong>{rec.gridVersion || '—'}</strong> · Proposition DRH :{' '}
                        <strong>{getDecisionChoiceLabel(fd.drhVote, finalists)}</strong> · Approbation Responsable :{' '}
                        <strong>{getDecisionChoiceLabel(fd.responsableVote, finalists)}</strong>
                        {fd.recordedAt ? ` · Enregistré le ${fd.recordedAt}` : ''}
                      </p>
                    ) : (
                      <p className="rc-muted">
                        Grille active : <strong>{rec.gridVersion || '—'}</strong>
                        {fd.recordedAt ? ` · Enregistrée le ${fd.recordedAt}` : ''}
                      </p>
                    )}
                  </div>
                </div>

                {comparison &&
                (comparison.versionMismatches.length > 0 ||
                  comparison.missingSubmissions.length > 0 ||
                  comparison.unsupportedConclusions.length > 0 ||
                  comparison.coverageGaps.length > 0) ? (
                  <div
                    className="rc-alert rc-alert--warning"
                    style={{ marginBottom: 'var(--space-4)', flexDirection: 'column' }}
                  >
                    <div className="rc-row" style={{ gap: 8 }}>
                      <AlertTriangle size={18} aria-hidden="true" />
                      <strong>Alertes de cohérence &amp; points à vérifier (Assistant IA)</strong>
                    </div>
                    <ul style={{ margin: '4px 0 0 18px', fontSize: 13 }}>
                      {comparison.verificationPoints.map((pt, idx) => (
                        <li key={idx}>{pt}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}

                {comparison ? (
                  <div className="rc-stack-sm" style={{ marginBottom: 'var(--space-4)' }}>
                    <div className="rc-row-between">
                      <strong>Matrice comparative critère par critère</strong>
                      <span className="rc-pill">
                        <Sparkles size={12} aria-hidden="true" /> Analyse IA — ne prend pas la décision
                      </span>
                    </div>

                    <div className="rc-table-wrap">
                      <table className="rc-table">
                        <thead>
                          <tr>
                            <th>Critère ({rec.gridVersion || 'grille'})</th>
                            {finalists.map((cand) => (
                              <th key={cand.id}>
                                {cand.name}
                                {cand.responsableOpinion ? (
                                  <div className="rc-muted" style={{ fontWeight: 400, fontSize: 11 }}>
                                    Avis manager : {cand.responsableOpinion.decision}
                                  </div>
                                ) : null}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {comparison.matrix.map((row) => (
                            <tr key={row.skillName}>
                              <td>
                                <strong>{row.skillName}</strong>
                                <div className="rc-muted" style={{ fontSize: 12 }}>
                                  {row.level} · {row.weight} %
                                </div>
                              </td>
                              {row.byCandidate.map((cell) => (
                                <td key={cell.candidateId}>
                                  <div style={{ fontSize: 12, marginBottom: 4 }}>
                                    <strong>Preuve CV :</strong> {cell.evidenceLevel}
                                  </div>
                                  {cell.evaluations.length === 0 ? (
                                    <span className="rc-muted" style={{ fontSize: 12 }}>
                                      Aucune évaluation enregistrée
                                    </span>
                                  ) : (
                                    cell.evaluations.map((ev, i) => (
                                      <div key={i} style={{ fontSize: 12, marginTop: 4 }}>
                                        <strong>{ev.evaluatorName}</strong> :{' '}
                                        {ev.score !== null && ev.score !== undefined
                                          ? `${ev.score}/20`
                                          : 'Non noté'}{' '}
                                        ({ev.status} · {ev.gridVersion})
                                        {ev.comment ? (
                                          <div className="rc-muted">« {ev.comment} »</div>
                                        ) : null}
                                      </div>
                                    ))
                                  )}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>

                    <div
                      style={{
                        padding: 'var(--space-3)',
                        borderRadius: 'var(--radius)',
                        background: 'var(--purple-100)',
                        border: '1px solid var(--purple-200)',
                        fontSize: 13,
                      }}
                    >
                      <strong>Questions complémentaires suggérées (sans décision automatique) :</strong>
                      <ul style={{ margin: '4px 0 0 18px' }}>
                        {comparison.suggestedQuestions.map((q, idx) => (
                          <li key={idx}>{q}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                ) : null}

                {!demo ? (
                  <LiveDecisionPanel rec={rec} candidates={finalists} role="drh" />
                ) : !isRecorded ? (
                  <div
                    className="rc-stack-sm"
                    style={{
                      paddingTop: 'var(--space-4)',
                      borderTop: '1px solid var(--border)',
                    }}
                  >
                    <textarea
                      className="rc-textarea"
                      placeholder="Motivation officielle DRH (obligatoire pour proposer une décision)..."
                      value={notes[rec.id] ?? fd.drhNote ?? ''}
                      onChange={(e) =>
                        setNotes((prev) => ({ ...prev, [rec.id]: e.target.value }))
                      }
                    />
                    <div className="rc-row" style={{ flexWrap: 'wrap' }}>
                      {finalists.map((cand) => (
                        <Button
                          key={cand.id}
                          variant={fd.drhVote === cand.id ? 'secondary' : 'primary'}
                          size="sm"
                          icon={CheckCircle2}
                          onClick={() => handlePropose(rec.id, cand.id)}
                        >
                          Proposer {cand.name}
                        </Button>
                      ))}
                      <Button
                        variant={fd.drhVote === NO_CANDIDATE ? 'secondary' : 'danger'}
                        size="sm"
                        icon={UserX}
                        onClick={() => handlePropose(rec.id, NO_CANDIDATE)}
                      >
                        Proposer : Aucun candidat
                      </Button>
                      <Button
                        variant="primary"
                        size="sm"
                        icon={ShieldCheck}
                        disabled={decisionStatus !== 'agreed'}
                        onClick={() => handleRecordOfficial(rec.id)}
                      >
                        Enregistrer la décision finale (DRH)
                      </Button>
                    </div>

                    <div className="rc-row" style={{ marginTop: 'var(--space-2)' }}>
                      <input
                        type="text"
                        className="rc-input-inline"
                        style={{ flex: 1 }}
                        placeholder="Motif pour demander une évaluation complémentaire..."
                        value={additionalReasons[rec.id] ?? ''}
                        onChange={(e) =>
                          setAdditionalReasons((prev) => ({
                            ...prev,
                            [rec.id]: e.target.value,
                          }))
                        }
                      />
                      <Button
                        variant="secondary"
                        size="sm"
                        icon={RotateCcw}
                        onClick={() => handleAdditionalEval(rec.id)}
                      >
                        Demander évaluation complémentaire
                      </Button>
                    </div>
                  </div>
                ) : (
                  <div className="rc-alert rc-alert--info">
                    <span>
                      <strong>Décision finale enregistrée :</strong> {fd.officialNote}
                    </span>
                  </div>
                )}

                {(fd.history || []).length > 0 ? (
                  <div style={{ marginTop: 'var(--space-4)' }}>
                    <div className="rc-row" style={{ gap: 6, marginBottom: 6 }}>
                      <History size={14} aria-hidden="true" />
                      <span className="rc-kpi__label">Historique des décisions</span>
                    </div>
                    <div className="rc-stack-sm">
                      {fd.history.map((h, idx) => (
                        <div key={idx} className="rc-muted" style={{ fontSize: 12 }}>
                          <strong>{h.date}</strong> · {h.actor}
                          {h.role ? ` (${h.role})` : ''}
                          {h.action ? ` — ${h.action}` : ''}
                          {h.choiceLabel ? (
                            <>
                              {' : '}
                              <em>{h.choiceLabel}</em>
                            </>
                          ) : null}
                          {h.note ? (h.action || h.choiceLabel ? ` (${h.note})` : ` — ${h.note}`) : ''}
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}
              </Card>
            );
          })
        )}
      </div>
    </div>
  );
}
