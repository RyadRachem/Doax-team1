import { useState } from 'react';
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
import { Pagination } from '../../components/Pagination.jsx';
import {
  ActivityFeedCard,
  DashboardWelcome,
  KpiCard,
  PendingActionsCard,
  PipelineDistributionCard,
} from '../../components/DashboardWidgets.jsx';
import { Reveal } from '../../components/Motion.jsx';
import { useAuth } from '../../auth/useAuth.js';
import { useI18n } from '../../i18n/index.jsx';
import { getWorkflowSteps, useRecruitmentStore } from '../../services/recruitmentService.js';

export default function ResponsableDashboardPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { t, tr } = useI18n();
  const { recruitments, auditHistory } = useRecruitmentStore();
  const steps = getWorkflowSteps();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(5);

  const totalPages = Math.max(1, Math.ceil(recruitments.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const paginatedRecruitments = recruitments.slice(
    (safePage - 1) * pageSize,
    safePage * pageSize,
  );

  const activeCount = recruitments.filter((r) => r.status !== 'rejected' && r.status !== 'closed').length;
  const returnedItems = recruitments.filter((r) => r.status === 'returned');
  const unlockedGrids = recruitments.filter((r) => r.currentStep === 3 && !r.gridLocked);
  const waitingDecisionItems = recruitments.filter((r) => r.currentStep === 9);

  const pendingActions = [
    ...returnedItems.map((r) => ({
      id: `ret-${r.id}`,
      title: `${r.id} · ${r.title}`,
      meta: t('dashboard.returnedMeta'),
      to: '/mes-demandes',
      actionLabel: t('dashboard.actionComplete'),
    })),
    ...unlockedGrids.map((r) => ({
      id: `grid-${r.id}`,
      title: `${r.id} · ${tr('Grille d’évaluation')}`,
      meta: t('dashboard.gridMeta'),
      to: '/grilles-evaluation',
      actionLabel: t('dashboard.actionValidate'),
    })),
    ...waitingDecisionItems.map((r) => ({
      id: `dec-${r.id}`,
      title: `${r.id} · ${tr('Décisions finales')}`,
      meta: t('dashboard.decisionMeta'),
      to: '/decisions-finales',
      actionLabel: t('dashboard.actionDecide'),
    })),
  ];

  const phaseSegments = [
    { key: 'cadrage', label: t('dashboard.phase1'), count: recruitments.filter((r) => r.currentStep <= 3).length, tone: 'navy' },
    { key: 'sourcing', label: t('dashboard.phase2'), count: recruitments.filter((r) => r.currentStep === 4 || r.currentStep === 5).length, tone: 'purple' },
    { key: 'entretiens', label: t('dashboard.phase3'), count: recruitments.filter((r) => r.currentStep === 6 || r.currentStep === 7).length, tone: 'warning' },
    { key: 'cloture', label: t('dashboard.phase4'), count: recruitments.filter((r) => r.currentStep >= 8).length, tone: 'success' },
  ];

  return (
    <div className="rc-page">
      <DashboardWelcome
        firstName={user?.firstName}
        roleLabel="Responsable"
        subtitle={t('dashboard.responsableSubtitle')}
        actions={
          <>
            <Button variant="secondary" icon={ClipboardList} onClick={() => navigate('/grilles-evaluation')}>
              {t('dashboard.evalGridsBtn')}
            </Button>
            <Button variant="primary" icon={Plus} onClick={() => navigate('/mes-demandes')}>
              {t('common.newRequest')}
            </Button>
          </>
        }
      />

      <div className="rc-kpi-grid">
        <Reveal delay={40}>
          <KpiCard
            label={t('dashboard.activeFiles')}
            value={activeCount}
            hint={t('dashboard.activeFilesHint')}
            icon={FolderKanban}
            accent="navy"
          />
        </Reveal>
        <Reveal delay={90}>
          <KpiCard
            label={t('dashboard.returnedFiles')}
            value={returnedItems.length}
            hint={t('dashboard.returnedFilesHint')}
            icon={Undo2}
            accent="warning"
          />
        </Reveal>
        <Reveal delay={140}>
          <KpiCard
            label={t('dashboard.gridsToLock')}
            value={unlockedGrids.length}
            hint={t('dashboard.gridsToLockHint')}
            icon={ClipboardList}
            accent="purple"
          />
        </Reveal>
        <Reveal delay={190}>
          <KpiCard
            label={t('dashboard.finalDecisions')}
            value={waitingDecisionItems.length}
            hint={t('dashboard.finalDecisionsHint')}
            icon={CheckCircle2}
            accent="success"
          />
        </Reveal>
      </div>

      <div className="rc-dash-grid">
        <div className="rc-dash-main">
          <Reveal delay={120}>
            <Card>
            <div className="rc-row-between" style={{ marginBottom: 'var(--space-4)' }}>
              <div>
                <h2>{t('dashboard.progressTitle')}</h2>
                <p className="rc-muted">{t('dashboard.progressSubtitle')}</p>
              </div>
              <Button variant="ghost" size="sm" onClick={() => navigate('/mes-demandes')}>
                {t('dashboard.manageRequests')}
              </Button>
            </div>

            {recruitments.length === 0 ? (
              <EmptyState
                title={t('dashboard.emptyRecruitmentsTitle')}
                description={t('dashboard.emptyRecruitmentsDesc')}
                actionLabel={t('common.newRequest')}
                onAction={() => navigate('/mes-demandes')}
              />
            ) : (
              <>
                <div className="rc-table-wrap rc-table-wrap--no-scroll">
                  <table className="rc-table rc-table--fit">
                    <thead>
                      <tr>
                        <th style={{ width: '16%' }}>{t('dashboard.colDossier')}</th>
                        <th style={{ width: '26%' }}>{t('dashboard.colPosition')}</th>
                        <th style={{ width: '26%' }}>{t('dashboard.colProgress')}</th>
                        <th style={{ width: '19%' }}>{t('dashboard.colStatus')}</th>
                        <th style={{ width: '13%' }}>{t('dashboard.colAction')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {paginatedRecruitments.map((rec) => {
                        const stepMeta = steps.find((s) => s.step === rec.currentStep);
                        const progressPct = Math.round((rec.currentStep / 9) * 100);
                        return (
                          <tr key={rec.id} className="rc-table__row-hover">
                            <td className="rc-table__cell-nowrap">
                              <strong>{rec.id}</strong>
                            </td>
                            <td>
                              <div>{rec.title}</div>
                              <div className="rc-muted">{rec.location} · {tr(rec.contractType)}</div>
                            </td>
                            <td>
                              <div className="rc-step-progress rc-step-progress--fit">
                                <span>
                                  {t('common.stepOf', { step: rec.currentStep })} — {tr(stepMeta?.label)}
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
                              <StatusBadge status={rec.status} size="sm" />
                            </td>
                            <td className="rc-table__cell-nowrap">
                              <Link to={`/recrutements/${rec.id}`} className="rc-link rc-row" style={{ gap: 4 }}>
                                <span>{t('common.followUp')}</span>
                                <ArrowRight size={14} aria-hidden="true" />
                              </Link>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <Pagination
                  page={safePage}
                  totalItems={recruitments.length}
                  pageSize={pageSize}
                  pageSizeOptions={[5, 10]}
                  onPageSizeChange={(nextSize) => {
                    setPageSize(nextSize);
                    setPage(1);
                  }}
                  onPageChange={setPage}
                />
              </>
            )}
            </Card>
          </Reveal>
        </div>

        <div className="rc-dash-aside">
          <Reveal delay={160}>
            <PendingActionsCard
              title={t('dashboard.priorityActions')}
              items={pendingActions}
              emptyTitle={t('dashboard.priorityEmptyTitle')}
              emptyDescription={t('dashboard.priorityEmptyDesc')}
            />
          </Reveal>
          <Reveal delay={220}>
            <PipelineDistributionCard
              title={t('dashboard.phaseDistribution')}
              subtitle={t('dashboard.phaseSubtitle')}
              segments={phaseSegments}
              total={recruitments.length}
            />
          </Reveal>
          <Reveal delay={280}>
            <ActivityFeedCard title={t('dashboard.recentActivity')} events={auditHistory} limit={4} />
          </Reveal>
        </div>
      </div>
    </div>
  );
}
