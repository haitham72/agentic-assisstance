import { ChevronLeft, ChevronRight, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { documentUrl } from '../api/documents';
import type { Attachment, Language } from '../api/types';
import { number, translator } from '../i18n';

export function DocumentViewer({ documents, initial, lang, close }: {
  documents: Attachment[]; initial: number; lang: Language; close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [index, setIndex] = useState(initial);
  const [failed, setFailed] = useState<string | null>(null);
  const doc = documents[index];
  const t = translator(lang);
  useEffect(() => { ref.current?.showModal(); }, []);

  return (
    <dialog ref={ref} className="document-viewer" aria-label={t('Attachments')}
      onCancel={event => { event.preventDefault(); close(); }}
      onKeyDown={event => {
        if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
          const step = (event.key === 'ArrowRight') === (lang === 'en') ? 1 : -1;
          setIndex(value => Math.max(0, Math.min(documents.length - 1, value + step)));
        }
      }}>
      <div className="viewer-inner">
        <header>
          <strong>{t('Attachments')}</strong>
          <span>{number(index + 1, lang)} / {number(documents.length, lang)}</span>
          <button className="icon-btn" aria-label={t('Close')} onClick={close}><X /></button>
        </header>
        <div className="viewer-image">
          {failed === doc.url ? <p>{t('Document unavailable.')}</p>
            : <img key={doc.url} src={documentUrl(doc)} alt={t(doc.caption ?? 'Supporting document')} onError={() => setFailed(doc.url)} />}
        </div>
        <footer>
          <button className="icon-btn" disabled={index === 0} onClick={() => setIndex(index - 1)} aria-label={t('Previous document')}><ChevronLeft className="chevron" /></button>
          <div><p dir="auto">{t(doc.caption ?? 'Supporting document')}</p>
            {failed !== doc.url && <a href={documentUrl(doc)} target="_blank" rel="noreferrer">{t('Open original')}</a>}</div>
          <button className="icon-btn" disabled={index === documents.length - 1} onClick={() => setIndex(index + 1)} aria-label={t('Next document')}><ChevronRight className="chevron" /></button>
        </footer>
      </div>
    </dialog>
  );
}
