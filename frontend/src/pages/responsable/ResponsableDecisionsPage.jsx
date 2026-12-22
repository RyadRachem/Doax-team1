import { useState } from 'react';
import { demo } from '../../services/agentApi.js';
import { LiveDecisionPanel } from '../../components/decision/LiveDecisionPanel.jsx';
import { CheckCircle2, History, UserX } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { NO_CANDIDATE } from '../../config/workflow.js';
import {
  FINAL_DECISION_STATUSES,
  LIVE_DECISION_LABELS,
  computeDecisionStatus,
  getDecisionChoiceLabel,
  useRecruitmentStore,
  voteFinalDecision,
} from '../../services/recruitmentService.js';

export default function ResponsableDecisionsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { recruitments, candidates } = useRecruitmentStore();
  const [notes, setNotes] = useState({});

  const decisionCases = recruitments.filter((r) => r.currentStep >= 8);

  async function handleVote(recruitmentId, candidateId) {
    const note = (notes[recruitmentId] || '').trim();
    if (!note) {
      showToast({
        message: 'Veuillez argumenter votre avis avant de l’enregistrer.',
        tone: 'error',
      });
      return;
    }
    try {
      await voteFinalDecision({
        id: recruitmentId,
        candidateId,
        note,
        actor: user || 'Nassim Benali',
      });
      showToast({
        message: 'Avis final du Responsable enregistré. La DRH peut finaliser l’accord conjoint.',
        tone: 'success',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Action impossible.', tone: 'error' });
    }
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Décisions finales</h1>
          <p className="rc-page-header__subtitle">
            Comparatif final des candidats et approbation conjointe avec la DRH.
          </p>
        </div>
      </div>

      <div className="rc-stack">
        {decisionCases.map((rec) => {
          const fd = rec.finalDecision || {};
          const decisionStatus = computeDecisionStatus(fd);
          const statusMeta = FINAL_DECISION_STATUSES[decisionStatus] || FINAL_DECISION_STATUSES.idle;
          const finalists = candidates.filter(
            (c) =>
              c.recruitmentId === rec.id &&
              !['rejected', 'withdrawn', 'incomplete'].includes(c.stage),
          );
          const isRecorded = fd.status === 'recorded';

          return (
            <Card key={rec.id}>
              <div className="rc-row-between" style={{ marginBottom: 'var(--space-4)' }}>
                <div>
                  <div className="rc-row">
                    <h2>{rec.title}</h2>
                    <StatusBadge status={statusMeta.tone} label={demo ? statusMeta.label : (LIVE_DECISION_LABELS[decisionStatus] || statusMeta.label)} />
                  </div>
                  {demo ? <p className="rc-muted">
                    {rec.id} · Proposition DRH :{' '}
                    <strong>{getDecisionChoiceLabel(fd.drhVote, finalists)}</strong> · Votre avis :{' '}
                    <strong>{getDecisionChoiceLabel(fd.responsableVote, finalists)}</strong>
                  </p> : null}
                </div>
              </div>

              <div className="rc-table-wrap">
                <table className="rc-table">
                  <thead>
                    <tr>
                      <th>Candidat</th>
                      <th>Score consolidé</th>
                      <th>Adéquation CV</th>
                      {demo ? <th>Approbation Responsable</th> : null}
                    </tr>
                  </thead>
                  <tbody>
                    {finalists.map((cand) => {
                      const isMyVote = fd.responsableVote === cand.id;
                      return (
                        <tr key={cand.id}>
                          <td>
                            <strong>{cand.name}</strong>
                          </td>
                          <td>
                            {cand.consolidatedScore ? `${cand.consolidatedScore} / 20` : 'En cours'}
                          </td>
                          <td>{cand.matchScore} %</td>
                          {demo ? <td>
                            <Button
                              variant={isMyVote ? 'secondary' : 'primary'}
                              size="sm"
                              icon={CheckCircle2}
                              disabled={isRecorded}
                              onClick={() => handleVote(rec.id, cand.id)}
                            >
                              {isMyVote ? 'Approuvé' : 'Approuver ce choix'}
                            </Button>
                          </td> : null}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {!demo ? (
                <LiveDecisionPanel rec={rec} candidates={finalists} role="responsable" />
              ) : !isRecorded ? (
                <div className="rc-stack-sm" style={{ marginTop: 'var(--space-4)' }}>
                  <textarea
                    className="rc-textarea"
                    placeholder="Commentaire de validation du Responsable (obligatoire)..."
                    value={notes[rec.id] ?? fd.responsableNote ?? ''}
                    onChange={(e) =>
                      setNotes((prev) => ({ ...prev, [rec.id]: e.target.value }))
                    }
                  />
                  <div className="rc-row">
                    <Button
                      variant={fd.responsableVote === NO_CANDIDATE ? 'secondary' : 'danger'}
                      size="sm"
                      icon={UserX}
                      onClick={() => handleVote(rec.id, NO_CANDIDATE)}
                    >
                      Approuver : Aucun candidat retenu
                    </Button>
                  </div>
                </div>
              ) : null}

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
        })}
      </div>
    </div>
  );
}
