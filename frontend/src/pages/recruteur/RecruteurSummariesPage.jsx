import { Send } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useRecruitmentStore } from '../../services/recruitmentService.js';

export default function RecruteurSummariesPage() {
  const { showToast } = useToast();
  const { recruitments, candidates, evaluations } = useRecruitmentStore();

  const evaluatedCandidates = candidates.filter(
    (c) => c.stage === 'interview' || c.stage === 'finalist' || c.stage === 'shortlisted',
  );

  function handleTransmit(recTitle) {
    showToast({
      message: `Synthèse comparative pour « ${recTitle} » transmise à la DRH et au Responsable.`,
      tone: 'success',
    });
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Synthèses comparatives</h1>
          <p className="rc-page-header__subtitle">
            Notes consolidées depuis les fiches d&apos;évaluation verrouillées avant décision finale.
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
                <th>Adéquation CV</th>
                <th>Fiche d&apos;évaluation</th>
                <th>Score consolidé</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {evaluatedCandidates.map((cand) => {
                const rec = recruitments.find((r) => r.id === cand.recruitmentId);
                const sheet = evaluations.find((e) => e.candidateId === cand.id);
                const avg = sheet
                  ? (
                      sheet.criteria.reduce(
                        (acc, cr) => acc + Number(cr.score || 0) * Number(cr.weight || 0),
                        0,
                      ) /
                      Math.max(
                        1,
                        sheet.criteria.reduce((acc, cr) => acc + Number(cr.weight || 0), 0),
                      )
                    ).toFixed(1)
                  : cand.consolidatedScore ?? '—';

                return (
                  <tr key={cand.id}>
                    <td>
                      <strong>{cand.name}</strong>
                    </td>
                    <td>{rec?.title}</td>
                    <td>{cand.matchScore} %</td>
                    <td>
                      <StatusBadge
                        status={sheet?.locked ? 'accepted' : 'waiting'}
                        label={sheet?.locked ? 'Verrouillée' : 'En attente'}
                      />
                    </td>
                    <td>
                      <strong>{avg !== '—' ? `${avg} / 20` : '—'}</strong>
                    </td>
                    <td>
                      <Button
                        variant="secondary"
                        size="sm"
                        icon={Send}
                        onClick={() => handleTransmit(rec?.title)}
                      >
                        Transmettre DRH
                      </Button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
