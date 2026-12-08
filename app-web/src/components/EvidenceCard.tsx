import { ChevronRight, FileImage, Paperclip } from 'lucide-react';
import { useState } from 'react';
import { documentUrl, evidenceDocuments } from '../api/documents';
import type { EvidenceRecord, Language, Role } from '../api/types';
import { categoryLabel, localDate, money, number, translator } from '../i18n';
import { DocumentViewer } from './DocumentViewer';
import { StatusPill } from './StatusPill';

export function EvidenceCard({ record, role, lang, open }: {
  record: EvidenceRecord; role: Role; lang: Language; open: () => void;
}) {
  const t = translator(lang);
  const amount = record.status === 'paid' ? record.paid_aed : record.approved_aed ?? record.requested_aed;
  const documents = evidenceDocuments(record);
  const [viewer, setViewer] = useState<number | null>(null);
  // Not one big button: the row opens the request, each thumbnail opens that image.
  return (
    <div className="evidence-card">
      <button type="button" className="evidence-row" onClick={open}>
        <span className="evidence-copy">
          <strong><bdi>{(lang === 'ar' ? record.name_ar || record.name_en : record.name_en || record.name_ar) || record.reference}</bdi></strong>
          {(record.name_en || record.name_ar) && <small className="evidence-reference"><bdi>{record.reference}</bdi></small>}
          <small>{t(categoryLabel[record.category])} <span className="meta-dot" /> {localDate(record.created, lang)}
            {!!documents.length && <span className="attachment-count"><Paperclip size={12} /> {number(documents.length, lang)}</span>}
          </small>
          <StatusPill status={record.status} role={role} lang={lang} />
        </span>
        <span className="evidence-total">{money(amount, lang)}</span>
        <ChevronRight className="chevron" size={17} />
      </button>
      {!!documents.length && <span className="evidence-documents">
        {documents.slice(0, 3).map((document, index) => <button type="button" className="evidence-thumbnail" key={document.id}
          onClick={() => setViewer(index)} aria-label={t(document.caption ?? 'Supporting document')}>
          <FileImage size={18} aria-hidden="true" />
          <img src={documentUrl(document)} alt="" loading="lazy"
            onError={event => { event.currentTarget.hidden = true; }} />
        </button>)}
        {documents.length > 3 && <button type="button" className="evidence-more" onClick={() => setViewer(3)}>
          +{number(documents.length - 3, lang)}</button>}
      </span>}
      {viewer !== null && <DocumentViewer documents={documents} initial={viewer} lang={lang} close={() => setViewer(null)} />}
    </div>
  );
}
