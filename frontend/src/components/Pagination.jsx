import { ChevronLeft, ChevronRight } from 'lucide-react';
import { Button } from './Button.jsx';
import { useI18n } from '../i18n/index.jsx';
import './Pagination.css';

export function Pagination({
  page,
  totalItems,
  pageSize = 5,
  pageSizeOptions,
  onPageSizeChange,
  onPageChange,
}) {
  const { t } = useI18n();
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));
  if (totalItems === 0) return null;

  const safePage = Math.min(Math.max(1, page), totalPages);
  const start = (safePage - 1) * pageSize + 1;
  const end = Math.min(totalItems, safePage * pageSize);

  const pageNumbers = [];
  for (let i = 1; i <= totalPages; i += 1) {
    pageNumbers.push(i);
  }

  return (
    <div className="rc-pagination" role="navigation" aria-label="Pagination">
      <div className="rc-pagination__left">
        <span className="rc-pagination__info">
          {t('common.rangeOf', {
            start,
            end,
            total: totalItems,
            plural: totalItems > 1 ? 's' : '',
          })}
        </span>
        {pageSizeOptions && onPageSizeChange ? (
          <label className="rc-pagination__size">
            <span>{t('common.perPage')}</span>
            <select
              className="rc-pagination__select"
              value={pageSize}
              onChange={(e) => onPageSizeChange(Number(e.target.value))}
            >
              {pageSizeOptions.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>

      <div className="rc-pagination__controls">
        <Button
          variant="secondary"
          size="sm"
          icon={ChevronLeft}
          disabled={safePage <= 1}
          onClick={() => onPageChange(safePage - 1)}
        >
          {t('common.previous')}
        </Button>

        <div className="rc-pagination__pages" role="group" aria-label="Pages">
          {pageNumbers.map((num) => (
            <button
              key={num}
              type="button"
              className={`rc-pagination__num ${num === safePage ? 'rc-pagination__num--active' : ''}`.trim()}
              aria-current={num === safePage ? 'page' : undefined}
              onClick={() => onPageChange(num)}
            >
              {num}
            </button>
          ))}
        </div>

        <Button
          variant="secondary"
          size="sm"
          disabled={safePage >= totalPages}
          onClick={() => onPageChange(safePage + 1)}
        >
          <span>{t('common.next')}</span>
          <ChevronRight size={15} aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}
