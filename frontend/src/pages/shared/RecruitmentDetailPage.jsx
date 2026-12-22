import { useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, FileText, Users } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { ForbiddenPage } from './ErrorPages.jsx';
import { useAuth } from '../../auth/useAuth.js';
import { ROLES } from '../../config/navConfig.js';
import { APPLICATION_STAGES, SKILL_TIER_KEYS } from '../../config/workflow.js';
import { useRecruitmentStore } from '../../services/recruitmentService.js';
import { displayRef, joinMeta } from '../../utils/displayRef.js';

export default function RecruitmentDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { recruitments, candidates, interviews } = useRecruitmentStore();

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

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <div className="rc-row" style={{ marginBottom: 'var(--space-2)' }}>
            <Button variant="ghost" size="sm" icon={ArrowLeft} onClick={() => navigate(-1)}>
              Retour
            </Button>
            <span className="rc-pill" title={rec.id}>{displayRef(rec.id)}</span>
            <StatusBadge status={rec.status} />
          </div>
          <h1>{rec.title}</h1>
          <p className="rc-page-header__subtitle">
            {joinMeta(rec.department, rec.location, rec.contractType)}
            {joinMeta(rec.department, rec.location, rec.contractType) ? ' · ' : ''}Acteur ayant la main :{' '}
            <strong>{rec.currentActor}</strong>
          </p>
        </div>
      </div>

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

    </div>
  );
}
