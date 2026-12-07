import type { Language, RequestStatus, Role } from '../api/types';
import { statusLabel, translator } from '../i18n';

export function StatusPill({ status, role, lang }: { status: RequestStatus; role: Role; lang: Language }) {
  return <span className={`status-pill tone-${status}-${role}`}>{translator(lang)(statusLabel(status, role))}</span>;
}
