import { useSearchParams } from 'react-router-dom';

/**
 * Search, filter, sort and pagination kept in the URL (?q=, ?statut=, ?tri=, ?page=), so a dashboard figure can
 * link to an already filtered list and the list survives a refresh or the back button.
 *
 * filters / sorts: ordered objects { key: { label, test } } and { key: { label, compare } }; the first key of each
 * is the default and is left out of the URL.
 */
export function useListControls(items, { filters, sorts, search, pageSize = 10 }) {
  const [params, setParams] = useSearchParams();
  const firstFilter = Object.keys(filters)[0];
  const firstSort = Object.keys(sorts)[0];
  const q = params.get('q') || '';
  const filter = Object.hasOwn(filters, params.get('statut') || '') ? params.get('statut') : firstFilter;
  const sort = Object.hasOwn(sorts, params.get('tri') || '') ? params.get('tri') : firstSort;

  const set = (key, value, fallback) => setParams((prev) => {
    const next = new URLSearchParams(prev);
    if (!value || value === fallback) next.delete(key); else next.set(key, value);
    if (key !== 'page') next.delete('page');
    return next;
  }, { replace: true });

  const needle = q.trim().toLocaleLowerCase('fr');
  const matched = items
    .filter((item) => filters[filter].test(item))
    .filter((item) => !needle || String(search(item) || '').toLocaleLowerCase('fr').includes(needle));
  const sorted = [...matched].sort(sorts[sort].compare);
  const pages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const page = Math.min(pages, Math.max(1, Number(params.get('page')) || 1));

  return {
    q, filter, sort, page, pages,
    count: sorted.length,
    total: items.length,
    visible: sorted.slice((page - 1) * pageSize, page * pageSize),
    filtered: Boolean(needle) || filter !== firstFilter,
    setQ: (value) => set('q', value, ''),
    setFilter: (value) => set('statut', value, firstFilter),
    setSort: (value) => set('tri', value, firstSort),
    setPage: (value) => set('page', String(value), '1'),
    reset: () => setParams((prev) => {
      const next = new URLSearchParams(prev);
      ['q', 'statut', 'tri', 'page'].forEach((k) => next.delete(k));
      return next;
    }, { replace: true }),
  };
}
