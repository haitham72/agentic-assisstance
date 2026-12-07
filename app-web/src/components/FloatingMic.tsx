import { Mic, Square } from 'lucide-react';
import { useEffect, useRef } from 'react';
import type { Language } from '../api/types';
import { translator } from '../i18n';

export function FloatingMic({ lang, active, listening, busy, open, listen, stop, cancel }: {
  lang: Language; active: boolean; listening: boolean; busy: boolean;
  open: () => void; listen: () => void; stop: () => void; cancel: () => void;
}) {
  const t = translator(lang);
  const timer = useRef<number | undefined>(undefined);
  const held = useRef(false);
  const pointer = useRef<number | null>(null);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  function release(id: number, canceled = false) {
    if (pointer.current !== id) return;
    pointer.current = null;
    window.clearTimeout(timer.current);
    if (held.current) {
      if (canceled) cancel();
      else stop();
    } else if (!canceled) {
      if (listening) stop();
      else open();
    }
    held.current = false;
  }

  return (
    <button className={`floating-mic${listening ? ' recording' : ''}`} disabled={busy && !listening}
      aria-label={t(active ? 'Hold to talk' : 'Assistant')} title={t('Hold to talk')}
      onContextMenu={event => event.preventDefault()}
      onPointerDown={event => {
        if (!event.isPrimary || event.button !== 0) return;
        pointer.current = event.pointerId;
        event.currentTarget.setPointerCapture(event.pointerId);
        if (listening) return;
        timer.current = window.setTimeout(() => {
          held.current = true;
          open();
          listen();
        }, 230);
      }}
      onPointerUp={event => release(event.pointerId)}
      onPointerCancel={event => release(event.pointerId, true)}
      onLostPointerCapture={event => release(event.pointerId, true)}
      onClick={event => {
        if (event.detail !== 0) return;
        if (!active) open();
        else if (listening) stop();
        else listen();
      }}>
      {listening ? <Square size={19} fill="currentColor" /> : <Mic size={24} />}
    </button>
  );
}
