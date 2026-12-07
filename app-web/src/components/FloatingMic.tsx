import { Mic, Square } from 'lucide-react';
import type { Language } from '../api/types';
import { translator } from '../i18n';

export function FloatingMic({ lang, active, listening, busy, open, listen, stop }: {
  lang: Language; active: boolean; listening: boolean; busy: boolean;
  open: () => void; listen: () => void; stop: () => void;
}) {
  const t = translator(lang);
  const label = t(listening ? 'Tap to stop' : active ? 'Tap to talk' : 'Open Assistant');

  return (
    <button type="button" className={`floating-mic${listening ? ' recording' : ''}`} disabled={busy && !listening}
      aria-label={label} title={label} aria-pressed={listening}
      onClick={() => {
        if (listening) stop();
        else if (active) listen();
        else open();
      }}>
      {listening ? <Square size={19} fill="currentColor" /> : <Mic size={24} />}
    </button>
  );
}
