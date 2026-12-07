import { ArrowLeft } from 'lucide-react';
import type { ReactNode } from 'react';
import { translator } from '../i18n';
import type { Language } from '../api/types';

export function Header({ title, lang, back, action }: {
  title: string; lang: Language; back?: () => void; action?: ReactNode;
}) {
  return (
    <header className="screen-header">
      {back && <button className="icon-btn back" aria-label={translator(lang)('Back')} onClick={back}><ArrowLeft /></button>}
      <h1>{title}</h1>
      {action && <div className="header-action">{action}</div>}
    </header>
  );
}
