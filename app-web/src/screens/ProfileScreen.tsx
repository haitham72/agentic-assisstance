import { useCallback, useState } from 'react';
import { CalendarDays, Search } from 'lucide-react';
import { api } from '../api/client';
import type { Category, Language, ProfileRange, Role } from '../api/types';
import { categoryColor, categoryLabel, money, number, translator } from '../i18n';
import { useResource } from '../hooks/useResource';
import { Header } from '../components/Header';
import { Avatar } from '../components/Avatar';
import { MockBadge } from '../components/MockBadge';
import { Feedback } from '../components/Feedback';
import { SearchField } from '../components/SearchField';
import { RequestRow } from '../components/RequestRow';
import { Segmented } from '../components/Segmented';
import { Sheet } from '../components/Sheet';
import { DonutChart } from '../charts/DonutChart';

const ranges = [
  { value: 'all', label: 'All Time' }, { value: '7d', label: '7 days' },
  { value: '30d', label: '30 days' }, { value: '90d', label: '90 days' },
] as const;
type Filter = 'all' | Category;

export function ProfileScreen({ reference, lang, role, back, open }: {
  reference: string; lang: Language; role: Role; back: () => void; open: (id: string) => void;
}) {
  const [range, setRange] = useState<ProfileRange>('all');
  const [category, setCategory] = useState<Filter>('all');
  const [searchOpen, toggleSearch] = useState(false);
  const [search, setSearch] = useState('');
  const [dateOpen, setDateOpen] = useState(false);
  const t = translator(lang);
  const load = useCallback((signal: AbortSignal) => api.profile(reference, range, role, signal), [reference, range, role]);
  const { result, error, retry } = useResource(load);
  const data = result?.data;
  const person = data?.person;
  const matching = data?.items.filter(item =>
    (category === 'all' || item.category === category) &&
    [item.reference, item.name_en, item.name_ar, item.category_label].some(value => value.toLowerCase().includes(search.trim().toLowerCase()))) ?? [];

  return (
    <div className="profile-page">
      <Header title={t('Beneficiary Profile')} lang={lang} back={back} action={result?.mock && <MockBadge lang={lang} />} />
      {person && <div className="profile-person">
        <Avatar photo={person.photo_url} initials={person.initials} seed={person.person_reference} size={72} />
        <h2 dir="auto">{lang === 'ar' ? person.name_ar || person.name_en : person.name_en}</h2>
        <p className="person-meta"><bdi>{person.emirates_id_masked ?? person.person_reference}</bdi>
          {person.nationality && <><span className="meta-dot" />{t(person.nationality)}</>}</p>
      </div>}
      <div className="page-pad">
        <div className="range-row" role="group" aria-label={t('Date')}>
          {ranges.map(option => <button key={option.value} aria-pressed={range === option.value} onClick={() => setRange(option.value)}>{t(option.label)}</button>)}
          <button className="icon-btn" aria-label={t('Date')} onClick={() => setDateOpen(true)}><CalendarDays size={21} /></button>
        </div>
        {error ? <Feedback message={t('The service is unavailable right now.')} retry={retry} retryLabel={t('Try again')} />
          : !result ? <Feedback message={t('Loading…')} />
          : !data ? <Feedback message={t('Beneficiary unavailable.')} />
          : <>
            <section className="profile-summary">
              <h3>{t('Total Assistance Amount')}</h3>
              <strong className="hero-total">{money(data.total_assistance_aed, lang, 2)}</strong>
              <div className="profile-data">
                <DonutChart lang={lang} entries={data.by_category.map(entry => ({
                  label: t(categoryLabel[entry.category]), value: entry.count, color: categoryColor[entry.category],
                }))} center={<><span>{t('Requests')}</span><strong>{number(data.by_category.reduce((total, entry) => total + entry.count, 0), lang)}</strong></>} />
                <div className="profile-legend">
                  {data.by_category.map(entry => (
                    <div className="profile-legend-row" key={entry.category}>
                      <span>{t(categoryLabel[entry.category])}<span className="count-badge">{number(entry.count, lang)}</span></span>
                      <strong style={{ color: categoryColor[entry.category] }}>{entry.amount_aed ? money(entry.amount_aed, lang) : '—'}</strong>
                    </div>
                  ))}
                </div>
              </div>
            </section>
            <section className="profile-requests">
              <div className="section-row">
                <h2>{t('Assistance Requests')} <span className="count-badge">{number(data.requests_count, lang)}</span></h2>
                <button className="icon-btn" aria-label={t('Search requests')} onClick={() => {
                  toggleSearch(!searchOpen);
                  if (searchOpen) setSearch('');
                }}><Search /></button>
              </div>
              {searchOpen && <SearchField label={t('Search requests')} value={search} onChange={setSearch} autoFocus />}
              <Segmented<Filter> label={t('Category')} value={category} onChange={setCategory} options={[
                { value: 'all', label: t('All') }, { value: 'cash', label: t('Cash') },
                { value: 'office', label: t('Office Help') }, { value: 'medical', label: t('Medical') },
              ]} />
              <div className="rows">
                {matching.length ? matching.map(item => <RequestRow key={item.id} {...{ item, lang, role, open }} />)
                  : <Feedback message={t('No matching requests.')} />}
              </div>
            </section>
          </>}
      </div>
      {dateOpen && <Sheet title={t('Date')} lang={lang} close={() => setDateOpen(false)}>
        <div className="sheet-options">{ranges.map(option => <button className="outline-btn" key={option.value}
          onClick={() => { setRange(option.value); setDateOpen(false); }}>{t(option.label)}</button>)}</div>
      </Sheet>}
    </div>
  );
}
