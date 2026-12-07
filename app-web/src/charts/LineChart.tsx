import { CartesianGrid, Legend, Line, LineChart as Plot, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { Language, LineBlock } from '../api/types';
import { number } from '../i18n';

const colors = ['#467cdb', '#8a47ab', '#559862', '#db8d39'];

export function LineChart({ payload, lang }: { payload: LineBlock['payload']; lang: Language }) {
  const data = payload.x.map((label, index) => ({
    label,
    ...Object.fromEntries(payload.series.map((entry, seriesIndex) => [`series${seriesIndex}`, entry.values[index] ?? null])),
  }));
  return (
    <div className="chart-scroll">
      <div style={{ height: 222, minWidth: Math.max(240, data.length * 40) }} dir="ltr">
        <ResponsiveContainer width="100%" height="100%">
          <Plot data={data} margin={{ top: 12, right: 17, bottom: 5, left: 4 }}>
            <CartesianGrid vertical={false} stroke="#e9edf4" />
            <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fontSize: 10 }} />
            <YAxis width={45} tickLine={false} axisLine={false} tick={{ fontSize: 10 }} />
            <Tooltip formatter={value => `${number(Number(value), lang)} ${payload.unit}`} />
            {payload.series.length > 1 && <Legend />}
            {payload.series.map((entry, index) => <Line key={index} dataKey={`series${index}`} name={entry.name}
              type="linear" stroke={colors[index % colors.length]} strokeWidth={2.5} dot={{ r: 3 }} isAnimationActive={false} />)}
          </Plot>
        </ResponsiveContainer>
      </div>
      <p className="chart-unit" dir="auto">{payload.unit}</p>
    </div>
  );
}
