import { Link, useNavigate } from 'react-router-dom';
import { Inbox, Megaphone, CheckCircle2, Clock, ArrowRight } from 'lucide-react';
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
import { daysBetween } from '../../config/workflow.js';
import { useAuth } from '../../auth/useAuth.js';
import { useRecruitmentStore } from '../../services/recruitmentService.js';

export default function DrhDashboardPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { recruitments, auditHistory } = useRecruitmentStore();

  const pendingRequests = recruitments.filter((r) => r.currentStep === 2 && r.status === 'waiting');
  const pendingOffers = recruitments.filter(
    (r) => r.posting?.status === 'waiting' || r.strategy?.status === 'waiting',
  );
  const pendingDecisions = recruitments.filter(
    (r) => r.currentStep === 9 && !r.finalDecision?.chosenCandidateId,
  );
  const maxDays = Math.max(
    0,
    ...recruitments.map((r) => (r.pendingSince ? daysBetween(r.pendingSince) : r.daysPending || 0)),
  );

  const pendingActions = [
    ...pendingRequests.map((r) => {
      const days = r.pendingSince ? daysBetween(r.pendingSince) : r.daysPending || 0;
      return {
        id: `req-${r.id}`,
        title: `${r.id} · ${r.title}`,
        meta: `Demande de ${r.requestedBy} · En attente depuis ${days} j`,
        to: '/demandes',
        actionLabel: 'Examiner',
      };
    }),
    ...pendingOffers.map((r) => ({
      id: `off-${r.id}`,
      title: `${r.id} · ${r.posting?.status === 'waiting' ? "Validation d'offre" : 'Validation de stratégie'}`,
      meta: r.posting?.status === 'waiting' ? 'Étape 3 — Annonce de recrutement' : 'Étape 4 — Stratégie & canaux de diffusion',
      to: '/offres-et-strategies',
      actionLabel: 'Approuver',
    })),
    ...pendingDecisions.map((r) => ({
      id: `dec-${r.id}`,
      title: `${r.id} · Décision finale`,
      meta: 'Étape 9 — Clôture conjointe DRH / Responsable',
      to: '/decisions-finales',
      actionLabel: 'Trancher',
    })),
  ];

  const statusSegments = [
    { key: 'waiting', label: 'En attente de validation', count: recruitments.filter((r) => r.status === 'waiting').length, tone: 'warning' },
    { key: 'progress', label: 'En cours de traitement', count: recruitments.filter((r) => r.status === 'progress').length, tone: 'purple' },
    { key: 'accepted', label: 'Validés / Clôturés', count: recruitments.filter((r) => r.status === 'accepted' || r.status === 'closed').length, tone: 'success' },
    { key: 'returned', label: 'Retournés / Refusés', count: recruitments.filter((r) => r.status === 'returned' || r.status === 'rejected').length, tone: 'navy' },
  ];

  return (
    <div className="rc-page">
      <DashboardWelcome
        firstName={user?.firstName}
        roleLabel="DRH"
        subtitle="Supervisez les validations prioritaires, approuvez les stratégies de diffusion et arbitrez les décisions finales."
        actions={
          <>
            <Button variant="secondary" icon={Inbox} onClick={() => navigate('/demandes')}>
              Demandes ({pendingRequests.length})
            </Button>
            <Button variant="primary" icon={CheckCircle2} onClick={() => navigate('/decisions-finales')}>
              Décisions ({pendingDecisions.length})
            </Button>
          </>
        }
      />

      <div className="rc-kpi-grid">
        <KpiCard
          label="Demandes à examiner"
          value={pendingRequests.length}
          hint="Étape 2 · Validation DRH"
          icon={Inbox}
          accent="navy"
        />
        <KpiCard
          label="Offres à approuver"
          value={pendingOffers.length}
          hint="Étape 4 · Stratégie & canaux"
          icon={Megaphone}
          accent="purple"
        />
        <KpiCard
          label="Décisions conjointes"
          value={pendingDecisions.length}
          hint="Étape 9 · Clôture officielle"
          icon={CheckCircle2}
          accent="success"
        />
        <KpiCard
          label="Ancienneté max en attente"
          value={`${maxDays} j`}
          hint="Indicateur de délai SLA"
          icon={Clock}
          accent="warning"
        />
      </div>

      <div className="rc-dash-grid">
        <div className="rc-dash-main">
          <Card>
            <div className="rc-row-between" style={{ marginBottom: 'var(--space-4)' }}>
              <div>
                <h2>File prioritaire DRH</h2>
                <p className="rc-muted">Dossiers classés par ancienneté et statut de validation.</p>
              </div>
              <Button variant="ghost" size="sm" icon={Megaphone} onClick={() => navigate('/offres-et-strategies')}>
                Voir les offres
              </Button>
            </div>

            {recruitments.length === 0 ? (
              <EmptyState
                title="Aucun dossier dans la file"
                description="Les nouvelles demandes de recrutement apparaîtront ici."
              />
            ) : (
              <div className="rc-table-wrap">
                <table className="rc-table">
                  <thead>
                    <tr>
                      <th>Dossier</th>
                      <th>Poste</th>
                      <th>Demandeur</th>
                      <th>Ancienneté</th>
                      <th>Statut</th>
                      <th>Détail</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recruitments.map((rec) => (
                      <tr key={rec.id} className="rc-table__row-hover">
                        <td><strong>{rec.id}</strong></td>
                        <td>
                          <div>{rec.title}</div>
                          <div className="rc-muted">Étape {rec.currentStep}/9 · {rec.currentActor}</div>
                        </td>
                        <td>{rec.requestedBy}</td>
                        <td>
                          <span className="rc-pill">
                            <Clock size={13} aria-hidden="true" />
                            {rec.pendingSince ? daysBetween(rec.pendingSince) : rec.daysPending || 0} jour(s)
                          </span>
                        </td>
                        <td><StatusBadge status={rec.status} /></td>
                        <td>
                          <Link to={`/recrutements/${rec.id}`} className="rc-link rc-row" style={{ gap: 4 }}>
                            <span>Ouvrir</span>
                            <ArrowRight size={14} aria-hidden="true" />
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <PipelineDistributionCard
            title="Performance & état du portefeuille"
            subtitle="Répartition des dossiers par statut de traitement"
            segments={statusSegments}
            total={recruitments.length}
          />
        </div>

        <div className="rc-dash-aside">
          <PendingActionsCard
            title="Validations & décisions attendues"
            items={pendingActions}
            emptyTitle="File DRH à jour"
            emptyDescription="Aucune validation ni décision finale en attente."
          />
          <ActivityFeedCard events={auditHistory} limit={5} />
        </div>
      </div>
    </div>
  );
}
