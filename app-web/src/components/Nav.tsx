import { LayoutGrid, List, Settings, Users } from 'lucide-react';
import type { Language } from '../api/types';
import { translator } from '../i18n';

export type Tab = 'home' | 'requests' | 'people' | 'settings';
const tabs = [
  { key: 'home', label: 'Home', Icon: LayoutGrid },
  { key: 'requests', label: 'Assistance Requests', Icon: List },
  { key: 'people', label: 'Beneficiaries', Icon: Users },
  { key: 'settings', label: 'Settings', Icon: Settings },
] as const;

export function Nav({ selected, select, lang }: { selected: Tab | null; select: (tab: Tab) => void; lang: Language }) {
  const t = translator(lang);
  return (
    <nav className="bottom-nav">
      {tabs.map(({ key, label, Icon }) => (
        <button key={key} className={selected === key ? 'active' : ''} type="button" onClick={() => select(key)}
          aria-label={t(label)} aria-current={selected === key ? 'page' : undefined}>
          <Icon size={24} />
        </button>
      ))}
    </nav>
  );
}
