import { useCallback, useState } from 'react';
import { ChevronRight } from 'lucide-react';
import { api } from '../api/client';
import type { Language } from '../api/types';
import { money, translator } from '../i18n';
import { useDebounced } from '../hooks/useDebounced';
import { useResource } from '../hooks/useResource';
import { Avatar } from '../components/Avatar';
import { Header } from '../components/Header';
import { Feedback } from '../components/Feedback';
import { MockBadge } from '../components/MockBadge';
import { SearchField } from '../components/SearchField';

export function PeopleScreen({ lang, open }: { lang: Language; open: (reference: string) => void }) {
  const [search, setSearch] = useState('');
  const q = useDebounced(search);
  const t = translator(lang);
  const load = useCallback((signal: AbortSignal) => api.people(q, signal), [q]);
  const { result, error, retry } = useResource(load);
  return (
    <>
      <Header title={t('Beneficiaries')} lang={lang} action={result?.mock && <MockBadge lang={lang} />} />
      <div className="page-pad people-list">
        <SearchField label={t('Search beneficiaries')} value={search} onChange={setSearch} />
        {error ? <Feedback message={t('The service is unavailable right now.')} retry={retry} retryLabel={t('Try again')} />
          : !result ? <Feedback message={t('Loading…')} />
          : !result.data.items.length ? <Feedback message={t('No matching beneficiaries.')} />
          : <div className="rows">{result.data.items.map(person => (
            <button className="person-row" key={person.person_reference} onClick={() => open(person.person_reference)}>
              <Avatar photo={person.photo_url} initials={person.initials} seed={person.person_reference} />
              <span className="person-copy">
                <strong dir="auto">{lang === 'ar' ? person.name_ar || person.name_en : person.name_en}</strong>
                <small><bdi>{person.person_reference}</bdi>{person.occupation && ` · ${t(person.occupation)}`}</small>
              </span>
              <span className="person-total">{money(person.total_paid_aed, lang)}</span>
              <ChevronRight className="chevron" size={18} />
            </button>
          ))}</div>}
      </div>
    </>
  );
}
