import { useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, FileText, Users } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { ForbiddenPage } from './ErrorPages.jsx';
import { useAuth } from '../../auth/useAuth.js';
import { ROLES } from '../../config/navConfig.js';
import { APPLICATION_STAGES, SKILL_TIER_KEYS } from '../../config/workflow.js';
import { getWorkflowSteps, useRecruitmentStore } from '../../services/recruitmentService.js';

export default function RecruitmentDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { recruitments, candidates, interviews, auditHistory } = useRecruitmentStore();
  const steps = getWorkflowSteps();

  const rec = recruitments.find((r) => r.id === id);

  if (!rec) {
    return (
      <Card>
        <EmptyState
          icon={FileText}
          title="Dossier introuvable"
          description={`Aucun recrutement ne correspond à l'identifiant ${id}.`}
          action={
            <Button variant="primary" onClick={() => navigate(-1)}>
              Retour
            </Button>
          }
        />
      </Card>
    );
  }

  const allRecInterviews = interviews.filter((i) => i.recruitmentId === rec.id);
  const isOperational = user?.role === ROLES.EVALUATEUR_OPERATIONNEL;
  const assignedInterviews = isOperational
    ? allRecInterviews.filter((i) => !user?.name || i.evaluators.includes(user.name))
    : allRecInterviews;

  if (isOperational && assignedInterviews.length === 0) {
    return <ForbiddenPage />;
  }

  const assignedCandidateIds = new Set(assignedInterviews.map((i) => i.candidateId));
  const recCandidates = isOperational
    ? candidates.filter((c) => c.recruitmentId === rec.id && assignedCandidateIds.has(c.id))
    : candidates.filter((c) => c.recruitmentId === rec.id);
  const recInterviews = assignedInterviews;
  const recHistory = auditHistory.filter((h) => h.recruitmentId === rec.id);

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <div className="rc-row" style={{ marginBottom: 'var(--space-2)' }}>
            <Button variant="ghost" size="sm" icon={ArrowLeft} onClick={() => navigate(-1)}>
              Retour
            </Button>
            <span className="rc-pill">{rec.id}</span>
            <StatusBadge status={rec.status} />
          </div>
          <h1>{rec.title}</h1>
          <p className="rc-page-header__subtitle">
            {rec.department} · {rec.location} · {rec.contractType} · Acteur ayant la main :{' '}
            <strong>{rec.currentActor}</strong>
          </p>
        </div>
      </div>

      <Card>
        <h2 style={{ marginBottom: 'var(--space-4)' }}>Suivi du processus en 9 étapes</h2>
        <div className="rc-stepper">
          {steps.map((s) => {
            const isDone = s.step < rec.currentStep;
            const isCurrent = s.step === rec.currentStep;
            return (
              <div
                key={s.key}
                className={`rc-step ${isDone ? 'rc-step--done' : ''} ${isCurrent ? 'rc-step--current' : ''}`}
              >
                <span className="rc-step__num">
                  Étape {s.step} {isDone ? '✓' : isCurrent ? '• En cours' : ''}
                </span>
                <span className="rc-step__title">{s.label}</span>
                <span className="rc-step__actor">{s.actor}</span>
              </div>
            );
          })}
        </div>
      </Card>

      <div className="rc-split-grid">
        <Card>
          <h2 style={{ marginBottom: 'var(--space-3)' }}>Besoin &amp; Grille ({rec.gridVersion})</h2>
          <p>{rec.justification}</p>
          <div className="rc-stack-sm" style={{ marginTop: 'var(--space-4)' }}>
            {rec.skills.map((s) => (
              <div key={s.name} className="rc-row-between">
                <span>
                  <strong>{s.name}</strong> ({SKILL_TIER_KEYS[s.tier] || s.level || s.tier})
                </span>
                <span className="rc-pill">{s.weight} %</span>
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <h2 style={{ marginBottom: 'var(--space-3)' }}>
            Candidats ({recCandidates.length}) &amp; Entretiens ({recInterviews.length})
          </h2>
          {recCandidates.length === 0 ? (
            <p className="rc-muted">Aucune candidature enregistrée pour le moment.</p>
          ) : (
            <div className="rc-stack-sm">
              {recCandidates.map((c) => (
                <div
                  key={c.id}
                  className="rc-row-between"
                  style={{
                    padding: 'var(--space-2) var(--space-3)',
                    border: '1px solid var(--border)',
                    borderRadius: 'var(--radius)',
                  }}
                >
                  <span className="rc-row" style={{ gap: 6 }}>
                    <Users size={15} aria-hidden="true" />
                    <strong>{c.name}</strong>
                  </span>
                  <span className="rc-pill">
                    {c.matchScore} % · {APPLICATION_STAGES[c.stage]?.label || c.stage}
                  </span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card>
        <h2 style={{ marginBottom: 'var(--space-3)' }}>Chronologie des actions</h2>
        {recHistory.length === 0 ? (
          <p className="rc-muted">Aucune action récente enregistrée sur ce dossier.</p>
        ) : (
          <div className="rc-stack-sm">
            {recHistory.map((h) => (
              <div key={h.id} className="rc-row" style={{ gap: 'var(--space-3)' }}>
                <CheckCircle2 size={16} aria-hidden="true" />
                <span className="rc-muted">{h.date}</span>
                <strong>{h.actor}</strong>
                <span>— {h.action}</span>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
