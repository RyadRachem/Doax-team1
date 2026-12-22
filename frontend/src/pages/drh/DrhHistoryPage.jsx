import { useState } from 'react';
import { Download } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { Pagination } from '../../components/Pagination.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { useToast } from '../../components/useToast.js';
import { useRecruitmentStore } from '../../services/recruitmentService.js';

const PAGE_SIZE = 8;

export default function DrhHistoryPage() {
  const { showToast } = useToast();
  const { auditHistory } = useRecruitmentStore();
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);

  const filtered = auditHistory.filter(
    (item) =>
      !query.trim() ||
      item.action.toLowerCase().includes(query.toLowerCase()) ||
      item.actor.toLowerCase().includes(query.toLowerCase()) ||
      item.recruitmentId.toLowerCase().includes(query.toLowerCase()),
  );

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const paginated = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  function handleExport() {
    window.print();
    showToast({
      message: 'Export PDF / impression du journal d’audit déclenché.',
      tone: 'info',
    });
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Historique complet &amp; audit</h1>
          <p className="rc-page-header__subtitle">
            Journal chronologique des versions, décisions, auteurs et dates avec export PDF.
          </p>
        </div>
        <Button variant="secondary" icon={Download} onClick={handleExport}>
          Exporter en PDF
        </Button>
      </div>

      <div className="rc-toolbar">
        <input
          type="search"
          className="rc-input-inline"
          style={{ minWidth: 280 }}
          placeholder="Filtrer par dossier, acteur ou action..."
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setPage(1);
          }}
        />
        <span className="rc-muted">{filtered.length} entrée(s)</span>
      </div>

      <Card>
        {filtered.length === 0 ? (
          <EmptyState
            title="Aucune entrée trouvée"
            description="Modifiez votre filtre de recherche pour consulter l'historique d'audit."
          />
        ) : (
          <>
            <div className="rc-table-wrap">
              <table className="rc-table">
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Acteur</th>
                    <th>Rôle</th>
                    <th>Dossier</th>
                    <th>Action tracée</th>
                  </tr>
                </thead>
                <tbody>
                  {paginated.map((entry) => (
                    <tr key={entry.id} className="rc-table__row-hover">
                      <td style={{ whiteSpace: 'nowrap' }}>{entry.date}</td>
                      <td><strong>{entry.actor}</strong></td>
                      <td><span className="rc-pill">{entry.role}</span></td>
                      <td>{entry.recruitmentId}</td>
                      <td>{entry.action}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              page={safePage}
              totalItems={filtered.length}
              pageSize={PAGE_SIZE}
              onPageChange={setPage}
            />
          </>
        )}
      </Card>
    </div>
  );
}
