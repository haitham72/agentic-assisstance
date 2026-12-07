import { mediaUrl } from './client';
import type { Attachment, EvidenceRecord } from './types';

export function evidenceDocuments(record: EvidenceRecord): Attachment[] {
  return (record.attachments ?? []).map((attachment, index) => {
    if ('url' in attachment) return attachment;
    const path = attachment.path.replace(/^\/?files\//, '').replace(/^\/+/, '');
    return {
      id: String(index), url: '/files/' + path.split('/').map(encodeURIComponent).join('/'),
      caption: attachment.caption, kind: attachment.kind,
    };
  });
}

export function documentUrl(attachment: Attachment) {
  return mediaUrl(attachment.url);
}
