import { Link, useNavigate } from 'react-router-dom';
import { CalendarClock, MapPin, Video, ClipboardEdit, AlertTriangle, CheckCircle2 } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { DashboardWelcome, KpiCard } from '../../components/DashboardWidgets.jsx';
import { useAuth } from '../../auth/useAuth.js';
import { useRecruitmentStore } from '../../services/recruitmentService.js';

export default function OperationnelInterviewsPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const { interviews, evaluations } = useRecruitmentStore();

  const myInterviews = interviews.filter(
    (item) => !user?.name || item.evaluators.includes(user.name),
  );
  const myEvalIds = new Set(myInterviews.map((i) => i.id));
  const pendingEvalsCount = evaluations.filter(
    (e) => myEvalIds.has(e.interviewId) && e.status !== 'submitted',
  ).length;
  const submittedEvalsCount = evaluations.filter(
    (e) => myEvalIds.has(e.interviewId) && e.status === 'submitted',
  ).length;

  return (
    <div className="rc-page">
      <DashboardWelcome
        firstName={user?.firstName}
        roleLabel="Évaluateur opérationnel"
        subtitle="Consultez vos entretiens assignés, préparez vos grilles de compétences et soumettez vos évaluations."
        actions={
          <>
            <Button variant="secondary" onClick={() => navigate('/mes-disponibilites')}>
              Gérer mes disponibilités
            </Button>
            <Button variant="primary" icon={ClipboardEdit} onClick={() => navigate('/evaluations')}>
              Ouvrir mes fiches
            </Button>
          </>
        }
      />

      <div className="rc-kpi-grid">
        <KpiCard
          label="Entretiens assignés"
          value={myInterviews.length}
          hint="Candidats qui vous sont attribués"
          icon={CalendarClock}
          accent="navy"
        />
        <KpiCard
          label="Fiches à compléter"
          value={pendingEvalsCount}
          hint="Brouillons ou en attente"
          icon={ClipboardEdit}
          accent="purple"
        />
        <KpiCard
          label="Évaluations soumises"
          value={submittedEvalsCount}
          hint="Fiches verrouillées"
          icon={CheckCircle2}
          accent="success"
        />
      </div>

      {myInterviews.length === 0 ? (
        <Card>
          <EmptyState
            icon={CalendarClock}
            title="Aucun entretien assigné"
            description="Vos prochains entretiens apparaîtront ici dès qu’ils seront planifiés par l’évaluateur interne."
          />
        </Card>
      ) : (
        <div className="rc-stack">
          {myInterviews.map((interview) => {
            const evalSheet = evaluations.find((e) => e.interviewId === interview.id);
            const isVideo = interview.modality.toLowerCase().includes('visio');

            return (
              <Card key={interview.id}>
                <div className="rc-row-between">
                  <div className="rc-stack-sm">
                    <div className="rc-row">
                      <h2>{interview.candidateName}</h2>
                      <StatusBadge
                        status={
                          interview.hasConflict
                            ? 'returned'
                            : interview.candidateReply === 'accepted'
                              ? 'accepted'
                              : 'waiting'
                        }
                        label={
                          interview.hasConflict
                            ? 'À reprogrammer'
                            : interview.candidateReply === 'accepted'
                              ? 'Confirmé candidat'
                              : 'Réponse en attente'
                        }
                      />
                    </div>
                    <p className="rc-muted">
                      {interview.recruitmentTitle} · {interview.type}
                    </p>
                  </div>

                  <div className="rc-row">
                    <Link to={`/recrutements/${interview.recruitmentId}`} className="rc-link">
                      Dossier {interview.recruitmentId}
                    </Link>
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => navigate('/evaluations')}
                    >
                      {evalSheet?.locked ? 'Consulter la fiche' : 'Évaluer'}
                    </Button>
                  </div>
                </div>

                {interview.hasConflict ? (
                  <div className="rc-alert rc-alert--warning" style={{ marginTop: 'var(--space-3)' }}>
                    <AlertTriangle size={18} aria-hidden="true" />
                    <span>{interview.conflictNote}</span>
                  </div>
                ) : null}

                <div className="rc-row" style={{ marginTop: 'var(--space-4)' }}>
                  <span className="rc-pill">
                    <CalendarClock size={14} aria-hidden="true" />
                    {interview.date} à {interview.time} ({interview.durationMinutes} min)
                  </span>
                  <span className="rc-pill">
                    {isVideo ? <Video size={14} aria-hidden="true" /> : <MapPin size={14} aria-hidden="true" />}
                    {interview.modality}
                  </span>
                </div>

                <div style={{ marginTop: 'var(--space-4)' }}>
                  <p className="rc-kpi__label" style={{ marginBottom: 'var(--space-2)' }}>
                    Compétences attribuées pour cet entretien :
                  </p>
                  <div className="rc-row">
                    {interview.assignedSkills.map((skill) => (
                      <span key={skill} className="rc-pill">
                        {skill}
                      </span>
                    ))}
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
