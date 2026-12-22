import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { CalendarClock, MapPin, Video, ClipboardEdit, AlertTriangle, CheckCircle2, ChevronDown, ChevronUp } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { DashboardWelcome, KpiCard } from '../../components/DashboardWidgets.jsx';
import { useAuth } from '../../auth/useAuth.js';
import { useRecruitmentStore } from '../../services/recruitmentService.js';
import { demo } from '../../services/agentApi.js';
import { frDay } from '../../utils/frDate.js';
import { InterviewPreparation } from '../../components/assessor/InterviewPreparation.jsx';
import { useMyKits } from '../../components/assessor/useMyKits.js';

export default function OperationnelInterviewsPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const { interviews, evaluations } = useRecruitmentStore();

  const [openPrep, setOpenPrep] = useState('');
  const kitState = useMyKits(!demo);
  // Live: the backend already returns only this assessor's interviews (its list carries no panel names).
  const myInterviews = demo
    ? interviews.filter((item) => !user?.name || item.evaluators.includes(user.name))
    : interviews;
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
          to="/evaluations"
        />
        <KpiCard
          label="Évaluations soumises"
          value={submittedEvalsCount}
          hint="Fiches verrouillées"
          icon={CheckCircle2}
          accent="success"
          to="/evaluations"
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
            const place = interview.modality || interview.location || 'Lieu à confirmer';
            const isVideo = place.toLowerCase().includes('visio');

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
                      {[interview.recruitmentTitle || interview.jobTitle, interview.type].filter(Boolean).join(' · ')}
                    </p>
                  </div>

                  <div className="rc-row">
                    {interview.recruitmentId ? (
                      <Link to={`/recrutements/${interview.recruitmentId}`} className="rc-link">
                        Voir le recrutement
                      </Link>
                    ) : null}
                    {!demo ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        icon={openPrep === interview.id ? ChevronUp : ChevronDown}
                        aria-expanded={openPrep === interview.id}
                        onClick={() => setOpenPrep(openPrep === interview.id ? '' : interview.id)}
                      >
                        Préparer l’entretien
                      </Button>
                    ) : null}
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => navigate(`/evaluations?fiche=${encodeURIComponent(interview.id)}`)}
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
                    {frDay(interview.date)} à {interview.time} ({interview.durationMinutes} min)
                  </span>
                  <span className="rc-pill">
                    {isVideo ? <Video size={14} aria-hidden="true" /> : <MapPin size={14} aria-hidden="true" />}
                    {place}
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
                {!demo && openPrep === interview.id ? (
                  <InterviewPreparation
                    interviewId={interview.id}
                    kits={{ ...kitState, kit: kitState.kits?.get(interview.id) }}
                  />
                ) : null}
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
