import { useCallback, useState } from 'react';
import { ChevronRight, FileImage } from 'lucide-react';
import { api, requestFromReference } from '../api/client';
import { documentUrl, evidenceDocuments } from '../api/documents';
import type { EvidenceRecord, Language, Role } from '../api/types';
import { categoryLabel, localDate, money, statusLabel, translator } from '../i18n';
import { useResource } from '../hooks/useResource';
import { Header } from '../components/Header';
import { Avatar } from '../components/Avatar';
import { DocumentViewer } from '../components/DocumentViewer';
import { Feedback } from '../components/Feedback';
import { MockBadge } from '../components/MockBadge';

export type DetailTarget = { id: string } | { record: EvidenceRecord; mock: boolean };

export function DetailScreen({ target, lang, role, back, profile }: {
  target: DetailTarget; lang: Language; role: Role; back: () => void; profile: (reference: string) => void;
}) {
  const t = translator(lang);
  const [viewer, setViewer] = useState<number | null>(null);
  const load = useCallback((signal: AbortSignal) => 'id' in target
    ? api.detail(target.id, role, signal)
    : requestFromReference(target.record.reference, role, target.mock, signal), [role, target]);
  const { result, error, retry } = useResource(load);
  const detail = result?.data;
  const record = 'record' in target ? target.record : null;
  const source = detail ?? (result || error ? record : null);
  const personRef = detail?.person_reference ?? record?.person_reference;
  const loadPerson = useCallback(async (signal: AbortSignal) => personRef
    ? api.profile(personRef, 'all', role, signal)
    : { data: null, mock: false }, [personRef, role]);
  const personResult = useResource(loadPerson).result;
  const person = personResult?.data?.person;
  const name = detail && lang === 'ar' ? detail.name_ar || detail.name_en : detail?.name_en ?? record?.name_en;
  const attachments = detail?.attachments?.length ? detail.attachments : record ? evidenceDocuments(record) : [];

  return (
    <>
      <Header title={t('Request Detail')} lang={lang} back={back}
        action={(result?.mock || personResult?.mock || ('mock' in target && target.mock)) && <MockBadge lang={lang} />} />
      <div className="detail-page page-pad">
        {!source ? <Feedback message={t(error ? 'The service is unavailable right now.' : result ? 'Request unavailable.' : 'Loading…')}
          retry={error ? retry : undefined} retryLabel={t('Try again')} /> : <>
          <h2>{t('Request Details')}</h2>
          <div className={`detail-status tone-${source.status}-${role}`}>
            <span>{t('Status')}</span>
            <strong>{t(statusLabel(source.status, role))}</strong>
          </div>
          {personRef && <button className="person-row detail-person" onClick={() => profile(personRef)}>
            <Avatar photo={detail?.photo_url ?? person?.photo_url ?? null} initials={detail?.initials ?? person?.initials ?? personRef} seed={personRef} />
            <span className="person-copy">
              <strong dir="auto">{name ?? personRef}</strong>
              <small><bdi>{person?.emirates_id_masked ?? personRef}</bdi>{person?.nationality && ` · ${t(person.nationality)}`}</small>
            </span>
            <ChevronRight className="chevron" size={20} />
          </button>}
          {!detail && <p className="muted">{t('Request record')}</p>}
          <dl className="detail-fields">
            {[
              ['Sub Category', detail?.subcategory_label ?? source.subcategory],
              ['Beneficiary', name ?? '—'],
              ['Assistance Type', t(categoryLabel[source.category])],
              ['Description', detail?.description ?? '—'],
              ['Assistance Amount', money(detail ? detail.amount_aed : source.approved_aed ?? source.requested_aed, lang)],
              ['Payment Source', source.payment_voucher ?? '—'],
              ['Created on', localDate(source.created, lang)],
              ['Request ID', source.reference],
            ].map(([label, value]) => <div key={label}><dt>{t(label)}</dt><dd><bdi>{value}</bdi></dd></div>)}
          </dl>
          <section className="attachments">
            <h2>{t('Attachments')}</h2>
            {attachments.length ? <div className="document-grid">{attachments.map((doc, index) => (
              <button className="document-thumb" key={doc.id} onClick={() => setViewer(index)} aria-label={`${t(doc.caption ?? 'Supporting document')} ${index + 1}`}>
                <span><FileImage aria-hidden="true" /><img src={documentUrl(doc)} alt="" loading="lazy" onError={event => { event.currentTarget.hidden = true; }} /></span>
              </button>
            ))}</div> : <p className="muted">{t('No attachments.')}</p>}
          </section>
          <details className="extra-detail">
            <summary>{t('Additional details')}</summary>
            <dl className="detail-fields">
              {[
                ['Requested amount', money(source.requested_aed, lang)],
                ['Approved amount', money(source.approved_aed, lang)],
                ['Paid amount', money(source.paid_aed, lang)],
                ['Paid date', source.paid_date ? localDate(source.paid_date, lang) : '—'],
                ...(detail ? [
                  ['Partial approval', t(detail.is_partial ? 'Yes' : 'No')],
                  ['Created by', detail.created_by ?? '—'], ['Decided by', detail.decided_by ?? '—'],
                  ['Decision date', detail.decided_date ? localDate(detail.decided_date, lang) : '—'],
                  ['Story', detail.story ?? '—'],
                ] : []),
              ].map(([label, value]) => <div key={label}><dt>{t(label)}</dt><dd><bdi>{value}</bdi></dd></div>)}
            </dl>
          </details>
        </>}
      </div>
      {viewer !== null && !!attachments.length && <DocumentViewer documents={attachments} initial={viewer} lang={lang} close={() => setViewer(null)} />}
    </>
  );
}
