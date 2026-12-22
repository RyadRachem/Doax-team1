import { useState } from 'react';
import { demo } from '../../services/agentApi.js';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  Calendar,
  CheckCircle2,
  History,
  RefreshCw,
  Sparkles,
  UserMinus,
} from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { INTERVIEW_STATUSES } from '../../config/workflow.js';
import {
  invokeAiWithResilience,
  proposeRescheduleOptions,
} from '../../services/challengeEngine.js';
import {
  recordEvaluatorWithdrawal,
  rescheduleInterview,
  useRecruitmentStore,
} from '../../services/recruitmentService.js';
import { displayRef } from '../../utils/displayRef';
import { EvaluationCalendar } from '../../components/evaluator/EvaluationCalendar.jsx';

export default function InternePlanningPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { interviews, availabilities, users } = useRecruitmentStore();

  const [proposalsByInterview, setProposalsByInterview] = useState({});
  const [selectedOptionByInterview, setSelectedOptionByInterview] = useState({});
  const [loadingByInterview, setLoadingByInterview] = useState({});
  const [errorByInterview, setErrorByInterview] = useState({});
  const [reasonsByInterview, setReasonsByInterview] = useState({});
  const [withdrawalForm, setWithdrawalForm] = useState({});

  async function handleGenerateProposals(interview) {
    if (!demo) {
      setErrorByInterview((prev) => ({
        ...prev,
        [interview.id]:
          "En mode connecté, demandez le report à l'assistant IA : il propose des créneaux à partir des vraies disponibilités.",
      }));
      return;
    }
    setLoadingByInterview((prev) => ({ ...prev, [interview.id]: true }));
    setErrorByInterview((prev) => ({ ...prev, [interview.id]: '' }));

    const res = await invokeAiWithResilience(
      () =>
        proposeRescheduleOptions({
          interview,
          interviews,
          availabilities,
          users,
        }),
      { validate: (opts) => Array.isArray(opts) && opts.length > 0 },
    );

    setLoadingByInterview((prev) => ({ ...prev, [interview.id]: false }));
    if (!res.ok) {
      setErrorByInterview((prev) => ({ ...prev, [interview.id]: res.error.message }));
      return;
    }

    setProposalsByInterview((prev) => ({ ...prev, [interview.id]: res.data }));
    setSelectedOptionByInterview((prev) => ({
      ...prev,
      [interview.id]: res.data[0]?.id || '',
    }));
  }

  async function handleApproveProposal(interview) {
    const options = proposalsByInterview[interview.id] || [];
    const selectedId = selectedOptionByInterview[interview.id];
    const option = options.find((o) => o.id === selectedId);
    if (!option) {
      showToast({ message: 'Sélectionnez une alternative avant de confirmer.', tone: 'error' });
      return;
    }
    const reason =
      (reasonsByInterview[interview.id] || '').trim() ||
      interview.conflictNote ||
      `Reprogrammation approuvée (${option.title})`;

    try {
      await rescheduleInterview({
        interviewId: interview.id,
        newDate: option.after.date,
        newTime: option.after.time,
        newEvaluators: option.after.evaluators,
        strategy: option.strategy,
        reason,
        actor: user || 'Amel Khelifi',
      });
      setProposalsByInterview((prev) => {
        const copy = { ...prev };
        delete copy[interview.id];
        return copy;
      });
      showToast({
        message: `Modification approuvée pour ${interview.candidateName} — ancien créneau libéré et 1 notification consolidée envoyée.`,
        tone: 'success',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Reprogrammation impossible.', tone: 'error' });
    }
  }

  async function handleRecordWithdrawal(interview) {
    const form = withdrawalForm[interview.id] || {};
    const evaluatorName = form.evaluatorName || interview.evaluators[0];
    const reason = (form.reason || '').trim();
    if (!reason) {
      showToast({
        message: 'Un motif explicite est obligatoire pour enregistrer un désistement.',
        tone: 'error',
      });
      return;
    }
    try {
      await recordEvaluatorWithdrawal({
        interviewId: interview.id,
        evaluatorName,
        reason,
        actor: user || 'Amel Khelifi',
      });
      setWithdrawalForm((prev) => ({ ...prev, [interview.id]: { evaluatorName, reason: '' } }));
      showToast({
        message: `Désistement de ${evaluatorName} enregistré — conflit signalé sur ${interview.id}.`,
        tone: 'info',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Action impossible.', tone: 'error' });
    }
  }

  const affectedCount = interviews.filter(
    (i) => i.hasConflict || i.status === 'change_requested' || i.status === 'needs_rescheduling',
  ).length;

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Planning &amp; Reprogrammation intelligente</h1>
          <p className="rc-page-header__subtitle">
            Désistement motivé, détection de conflits, alternatives ordonnées et approbation humaine unique avec notification consolidée.
          </p>
        </div>
        <span className="rc-pill">{affectedCount} entretien(s) à traiter</span>
      </div>

      {!demo ? <EvaluationCalendar interviews={interviews} /> : null}

      <div className="rc-stack">
        {interviews.map((interview) => {
          const options = proposalsByInterview[interview.id] || [];
          const selectedOpt = options.find(
            (o) => o.id === selectedOptionByInterview[interview.id],
          );
          const statusMeta = INTERVIEW_STATUSES[interview.status] ?? INTERVIEW_STATUSES.proposed;
          const wForm = withdrawalForm[interview.id] || {
            evaluatorName: interview.evaluators[0] || '',
            reason: '',
          };

          return (
            <Card key={interview.id}>
              <div className="rc-row-between">
                <div>
                  <div className="rc-row">
                    <h2>
                      {displayRef(interview.id)} · {interview.candidateName}
                    </h2>
                    <StatusBadge
                      status={interview.hasConflict ? 'danger' : statusMeta.badge}
                      label={interview.hasConflict ? 'Conflit / Désistement' : statusMeta.label}
                    />
                    <StatusBadge
                      status={
                        interview.candidateReply === 'accepted'
                          ? 'accepted'
                          : interview.candidateReply === 'change_requested'
                            ? 'returned'
                            : 'waiting'
                      }
                      label={
                        interview.candidateReply === 'accepted'
                          ? 'Candidat confirmé'
                          : interview.candidateReply === 'change_requested'
                            ? 'Candidat demande autre créneau'
                            : 'Attente réponse candidat'
                      }
                    />
                  </div>
                  <p className="rc-muted">
                    {interview.recruitmentId} · Durée {interview.durationMinutes || 60} min · Évaluateurs :{' '}
                    <strong>{interview.evaluators.join(', ')}</strong>
                  </p>
                  {(interview.assignedSkills || []).length > 0 ? (
                    <div className="rc-row" style={{ marginTop: 6 }}>
                      {interview.assignedSkills.map((sk) => (
                        <span key={sk} className="rc-pill">
                          {sk}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </div>

                <div className="rc-stack-sm" style={{ alignItems: 'flex-end' }}>
                  <span className="rc-pill">
                    <Calendar size={14} aria-hidden="true" />
                    {interview.date} à {interview.time}
                  </span>
                  {interview.rsvpToken ? (
                    <Link
                      to={`/rsvp/${interview.rsvpToken}`}
                      className="rc-link"
                      style={{ fontSize: 12 }}
                    >
                      Lien RSVP limité (/rsvp/{interview.rsvpToken})
                    </Link>
                  ) : null}
                </div>
              </div>

              {interview.hasConflict ? (
                <div className="rc-alert rc-alert--warning" style={{ marginTop: 'var(--space-4)' }}>
                  <AlertTriangle size={18} aria-hidden="true" />
                  <span>
                    <strong>Conflit détecté :</strong> {interview.conflictNote}
                  </span>
                </div>
              ) : null}

              <div
                className="rc-row"
                style={{
                  marginTop: 'var(--space-4)',
                  paddingTop: 'var(--space-3)',
                  borderTop: '1px solid var(--border)',
                  justifyContent: 'space-between',
                }}
              >
                <div className="rc-row" style={{ flex: 1 }}>
                  <select
                    className="rc-select-inline"
                    value={wForm.evaluatorName}
                    onChange={(e) =>
                      setWithdrawalForm((prev) => ({
                        ...prev,
                        [interview.id]: { ...wForm, evaluatorName: e.target.value },
                      }))
                    }
                  >
                    {interview.evaluators.map((ev) => (
                      <option key={ev} value={ev}>
                        {ev}
                      </option>
                    ))}
                  </select>
                  <input
                    type="text"
                    className="rc-input-inline"
                    style={{ flex: 1, minWidth: 200 }}
                    placeholder="Motif obligatoire en cas de désistement..."
                    value={wForm.reason}
                    onChange={(e) =>
                      setWithdrawalForm((prev) => ({
                        ...prev,
                        [interview.id]: { ...wForm, reason: e.target.value },
                      }))
                    }
                  />
                  <Button
                    variant="secondary"
                    size="sm"
                    icon={UserMinus}
                    onClick={() => handleRecordWithdrawal(interview)}
                  >
                    Déclarer désistement
                  </Button>
                </div>

                <Button
                  variant="primary"
                  size="sm"
                  icon={Sparkles}
                  loading={Boolean(loadingByInterview[interview.id])}
                  onClick={() => handleGenerateProposals(interview)}
                >
                  Proposer des alternatives
                </Button>
              </div>

              {errorByInterview[interview.id] ? (
                <div className="rc-alert rc-alert--warning" style={{ marginTop: 'var(--space-3)' }}>
                  <span>{errorByInterview[interview.id]}</span>
                </div>
              ) : null}

              {options.length > 0 ? (
                <div
                  style={{
                    marginTop: 'var(--space-4)',
                    padding: 'var(--space-4)',
                    borderRadius: 'var(--radius)',
                    background: 'var(--purple-100)',
                    border: '1px solid var(--purple-200)',
                  }}
                >
                  <div className="rc-row-between" style={{ marginBottom: 'var(--space-3)' }}>
                    <strong>Alternatives ordonnées (IA — approbation humaine requise)</strong>
                    <span className="rc-pill">1 seule approbation pour tout le lot</span>
                  </div>

                  <div className="rc-stack-sm">
                    {options.map((opt) => {
                      const active = opt.id === selectedOptionByInterview[interview.id];
                      return (
                        <label
                          key={opt.id}
                          style={{
                            display: 'block',
                            padding: 'var(--space-3)',
                            borderRadius: 'var(--radius)',
                            border: `1px solid ${active ? 'var(--navy-900)' : 'var(--border)'}`,
                            background: 'var(--surface)',
                            cursor: 'pointer',
                          }}
                        >
                          <div className="rc-row" style={{ gap: 8 }}>
                            <input
                              type="radio"
                              name={`opt-${interview.id}`}
                              checked={active}
                              onChange={() =>
                                setSelectedOptionByInterview((prev) => ({
                                  ...prev,
                                  [interview.id]: opt.id,
                                }))
                              }
                            />
                            <strong>{opt.title}</strong>
                          </div>
                          <p className="rc-muted" style={{ marginTop: 4, fontSize: 13 }}>
                            {opt.description}
                          </p>
                          <div
                            className="rc-row"
                            style={{ marginTop: 8, fontSize: 13, gap: 10, flexWrap: 'wrap' }}
                          >
                            <span>
                              <strong>Avant :</strong> {opt.before.date} {opt.before.time} (
                              {opt.before.evaluators.join(', ')})
                            </span>
                            <ArrowRight size={14} aria-hidden="true" />
                            <span>
                              <strong>Après :</strong> {opt.after.date} {opt.after.time} (
                              {opt.after.evaluators.join(', ')})
                              {opt.strategy === 'ask_candidate'
                                ? ' · Nouveau créneau demandé au candidat'
                                : ''}
                            </span>
                          </div>
                        </label>
                      );
                    })}
                  </div>

                  {selectedOpt ? (
                    <div className="rc-row" style={{ marginTop: 'var(--space-3)' }}>
                      <input
                        type="text"
                        className="rc-input-inline"
                        style={{ flex: 1 }}
                        placeholder="Motif / confirmation de reprogrammation..."
                        value={reasonsByInterview[interview.id] ?? ''}
                        onChange={(e) =>
                          setReasonsByInterview((prev) => ({
                            ...prev,
                            [interview.id]: e.target.value,
                          }))
                        }
                      />
                      <Button
                        variant="primary"
                        size="sm"
                        icon={CheckCircle2}
                        onClick={() => handleApproveProposal(interview)}
                      >
                        Approuver &amp; appliquer
                      </Button>
                    </div>
                  ) : null}
                </div>
              ) : null}

              {(interview.history || []).length > 0 ? (
                <div style={{ marginTop: 'var(--space-4)' }}>
                  <div className="rc-row" style={{ gap: 6, marginBottom: 6 }}>
                    <History size={14} aria-hidden="true" />
                    <span className="rc-kpi__label">Historique complet de planification</span>
                  </div>
                  <div className="rc-stack-sm">
                    {interview.history.map((h, idx) => (
                      <div key={`${interview.id}-h-${idx}`} className="rc-muted" style={{ fontSize: 12 }}>
                        <RefreshCw size={11} style={{ marginRight: 4 }} aria-hidden="true" />
                        <strong>{h.date}</strong> · {h.actor} · {h.from} → {h.to} ({h.strategy})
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
