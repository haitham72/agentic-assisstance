import type { DonutBlock, Language } from '../api/types';
import { categoryColor, categoryLabel, number, translator } from '../i18n';
import { DonutChart } from './DonutChart';

const colors = ['#467cdb', '#8a47ab', '#edb363', '#559862', '#ba648a'];

export function ShareChart({ payload, lang }: { payload: DonutBlock['payload']; lang: Language }) {
  const t = translator(lang);
  const entries = payload.labels.map((label, index) => ({
    label: Object.hasOwn(categoryLabel, label) ? t(categoryLabel[label as keyof typeof categoryLabel]) : label,
    value: payload.values[index] ?? 0,
    color: Object.hasOwn(categoryColor, label) ? categoryColor[label as keyof typeof categoryColor] : colors[index % colors.length],
  }));
  return (
    <div className="share-chart">
      <DonutChart entries={entries} lang={lang} unit={payload.unit} />
      <ul>{entries.map((entry, index) => <li key={index}>
        <span className="legend-dot" style={{ background: entry.color }} /><bdi>{entry.label}</bdi>
        <strong>{payload.values[index] === null ? '—' : `${number(entry.value, lang)} ${payload.unit}`}</strong>
      </li>)}</ul>
    </div>
  );
}
