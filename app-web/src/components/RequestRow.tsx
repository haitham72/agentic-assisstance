import type { Language, RequestCard, Role } from '../api/types';
import { categoryLabel, money, translator } from '../i18n';
import { Avatar } from './Avatar';
import { StatusPill } from './StatusPill';

export function RequestRow({ item, lang, role, open }: {
  item: RequestCard; lang: Language; role: Role; open: (id: string) => void;
}) {
  const name = lang === 'ar' ? item.name_ar || item.name_en : item.name_en;
  return (
    <button className="request-row" onClick={() => open(item.id)} aria-label={`${name}, ${item.reference}`}>
      <Avatar photo={item.photo_url} initials={item.initials} seed={item.person_reference} />
      <span className="request-copy">
        <span className="request-top">
          <strong className="ellipsis" dir="auto">{name}</strong>
          {item.amount_aed !== null && item.amount_aed !== 0 && <strong className="request-amount">{money(item.amount_aed, lang)}</strong>}
        </span>
        <span className="request-meta">
          <span>{translator(lang)(categoryLabel[item.category])}</span>
          <span className="meta-dot" />
          <bdi className="ellipsis" title={item.reference}>{item.reference}</bdi>
          <span className="meta-dot" />
          <StatusPill status={item.status} lang={lang} role={role} />
        </span>
      </span>
    </button>
  );
}
