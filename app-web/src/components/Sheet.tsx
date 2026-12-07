import { X } from 'lucide-react';
import { useEffect, useRef } from 'react';
import type { ReactNode } from 'react';
import type { Language } from '../api/types';
import { translator } from '../i18n';

export function Sheet({ title, lang, close, children }: { title: string; lang: Language; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  return (
    <dialog ref={ref} className="sheet" aria-label={title} onCancel={event => { event.preventDefault(); close(); }}>
      <div className="sheet-head">
        <h2>{title}</h2>
        <button className="icon-btn" onClick={close} aria-label={translator(lang)('Close')}><X /></button>
      </div>
      {children}
    </dialog>
  );
}
