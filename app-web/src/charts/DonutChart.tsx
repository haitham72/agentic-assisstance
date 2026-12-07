import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import type { ReactNode } from 'react';
import type { Language } from '../api/types';
import { number } from '../i18n';

export interface DonutEntry {
  label: string;
  value: number;
  color: string;
}

export function DonutChart({ entries, lang, center, unit }: {
  entries: DonutEntry[]; lang: Language; center?: ReactNode; unit?: string;
}) {
  const positive = entries.filter(entry => entry.value > 0);
  return (
    <div className="donut-plot" aria-label={entries.map(entry => `${entry.label}: ${number(entry.value, lang)}`).join(', ')}>
      {positive.length ? <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie data={positive} dataKey="value" nameKey="label" innerRadius="76%" outerRadius="97%" paddingAngle={positive.length > 1 ? 5 : 0}
            startAngle={90} endAngle={-270} cornerRadius={8} stroke="none" isAnimationActive={false}>
            {positive.map((entry, index) => <Cell key={index} fill={entry.color} />)}
          </Pie>
          <Tooltip formatter={value => `${number(Number(value), lang)}${unit ? ` ${unit}` : ''}`} />
        </PieChart>
      </ResponsiveContainer> : <span className="empty-ring" aria-hidden="true" />}
      {center && <div className="donut-center">{center}</div>}
    </div>
  );
}
