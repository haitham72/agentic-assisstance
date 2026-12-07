import type { Language, TableBlock } from '../api/types';
import { number, translator } from '../i18n';

export function TableChart({ payload, lang }: { payload: TableBlock['payload']; lang: Language }) {
  const t = translator(lang);
  return (
    <div className="chart-scroll" tabIndex={0}>
      <table className="table-chart">
        <thead><tr>{payload.columns.map((column, index) => <th scope="col" key={index} dir="auto">{column}</th>)}</tr></thead>
        <tbody>{payload.rows.map((row, index) => <tr key={index}>
          {row.map((value, col) => <td key={col}><bdi>{typeof value === 'number' ? number(value, lang)
            : typeof value === 'boolean' ? t(value ? 'Yes' : 'No') : value ?? '—'}</bdi></td>)}
        </tr>)}</tbody>
      </table>
    </div>
  );
}
