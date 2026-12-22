import { useState } from 'react';
import { ChevronLeft, ChevronRight, Search } from 'lucide-react';

/** Search box, filter chips and sort menu for a list driven by useListControls. */
export function ListToolbar({ controls, filters, sorts, placeholder = 'Rechercher…', noun = 'élément(s)' }) {
  const { q, setQ, filter, setFilter, sort, setSort, count, total, filtered, reset } = controls;
  // The box keeps its own text: the URL updates asynchronously and would drop keystrokes typed quickly.
  const [text, setText] = useState(q);
  const clear = () => { setText(''); reset(); };
  return (
    <div className="rc-list-toolbar">
      <label className="rc-list-toolbar__search">
        <Search size={16} aria-hidden="true" />
        <input type="search" value={text} placeholder={placeholder} aria-label={placeholder}
          onChange={(e) => { setText(e.target.value); setQ(e.target.value); }} />
      </label>
      <div className="rc-list-toolbar__chips" role="group" aria-label="Filtrer">
        {Object.entries(filters).map(([key, f]) => (
          <button key={key} type="button" aria-pressed={filter === key}
            className={`rc-chip ${filter === key ? 'rc-chip--on' : ''}`} onClick={() => setFilter(key)}>
            {f.label}
          </button>
        ))}
      </div>
      <label className="rc-list-toolbar__sort">
        <span className="rc-muted">Trier :</span>
        <select className="rc-select-inline" value={sort} onChange={(e) => setSort(e.target.value)}>
          {Object.entries(sorts).map(([key, s]) => <option key={key} value={key}>{s.label}</option>)}
        </select>
      </label>
      <span className="rc-muted rc-list-toolbar__count">
        {filtered ? `${count} sur ${total} ${noun}` : `${total} ${noun}`}
        {filtered ? <> · <button type="button" className="rc-link" onClick={clear}>Effacer les filtres</button></> : null}
      </span>
    </div>
  );
}

/** Previous / next pages; nothing when everything fits on one page. */
export function Pager({ controls }) {
  const { page, pages, setPage } = controls;
  if (pages <= 1) return null;
  return (
    <nav className="rc-pager" aria-label="Pagination">
      <button type="button" className="rc-btn-icon" disabled={page <= 1} aria-label="Page précédente"
        onClick={() => setPage(page - 1)}><ChevronLeft size={16} aria-hidden="true" /></button>
      <span>Page {page} sur {pages}</span>
      <button type="button" className="rc-btn-icon" disabled={page >= pages} aria-label="Page suivante"
        onClick={() => setPage(page + 1)}><ChevronRight size={16} aria-hidden="true" /></button>
    </nav>
  );
}
