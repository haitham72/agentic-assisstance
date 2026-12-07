import type { KpiBlock, Language } from '../api/types';
import { money, number, translator } from '../i18n';

export function KpiChart({ payload, lang }: { payload: KpiBlock['payload']; lang: Language }) {
  const format = (value: number | string | null, unit: string) =>
    value === null ? '—' : typeof value === 'string' ? value : unit === 'AED' ? money(value, lang)
      : `${number(value, lang)}${unit && unit !== 'date' ? ` ${translator(lang)(unit)}` : ''}`;
  return (
    <div className="kpi-chart">
      <strong>{format(payload.value, payload.unit)}</strong>
      {!!payload.secondary.length && <dl>{payload.secondary.map(({ label, value, unit }, index) => (
        <div key={index}><dt dir="auto">{label}</dt><dd>{format(value, unit)}</dd></div>
      ))}</dl>}
    </div>
  );
}
