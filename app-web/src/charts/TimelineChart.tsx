import type { Language, Role, TimelineBlock } from '../api/types';
import { localDate, money } from '../i18n';
import { StatusPill } from '../components/StatusPill';

export function TimelineChart({ payload, lang, role }: { payload: TimelineBlock['payload']; lang: Language; role: Role }) {
  return (
    <ol className="timeline-chart">
      {payload.items.map((item, index) => (
        <li key={index}>
          <time dateTime={item.date}>{localDate(item.date, lang)}</time>
          <strong dir="auto">{item.label}</strong>
          <div><StatusPill status={item.status} lang={lang} role={role} />{item.amount !== null && <span>{money(item.amount, lang)}</span>}</div>
        </li>
      ))}
    </ol>
  );
}
