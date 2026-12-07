import { useCallback, useState } from 'react';
import { CalendarDays, SlidersHorizontal } from 'lucide-react';
import { api, requestsOnDate } from '../api/client';
import type { Category, Language, RequestCard, Role } from '../api/types';
import { categoryLabel, localDate, number, translator } from '../i18n';
import { useResource } from '../hooks/useResource';
import { useDebounced } from '../hooks/useDebounced';
import { Header } from '../components/Header';
import { MockBadge } from '../components/MockBadge';
import { RequestRow } from '../components/RequestRow';
import { Segmented } from '../components/Segmented';
import { SearchField } from '../components/SearchField';
import { Feedback } from '../components/Feedback';

const pageSize = 50;
type StatusFilter = 'all' | 'pending' | 'on_hold';
type CategoryFilter = 'all' | Category;

export function RequestsScreen({ lang, role, asOf, initial, autofocus, initialDate, open }: {
  lang: Language; role: Role; asOf: string; initial?: Category; autofocus?: boolean; initialDate?: string; open: (id: string) => void;
}) {
  const t = translator(lang);
  const [status, setStatus] = useState<StatusFilter>('all');
  const [category, setCategory] = useState<CategoryFilter>(initial ?? 'all');
  const [date, setDate] = useState(initialDate ?? '');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const q = useDebounced(search);
  const load = useCallback((signal: AbortSignal) => {
    const filters = {
      role, q, status: status === 'all' ? undefined : status,
      category: category === 'all' ? undefined : category,
    };
    return date ? requestsOnDate(date, filters, signal)
      : api.requests({ ...filters, limit: pageSize, offset: page * pageSize }, signal);
  }, [role, q, status, category, date, page]);
  const { result, error, retry } = useResource(load);
  const items = result?.data.items ?? [];
  const groups = new Map<string, RequestCard[]>();
  for (const item of items) {
    if (date && date !== item.created) continue;
    const group = groups.get(item.created) ?? [];
    group.push(item);
    groups.set(item.created, group);
  }
  const previousDay = new Date(Date.parse(asOf) - 86400000).toISOString().slice(0, 10);

  return (
    <>
      <Header title={t('Assistance Requests')} lang={lang} action={result?.mock && <MockBadge lang={lang} />} />
      <div className="list-controls">
        <Segmented<StatusFilter> label={t('Status')} value={status} onChange={value => { setPage(0); setStatus(value); }}
          options={[{ value: 'all', label: t('All') }, { value: 'pending', label: t(role === 'staff' ? 'In Progress' : 'Pending') }, { value: 'on_hold', label: t('On Hold') }]} />
        <div className="filter-row">
          <SearchField label={t('Search requests')} value={search} autoFocus={autofocus} onChange={value => { setPage(0); setSearch(value); }} />
          <label className="category-select">
            <SlidersHorizontal size={17} aria-hidden="true" />
            <select value={category} aria-label={t('Category')} onChange={event => { setPage(0); setCategory(event.target.value as CategoryFilter); }}>
              <option value="all">{t('All categories')}</option>
              {Object.entries(categoryLabel).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
            </select>
          </label>
        </div>
        {date && <button className="outline-btn clear-date" onClick={() => setDate('')}><CalendarDays size={16} /> {localDate(date, lang)} ×</button>}
      </div>
      <div className="grouped-list">
        {error ? <Feedback message={t('The service is unavailable right now.')} retry={retry} retryLabel={t('Try again')} />
          : !result ? <Feedback message={t('Loading…')} />
          : !groups.size ? <Feedback message={t('No matching requests.')} />
          : [...groups].map(([day, group]) => (
            <section className="day-group" key={day}>
              <h2>{day === asOf ? t('Today') : day === previousDay ? t('Yesterday') : localDate(day, lang)} <span className="count-badge">{number(group.length, lang)}</span></h2>
              <div className="rows">{group.map(item => <RequestRow key={item.id} {...{ item, lang, role, open }} />)}</div>
            </section>
          ))}
        {!date && result && result.data.total > pageSize && <div className="pagination">
          {page > 0 && <button className="outline-btn" onClick={() => setPage(page - 1)}>{t('Back')}</button>}
          {(page + 1) * pageSize < result.data.total && <button className="outline-btn" onClick={() => setPage(page + 1)}>{t('Show more')}</button>}
        </div>}
      </div>
    </>
  );
}
