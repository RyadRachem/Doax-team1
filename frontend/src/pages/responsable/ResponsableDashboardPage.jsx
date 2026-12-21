import { Link, useNavigate } from 'react-router-dom';
import {
  Plus,
  ArrowRight,
  FolderKanban,
  Undo2,
  ClipboardList,
  CheckCircle2,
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
import { getWorkflowSteps, useRecruitmentStore } from '../../services/recruitmentService.js';

export default function ResponsableDashboardPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { recruitments, auditHistory } = useRecruitmentStore();
  const steps = getWorkflowSteps();

  const activeCount = recruitments.filter((r) => r.status !== 'rejected' && r.status !== 'closed').length;
  const returnedItems = recruitments.filter((r) => r.status === 'returned');
  const unlockedGrids = recruitments.filter((r) => r.currentStep === 3 && !r.gridLocked);
  const waitingDecisionItems = recruitments.filter((r) => r.currentStep === 9);

  const pendingActions = [
    ...returnedItems.map((r) => ({
      id: `ret-${r.id}`,
      title: `${r.id} · ${r.title}`,
      meta: 'Demande retournée par la DRH — précisions attendues',
      to: '/mes-demandes',
      actionLabel: 'Compléter',
    })),
    ...unlockedGrids.map((r) => ({
      id: `grid-${r.id}`,
      title: `${r.id} · Grille d'évaluation`,
      meta: 'Étape 3 — Validation et verrouillage de la grille',
      to: '/grilles-evaluation',
      actionLabel: 'Valider',
    })),
    ...waitingDecisionItems.map((r) => ({
      id: `dec-${r.id}`,
      title: `${r.id} · Décision finale`,
      meta: 'Étape 9 — Accord conjoint avec la DRH',
      to: '/decisions-finales',
      actionLabel: 'Décider',
    })),
  ];

  const phaseSegments = [
    { key: 'cadrage', label: '1–3 · Cadrage & Grille', count: recruitments.filter((r) => r.currentStep <= 3).length, tone: 'navy' },
    { key: 'sourcing', label: '4–5 · Offre & Présélection', count: recruitments.filter((r) => r.currentStep === 4 || r.currentStep === 5).length, tone: 'purple' },
    { key: 'entretiens', label: '6–7 · Entretiens & Évaluation', count: recruitments.filter((r) => r.currentStep === 6 || r.currentStep === 7).length, tone: 'warning' },
    { key: 'cloture', label: '8–9 · Synthèse & Décision', count: recruitments.filter((r) => r.currentStep >= 8).length, tone: 'success' },
  ];

  return (
    <div className="rc-page">
      <DashboardWelcome
        firstName={user?.firstName}
        roleLabel="Responsable"
        subtitle="Pilotez vos demandes de recrutement, verrouillez vos grilles d'évaluation et suivez l'avancement sur les 9 étapes."
        actions={
          <>
            <Button variant="secondary" icon={ClipboardList} onClick={() => navigate('/grilles-evaluation')}>
              Grilles d&apos;évaluation
            </Button>
            <Button variant="primary" icon={Plus} onClick={() => navigate('/mes-demandes')}>
              Nouvelle demande
            </Button>
          </>
        }
      />

      <div className="rc-kpi-grid">
        <KpiCard
          label="Dossiers actifs"
          value={activeCount}
          hint="Sur le workflow en 9 étapes"
          icon={FolderKanban}
          accent="navy"
        />
        <KpiCard
          label="Retours à préciser"
          value={returnedItems.length}
          hint="Action attendue de votre part"
          icon={Undo2}
          accent="warning"
        />
        <KpiCard
          label="Grilles à verrouiller"
          value={unlockedGrids.length}
          hint="Étape 3 · Critères de sélection"
          icon={ClipboardList}
          accent="purple"
        />
        <KpiCard
          label="Décisions finales"
          value={waitingDecisionItems.length}
          hint="En attente d'accord conjoint"
          icon={CheckCircle2}
          accent="success"
        />
      </div>

      <div className="rc-dash-grid">
        <div className="rc-dash-main">
          <Card>
            <div className="rc-row-between" style={{ marginBottom: 'var(--space-4)' }}>
              <div>
                <h2>Avancement des recrutements</h2>
                <p className="rc-muted">Suivi détaillé par étape et acteur responsable.</p>
              </div>
              <Button variant="ghost" size="sm" onClick={() => navigate('/mes-demandes')}>
                Gérer mes demandes
              </Button>
            </div>

            {recruitments.length === 0 ? (
              <EmptyState
                title="Aucun recrutement en cours"
                description="Créez votre première demande de recrutement pour lancer le workflow."
                actionLabel="Nouvelle demande"
                onAction={() => navigate('/mes-demandes')}
              />
            ) : (
              <div className="rc-table-wrap">
                <table className="rc-table">
                  <thead>
                    <tr>
                      <th>Dossier</th>
                      <th>Poste</th>
                      <th>Progression (1–9)</th>
                      <th>Acteur</th>
                      <th>Statut</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recruitments.map((rec) => {
                      const stepMeta = steps.find((s) => s.step === rec.currentStep);
                      const progressPct = Math.round((rec.currentStep / 9) * 100);
                      return (
                        <tr key={rec.id} className="rc-table__row-hover">
                          <td>
                            <strong>{rec.id}</strong>
                          </td>
                          <td>
                            <div>{rec.title}</div>
                            <div className="rc-muted">{rec.location} · {rec.contractType}</div>
                          </td>
                          <td>
                            <div className="rc-step-progress">
                              <span>
                                Étape {rec.currentStep}/9 — {stepMeta?.label}
                              </span>
                              <div className="rc-step-progress__track" aria-hidden="true">
                                <div
                                  className="rc-step-progress__fill"
                                  style={{ width: `${progressPct}%` }}
                                />
                              </div>
                            </div>
                          </td>
                          <td>
                            <span className="rc-pill">{rec.currentActor}</span>
                          </td>
                          <td>
                            <StatusBadge status={rec.status} />
                          </td>
                          <td>
                            <Link to={`/recrutements/${rec.id}`} className="rc-link rc-row" style={{ gap: 4 }}>
                              <span>Suivi</span>
                              <ArrowRight size={14} aria-hidden="true" />
                            </Link>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>

        <div className="rc-dash-aside">
          <PendingActionsCard
            title="Actions prioritaires"
            items={pendingActions}
            emptyTitle="Aucune action en attente"
            emptyDescription="Toutes vos demandes et grilles sont à jour."
          />
          <PipelineDistributionCard
            title="Répartition par phase"
            subtitle="Vue synthétique des 9 étapes"
            segments={phaseSegments}
            total={recruitments.length}
          />
          <ActivityFeedCard events={auditHistory} limit={4} />
        </div>
      </div>
    </div>
  );
}
