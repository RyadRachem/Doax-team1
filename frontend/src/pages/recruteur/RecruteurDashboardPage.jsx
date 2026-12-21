import { Link, useNavigate } from 'react-router-dom';
import {
  Users,
  Megaphone,
  FileSpreadsheet,
  ArrowRight,
  CalendarClock,
  AlertCircle,
} from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import {
  ActivityFeedCard,
  DashboardWelcome,
  KpiCard,
  PendingActionsCard,
  PipelineDistributionCard,
} from '../../components/DashboardWidgets.jsx';
import { useAuth } from '../../auth/useAuth.js';
import { useRecruitmentStore } from '../../services/recruitmentService.js';

const KANBAN_GROUPS = [
  { key: 'cadrage', label: '1–3 · Cadrage & Grille', match: (r) => r.currentStep <= 3 },
  { key: 'sourcing', label: '4–5 · Offre & Présélection', match: (r) => r.currentStep === 4 || r.currentStep === 5 },
  { key: 'entretiens', label: '6–7 · Entretiens & Éval.', match: (r) => r.currentStep === 6 || r.currentStep === 7 },
  { key: 'cloture', label: '8–9 · Synthèse & Décision', match: (r) => r.currentStep >= 8 },
];

export default function RecruteurDashboardPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { recruitments, candidates, interviews, auditHistory } = useRecruitmentStore();

  const toReviewCount = candidates.filter((c) => c.stage === 'review').length;
  const shortlistedCount = candidates.filter((c) => c.stage === 'shortlisted').length;
  const interviewCount = candidates.filter((c) => c.stage === 'interview').length;
  const rejectedCount = candidates.filter((c) => c.stage === 'rejected').length;
  const returnedOffers = recruitments.filter((r) => r.offer?.status === 'returned');

  const pendingActions = [
    ...(toReviewCount > 0
      ? [
          {
            id: 'cv-review',
            title: `${toReviewCount} candidature(s) à trier`,
            meta: 'Tri initial et présélection des profils',
            to: '/candidatures',
            actionLabel: 'Examiner',
          },
        ]
      : []),
    ...returnedOffers.map((r) => ({
      id: `off-ret-${r.id}`,
      title: `${r.id} · Offre à ajuster`,
      meta: 'Retour DRH sur la stratégie ou les canaux',
      to: '/offres-et-strategies',
      actionLabel: 'Modifier',
    })),
    ...(interviews.length > 0
      ? [
          {
            id: 'followup-iv',
            title: `${interviews.length} entretien(s) en suivi`,
            meta: 'Coordination candidats et retours d’entretien',
            to: '/suivi-candidats',
            actionLabel: 'Suivre',
          },
        ]
      : []),
  ];

  const candidateSegments = [
    { key: 'review', label: 'À examiner', count: toReviewCount, tone: 'warning' },
    { key: 'shortlisted', label: 'Présélectionnés', count: shortlistedCount, tone: 'purple' },
    { key: 'interview', label: 'En entretien', count: interviewCount, tone: 'navy' },
    { key: 'rejected', label: 'Non retenus', count: rejectedCount, tone: 'success' },
  ];

  return (
    <div className="rc-page">
      <DashboardWelcome
        firstName={user?.firstName}
        roleLabel="Recruteur"
        subtitle="Pilotez le pipeline des candidatures, ajustez les offres et préparez les synthèses d'évaluation."
        actions={
          <>
            <Button variant="secondary" icon={Megaphone} onClick={() => navigate('/offres-et-strategies')}>
              Offres
            </Button>
            <Button variant="primary" icon={Users} onClick={() => navigate('/candidatures')}>
              Candidatures ({toReviewCount})
            </Button>
          </>
        }
      />

      <div className="rc-kpi-grid">
        <KpiCard
          label="CV à examiner"
          value={toReviewCount}
          hint="En attente de tri initial"
          icon={Users}
          accent="navy"
        />
        <KpiCard
          label="Entretiens suivis"
          value={interviews.length}
          hint="Planifiés ou réalisés"
          icon={CalendarClock}
          accent="purple"
        />
        <KpiCard
          label="Offres à ajuster"
          value={returnedOffers.length}
          hint="Retours DRH sur les annonces"
          icon={AlertCircle}
          accent="warning"
        />
        <KpiCard
          label="Total candidatures"
          value={candidates.length}
          hint="Sur l'ensemble des postes actifs"
          icon={FileSpreadsheet}
          accent="success"
        />
      </div>

      <div className="rc-dash-grid">
        <div className="rc-dash-main">
          {recruitments.length === 0 ? (
            <Card>
              <EmptyState
                title="Aucun poste actif dans le pipeline"
                description="Les dossiers validés par la DRH apparaîtront dans le tableau kanban."
              />
            </Card>
          ) : (
            <div className="rc-kanban">
              {KANBAN_GROUPS.map((col) => {
                const items = recruitments.filter(col.match);
                return (
                  <div key={col.key} className="rc-kanban__col">
                    <div className="rc-kanban__head">
                      <span>{col.label}</span>
                      <span className="rc-pill">{items.length}</span>
                    </div>
                    {items.length === 0 ? (
                      <p className="rc-muted">Aucun dossier</p>
                    ) : (
                      items.map((rec) => {
                        const recCandCount = candidates.filter((c) => c.recruitmentId === rec.id).length;
                        return (
                          <div key={rec.id} className="rc-kanban__item">
                            <div className="rc-row-between">
                              <strong>{rec.id}</strong>
                              <StatusBadge status={rec.status} />
                            </div>
                            <div>{rec.title}</div>
                            <div className="rc-muted">
                              {rec.location} · {recCandCount} candidat(s)
                            </div>
                            <Link to={`/recrutements/${rec.id}`} className="rc-link rc-row" style={{ gap: 4 }}>
                              <span>Ouvrir</span>
                              <ArrowRight size={14} aria-hidden="true" />
                            </Link>
                          </div>
                        );
                      })
                    )}
                  </div>
                );
              })}
            </div>
          )}

          <Card>
            <div className="rc-row-between">
              <div>
                <h2>Synthèses prêtes pour transmission</h2>
                <p className="rc-muted">
                  Consolidez les fiches d&apos;évaluation verrouillées et transmettez le comparatif final à la DRH.
                </p>
              </div>
              <Button variant="secondary" icon={FileSpreadsheet} onClick={() => navigate('/syntheses')}>
                Voir les synthèses
              </Button>
            </div>
          </Card>
        </div>

        <div className="rc-dash-aside">
          <PendingActionsCard
            title="Tâches du jour"
            items={pendingActions}
            emptyTitle="Aucune tâche urgente"
            emptyDescription="Le pipeline candidatures et les offres sont à jour."
          />
          <PipelineDistributionCard
            title="Entonnoir des candidatures"
            subtitle="Répartition par étape candidat"
            segments={candidateSegments}
            total={candidates.length}
          />
          <ActivityFeedCard events={auditHistory} limit={4} />
        </div>
      </div>
    </div>
  );
}
