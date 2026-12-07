import { RefreshCw } from 'lucide-react';
import type { Language } from '../api/types';
import { translator } from '../i18n';

export type BackendStatusState = 'checking' | 'ready' | 'limited' | 'offline' | 'unknown';

const labels: Record<BackendStatusState, string> = {
  checking: 'Checking backend',
  ready: 'Backend ready',
  limited: 'Backend has limited availability',
  offline: 'Backend unreachable',
  unknown: 'Backend health unavailable',
};

export function BackendStatus({ state, refresh, lang }: {
  state: BackendStatusState; refresh: () => void; lang: Language;
}) {
  const t = translator(lang);
  const label = t(labels[state]);
  return (
    <button className="icon-btn backend-status" onClick={refresh} disabled={state === 'checking'}
      aria-label={`${t('Refresh backend status')} · ${label}`} title={label}>
      <span className={`health-dot health-${state}`} />
      <RefreshCw size={12} aria-hidden="true" />
    </button>
  );
}
