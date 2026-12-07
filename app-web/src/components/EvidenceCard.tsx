import { ChevronRight, FileImage, Paperclip } from 'lucide-react';
import { documentUrl, evidenceDocuments } from '../api/documents';
import type { EvidenceRecord, Language, Role } from '../api/types';
import { categoryLabel, localDate, money, number, translator } from '../i18n';
import { StatusPill } from './StatusPill';

export function EvidenceCard({ record, role, lang, open }: {
  record: EvidenceRecord; role: Role; lang: Language; open: () => void;
}) {
  const t = translator(lang);
  const amount = record.status === 'paid' ? record.paid_aed : record.approved_aed ?? record.requested_aed;
  const documents = evidenceDocuments(record);
  return (
    <button className="evidence-card" onClick={open}>
      <span className="evidence-row">
        <span className="evidence-copy">
          <strong><bdi>{record.reference}</bdi></strong>
          <small>{t(categoryLabel[record.category])} <span className="meta-dot" /> {localDate(record.created, lang)}
            {!!documents.length && <span className="attachment-count"><Paperclip size={12} /> {number(documents.length, lang)}</span>}
          </small>
          <StatusPill status={record.status} role={role} lang={lang} />
        </span>
        <span className="evidence-total">{money(amount, lang)}</span>
        <ChevronRight className="chevron" size={17} />
      </span>
      {!!documents.length && <span className="evidence-documents">
        {documents.slice(0, 3).map(document => <span className="evidence-thumbnail" key={document.id}>
          <FileImage size={18} aria-hidden="true" />
          <img src={documentUrl(document)} alt={t(document.caption ?? 'Supporting document')} loading="lazy"
            onError={event => { event.currentTarget.hidden = true; }} />
        </span>)}
        {documents.length > 3 && <span className="evidence-more">+{number(documents.length - 3, lang)}</span>}
      </span>}
    </button>
  );
}
