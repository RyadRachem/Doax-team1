import { ChevronLeft, ChevronRight } from 'lucide-react';
import { Button } from './Button.jsx';
import './Pagination.css';

export function Pagination({
  page,
  totalItems,
  pageSize = 8,
  onPageChange,
}) {
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));
  if (totalItems <= pageSize) return null;

  const safePage = Math.min(Math.max(1, page), totalPages);
  const start = (safePage - 1) * pageSize + 1;
  const end = Math.min(totalItems, safePage * pageSize);

  return (
    <div className="rc-pagination" role="navigation" aria-label="Pagination">
      <span className="rc-pagination__info">
        {start}–{end} sur {totalItems}
      </span>
      <div className="rc-pagination__controls">
        <Button
          variant="secondary"
          size="sm"
          icon={ChevronLeft}
          disabled={safePage <= 1}
          onClick={() => onPageChange(safePage - 1)}
        >
          Précédent
        </Button>
        <span className="rc-pagination__page">
          Page {safePage} / {totalPages}
        </span>
        <Button
          variant="secondary"
          size="sm"
          disabled={safePage >= totalPages}
          onClick={() => onPageChange(safePage + 1)}
        >
          <span>Suivant</span>
          <ChevronRight size={15} aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}
