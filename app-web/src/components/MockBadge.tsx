import { translator } from '../i18n';
import type { Language } from '../api/types';

export function MockBadge({ lang }: { lang: Language }) {
  return <span className="mock-badge" title={translator(lang)('Using sample data')}>MOCK</span>;
}
