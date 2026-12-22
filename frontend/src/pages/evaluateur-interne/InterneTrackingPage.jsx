import { BellRing } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { remindMissingEvaluation, useRecruitmentStore } from '../../services/recruitmentService.js';

export default function InterneTrackingPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { evaluations } = useRecruitmentStore();

  async function handleRemind(ev) {
    try {
      await remindMissingEvaluation({
        evaluationId: ev.id,
        actor: user?.name || 'Amel Khelifi',
      });
      showToast({
        message: `Relance envoyée à ${ev.evaluatorName} pour la fiche de ${ev.candidateName}.`,
        tone: 'info',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Action refusée par le serveur.', tone: 'error' });
    }
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Suivi des évaluations</h1>
          <p className="rc-page-header__subtitle">
            Détection des fiches manquantes ou en brouillon et relance des évaluateurs.
          </p>
        </div>
      </div>

      <Card>
        <div className="rc-table-wrap">
          <table className="rc-table">
            <thead>
              <tr>
                <th>Candidat</th>
                <th>Dossier</th>
                <th>Évaluateur</th>
                <th>Statut fiche</th>
                <th>Dernière mise à jour</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {evaluations.map((ev) => (
                <tr key={ev.id}>
                  <td><strong>{ev.candidateName}</strong></td>
                  <td>{ev.recruitmentId}</td>
                  <td>{ev.evaluatorName}</td>
                  <td>
                    <StatusBadge
                      status={
                        ev.status === 'submitted'
                          ? 'accepted'
                          : ev.status === 'draft'
                            ? 'progress'
                            : 'rejected'
                      }
                      label={
                        ev.status === 'submitted'
                          ? 'Soumise'
                          : ev.status === 'draft'
                            ? 'Brouillon'
                            : 'Manquante'
                      }
                    />
                  </td>
                  <td>{ev.updatedAt || 'Aucune'}</td>
                  <td>
                    {ev.status !== 'submitted' ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        icon={BellRing}
                        onClick={() => handleRemind(ev)}
                      >
                        Relancer
                      </Button>
                    ) : (
                      <span className="rc-muted">Complet</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
