import { Bar, BarChart as Plot, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { BarBlock, Language } from '../api/types';
import { categoryColor, categoryLabel, number, translator } from '../i18n';

export function BarChart({ payload, lang }: { payload: BarBlock['payload']; lang: Language }) {
  const t = translator(lang);
  const data = payload.labels.map((label, index) => ({
    label: Object.hasOwn(categoryLabel, label) ? t(categoryLabel[label as keyof typeof categoryLabel]) : label,
    amount: payload.values[index] ?? null,
    color: Object.hasOwn(categoryColor, label) ? categoryColor[label as keyof typeof categoryColor] : '#467cdb',
  }));
  return (
    <div className="chart-scroll">
      <div style={{ minWidth: Math.max(240, data.length * 62), height: 208 }} dir="ltr">
        <ResponsiveContainer width="100%" height="100%">
          <Plot data={data} margin={{ top: 12, right: 10, bottom: 10, left: 4 }}>
            <CartesianGrid vertical={false} stroke="#e9edf4" />
            <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fontSize: 10 }} tickFormatter={value => value.length > 14 ? `${value.slice(0, 12)}…` : value} />
            <YAxis width={45} allowDecimals={false} tickLine={false} axisLine={false} tick={{ fontSize: 10 }} />
            <Tooltip formatter={value => [`${number(Number(value), lang)} ${payload.unit}`, '']} />
            <Bar dataKey="amount" radius={[5, 5, 0, 0]} maxBarSize={42} isAnimationActive={false}>
              {data.map((entry, index) => <Cell key={index} fill={entry.color} />)}
            </Bar>
          </Plot>
        </ResponsiveContainer>
      </div>
      <p className="chart-unit" dir="auto">{payload.unit}</p>
    </div>
  );
}
