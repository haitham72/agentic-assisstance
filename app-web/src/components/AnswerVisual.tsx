import type { AnswerBlock, Language, Role } from '../api/types';
import { translator } from '../i18n';
import { BarChart } from '../charts/BarChart';
import { KpiChart } from '../charts/KpiChart';
import { LineChart } from '../charts/LineChart';
import { ShareChart } from '../charts/ShareChart';
import { TableChart } from '../charts/TableChart';
import { TimelineChart } from '../charts/TimelineChart';

export function AnswerVisual({ block, lang, role }: { block: AnswerBlock; lang: Language; role: Role }) {
  const t = translator(lang);
  const payload = (() => {
    switch (block.kind) {
      case 'kpi': return <KpiChart payload={block.payload} lang={lang} />;
      case 'bar': return block.payload.labels.length ? <BarChart payload={block.payload} lang={lang} /> : null;
      case 'donut': return block.payload.labels.length ? <ShareChart payload={block.payload} lang={lang} /> : null;
      case 'line': return block.payload.x.length ? <LineChart payload={block.payload} lang={lang} /> : null;
      case 'timeline': return block.payload.items.length ? <TimelineChart payload={block.payload} lang={lang} role={role} /> : null;
      case 'table': return block.payload.rows.length ? <TableChart payload={block.payload} lang={lang} /> : null;
    }
  })();
  return (
    <section className="answer-visual">
      <h3 dir="auto">{block.title}</h3>
      {block.subtitle && <p className="muted" dir="auto">{block.subtitle}</p>}
      {payload ?? <p className="muted">{t('No results.')}</p>}
    </section>
  );
}
