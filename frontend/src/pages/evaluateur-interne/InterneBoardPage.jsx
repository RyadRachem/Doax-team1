import { Link, useNavigate } from 'react-router-dom';
import { Calendar, ClipboardCheck, AlertTriangle, ListChecks, ArrowRight } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import {
  ActivityFeedCard,
  DashboardWelcome,
  KpiCard,
  PendingActionsCard,
} from '../../components/DashboardWidgets.jsx';
import { useAuth } from '../../auth/useAuth.js';
import { useRecruitmentStore } from '../../services/recruitmentService.js';
import { displayRef } from '../../utils/displayRef';

export default function InterneBoardPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { recruitments, interviews, evaluations, auditHistory } = useRecruitmentStore();

  const conflicts = interviews.filter((i) => i.hasConflict);
  const missingEvals = evaluations.filter((e) => e.status !== 'submitted');
  const activeRecruitments = recruitments.filter((r) => r.currentStep >= 5);

  const pendingActions = [
    ...conflicts.map((i) => ({
      id: `conf-${i.id}`,
      title: `Conflit horaire · ${i.candidateName}`,
      meta: i.conflictNote || `${i.date} à ${i.time}`,
      to: '/planning',
      actionLabel: 'Reprogrammer',
    })),
    ...missingEvals.map((e) => ({
      id: `ev-${e.id}`,
      title: `Fiche en attente · ${e.candidateName}`,
      meta: `Évaluateur : ${e.evaluatorName}`,
      to: '/suivi-evaluations',
      actionLabel: 'Relancer',
    })),
  ];

  return (
    <div className="rc-page">
      <DashboardWelcome
        firstName={user?.firstName}
        roleLabel="Évaluateur interne"
        subtitle="Pilotez les plans d'évaluation, résolvez les conflits de planning et suivez la complétude des fiches."
        actions={
          <>
            <Button variant="secondary" icon={ClipboardCheck} onClick={() => navigate('/plans-d-evaluation')}>
              Plans d&apos;évaluation
            </Button>
            <Button variant="primary" icon={Calendar} onClick={() => navigate('/planning')}>
              Voir le planning
            </Button>
          </>
        }
      />

      <div className="rc-kpi-grid">
        <KpiCard
          label="Entretiens planifiés"
          value={interviews.length}
          hint="Tous dossiers confondus"
          icon={Calendar}
          accent="navy"
          to="/planning"
        />
        <KpiCard
          label="Conflits détectés"
          value={conflicts.length}
          hint="À reprogrammer rapidement"
          icon={AlertTriangle}
          accent="warning"
          to="/planning"
        />
        <KpiCard
          label="Fiches non soumises"
          value={missingEvals.length}
          hint="Brouillons ou manquantes"
          icon={ListChecks}
          accent="purple"
          to="/suivi-evaluations"
        />
        <KpiCard
          label="Dossiers en évaluation"
          value={activeRecruitments.length}
          hint="Étape 5 et plus"
          icon={ClipboardCheck}
          accent="success"
          to="/plans-d-evaluation"
        />
      </div>

      {conflicts.length > 0 ? (
        <div className="rc-alert rc-alert--warning">
          <AlertTriangle size={18} aria-hidden="true" />
          <span>
            {conflicts.length} conflit(s) horaire(s) détecté(s) sur le planning. Rendez-vous dans l&apos;onglet Planning pour appliquer une reprogrammation.
          </span>
        </div>
      ) : null}

      <div className="rc-dash-grid">
        <div className="rc-dash-main">
          <Card>
            <div className="rc-row-between" style={{ marginBottom: 'var(--space-4)' }}>
              <div>
                <h2>Avancement par dossier</h2>
                <p className="rc-muted">Version de grille verrouillée et taux de soumission des fiches.</p>
              </div>
              <Button variant="ghost" size="sm" onClick={() => navigate('/suivi-evaluations')}>
                Suivi des fiches
              </Button>
            </div>

            {activeRecruitments.length === 0 ? (
              <EmptyState
                title="Aucun dossier en phase d'évaluation"
                description="Les dossiers apparaîtront ici à partir de la phase de présélection."
              />
            ) : (
              <div className="rc-table-wrap">
                <table className="rc-table">
                  <thead>
                    <tr>
                      <th>Dossier</th>
                      <th>Poste</th>
                      <th>Grille</th>
                      <th>Entretiens</th>
                      <th>Fiches soumises</th>
                      <th>Détail</th>
                    </tr>
                  </thead>
                  <tbody>
                    {activeRecruitments.map((rec) => {
                      const recInts = interviews.filter((i) => i.recruitmentId === rec.id);
                      const recEvals = evaluations.filter((e) => e.recruitmentId === rec.id);
                      const doneEvals = recEvals.filter((e) => e.status === 'submitted').length;
                      return (
                        <tr key={rec.id} className="rc-table__row-hover">
                          <td><strong title={rec.id}>{displayRef(rec.id)}</strong></td>
                          <td>{rec.title}</td>
                          <td>
                            <StatusBadge
                              status={rec.gridLocked ? 'accepted' : 'progress'}
                              label={rec.gridVersion}
                            />
                          </td>
                          <td>{recInts.length}</td>
                          <td>
                            {doneEvals} / {recEvals.length}
                          </td>
                          <td>
                            <Link to={`/recrutements/${rec.id}`} className="rc-link rc-row" style={{ gap: 4 }}>
                              <span>Consulter</span>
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
            title="Conflits & relances"
            items={pendingActions}
            emptyTitle="Planning sans conflit"
            emptyDescription="Toutes les fiches et créneaux sont à jour."
          />
          <ActivityFeedCard events={auditHistory} limit={4} />
        </div>
      </div>
    </div>
  );
}
