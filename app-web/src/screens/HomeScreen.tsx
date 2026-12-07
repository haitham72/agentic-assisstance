import { useCallback, useState } from 'react';
import type { ReactNode } from 'react';
import { Armchair, Banknote, Bell, CalendarDays, Plus, Search, ShieldPlus, SlidersHorizontal } from 'lucide-react';
import { api } from '../api/client';
import type { Category, Language, Role } from '../api/types';
import { categoryColor, categoryLabel, localDate, money, number, translator } from '../i18n';
import { useResource } from '../hooks/useResource';
import { Avatar } from '../components/Avatar';
import { Feedback } from '../components/Feedback';
import { MockBadge } from '../components/MockBadge';
import { RequestRow } from '../components/RequestRow';
import { Sheet } from '../components/Sheet';

const types = [
  { category: 'cash', Icon: Banknote },
  { category: 'office', Icon: Armchair },
  { category: 'medical', Icon: ShieldPlus },
] as const;

export function HomeScreen({ lang, role, open, browse, onDate, status }: {
  lang: Language; role: Role; open: (id: string) => void;
  browse: (category?: Category, search?: boolean, date?: string) => void;
  onDate: (value: string) => void;
  status: ReactNode;
}) {
  const t = translator(lang);
  const load = useCallback(async (signal: AbortSignal) => {
    const response = await api.home(role, signal);
    if (!signal.aborted) onDate(response.data.as_of);
    return response;
  }, [role, onDate]);
  const { result, error, retry } = useResource(load);
  const [sheet, setSheet] = useState<'notifications' | 'date' | Category | null>(null);
  const [date, setDate] = useState('');
  const data = result?.data;
  const staff = role === 'staff';
  const heading = data?.today.label ?? 'Today';

  return (
    <>
      <header className="home-header">
        <Avatar photo="/demo/staff.webp" initials={staff ? 'KA' : 'M'} />
        <h1>{t(staff ? 'Khalid Abdulla' : 'Manager')}</h1>
        {status}
        {result?.mock && <MockBadge lang={lang} />}
        {staff && <button className="icon-btn" onClick={() => browse(undefined, true)} aria-label={t('Search')}><Search /></button>}
        <button className="icon-btn" aria-label={t('Notifications')} onClick={() => setSheet('notifications')}><Bell /></button>
      </header>
      <div className="home-body">
        <section className="home-overview">
          <div className="total-strip">
            <div>
              <h2>{t('Total Assistance')}</h2>
              <strong className="hero-total">{data ? money(data.total_assistance_aed, lang, 2) : '—'}</strong>
            </div>
            <button className={staff ? 'date-chip' : 'icon-btn date-icon'} aria-label={t('Date')} onClick={() => {
              setDate(data?.as_of ?? '');
              setSheet('date');
            }}>
              <CalendarDays size={17} />
              {staff && data && <span>{t('Today')} {localDate(data.as_of, lang, { month: 'short', day: 'numeric' })}</span>}
            </button>
          </div>
          <h2 className="section-heading">{t(staff ? 'Assistance Types' : 'Filter Assistance Types')}</h2>
          <div className="type-grid">
            {types.map(({ category, Icon }) => {
              const content = <><span className="type-icon" style={{ background: categoryColor[category] }}><Icon size={25} strokeWidth={1.65} /></span>
                <strong>{t(categoryLabel[category])}</strong></>;
              return staff ? (
                <div className="type-card" key={category}>
                  {content}
                  <button className="add-btn" onClick={() => setSheet(category)}><Plus size={15} />{t('Add New')}</button>
                </div>
              ) : <button className="type-card type-filter" key={category} onClick={() => browse(category)}>{content}</button>;
            })}
          </div>
        </section>
        <section className="home-requests">
          <div className="section-row">
            <h2>{t(heading)} {data && <span className="count-badge">{number(data.today.count, lang)}</span>}</h2>
            <button className="icon-btn" aria-label={t('Filter Assistance Types')} onClick={() => browse()}><SlidersHorizontal /></button>
          </div>
          {error ? <Feedback message={t('The service is unavailable right now.')} retry={retry} retryLabel={t('Try again')} />
            : !data ? <Feedback message={t('Loading…')} />
            : <div className="rows">{data.today.items.map(item => <RequestRow key={item.id} {...{ item, lang, role, open }} />)}</div>}
        </section>
      </div>
      {sheet && (
        <Sheet title={t(sheet === 'notifications' ? 'Notifications' : sheet === 'date' ? 'Date' : 'Add New')} lang={lang} close={() => setSheet(null)}>
          {sheet === 'notifications' ? <p>{t('No notifications.')}</p>
            : sheet === 'date' ? <form className="sheet-form" onSubmit={event => {
              event.preventDefault();
              browse(undefined, false, date);
            }}>
              <input type="date" value={date} required aria-label={t('Date')} onChange={event => setDate(event.target.value)} />
              <button className="primary-btn">{t('Search requests')}</button>
            </form>
            : <p>{t(categoryLabel[sheet])} · {t('Request creation is unavailable in this read-only demo.')}</p>}
        </Sheet>
      )}
    </>
  );
}
