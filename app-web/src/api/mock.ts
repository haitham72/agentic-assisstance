import { asOf, byCategory, cards, details, forRole, people, sumPaid } from './fixtures';
import type {
  AnswerBlock, AskBody, AskResult, Candidate, ChooseBody, Language, ProfileRange,
  RequestDetail, RequestsQuery, Role, ServiceMode,
} from './types';

const pause = (ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms));
const paid = details.filter(item => item.status === 'paid');
const pending = new Map<string, AskBody>();
const budgets = { instant: 0, medium: 200, high: 500 };

const matches = (q: string, ...values: (string | null)[]) =>
  values.some(value => value?.toLocaleLowerCase().includes(q.trim().toLocaleLowerCase()));

export function mockRequests({ role = 'staff', q = '', category, status, limit = 50, offset = 0 }: RequestsQuery) {
  const items = details.filter(item =>
    (!category || category === item.category) &&
    (!status || status === item.status) &&
    matches(q, item.reference, item.name_en, item.name_ar, item.person_reference,
      people.find(person => person.person_reference === item.person_reference)?.emirates_id_masked ?? null));
  return { total: items.length, items: cards(items.slice(offset, offset + limit), role) };
}

export function mockHome(role: Role) {
  const items = details.filter(item => item.created === asOf);
  return { total_assistance_aed: sumPaid(details), as_of: asOf, by_category: byCategory(paid),
    today: { count: items.length, items: cards(items, role) } };
}

export function mockDetail(id: string, role: Role) {
  const item = details.find(detail => detail.id === id || detail.reference === id);
  return item ? forRole(item, role) : null;
}

export function mockPeople(q: string) {
  return { items: people
    .filter(person => matches(q, person.person_reference, person.name_en, person.name_ar, person.emirates_id_masked))
    .map(({ nationality, emirates_id_masked, ...identity }) => ({
      ...identity,
      total_paid_aed: sumPaid(details.filter(item => item.person_reference === identity.person_reference)),
    })) };
}

export function mockProfile(reference: string, range: ProfileRange, role: Role) {
  const person = people.find(entry => entry.person_reference === reference);
  if (!person) return null;
  const days = { all: Infinity, '7d': 7, '30d': 30, '90d': 90 }[range];
  const matching = details.filter(item => item.person_reference === reference &&
    (Date.parse(asOf) - Date.parse(item.created)) / 86400000 < days);
  return {
    person, total_assistance_aed: sumPaid(matching), requests_count: matching.length,
    by_category: byCategory(matching.filter(item => item.status === 'paid')), items: cards(matching, role),
  };
}

export async function mockVoice(lang: Language, audioMode: ServiceMode) {
  await pause(650);
  return {
    text: lang === 'ar' ? 'كم طلب مساعدة مدفوع حصل عليه سعيد هذا العام؟' : 'How many paid assistance requests did Saeed get this year?',
    lang, ms: 650, engine: audioMode === 'cloud' ? 'google' : 'whisper',
  };
}

function result(body: AskBody, patch: Partial<AskResult>): AskResult {
  return {
    status: 'unsupported', answer: '', candidates: [], sql_calls: 0, repairs: 0,
    steps: { query_spec: null, person: null, resolved_period: null, sql: null, params: null,
      columns: null, rows: null, row_count: null, truncated: null },
    timing_ms: { llm: 0, db: 0, total: 420 },
    model: body.llm === 'cloud' ? 'codex-cli' : body.model, llm: body.llm, thinking: body.thinking,
    thinking_budget: budgets[body.thinking ?? 'instant'],
    reasoning_tokens: 0, error: null, evidence: null, block: null, ...patch,
  };
}

function evidenceRecord(item: RequestDetail) {
  const { reference, created, category, subcategory, requested_aed, approved_aed, paid_aed, status, paid_date, payment_voucher, attachments } = item;
  return { reference, created, category, subcategory, requested_aed, approved_aed, paid_aed, status, paid_date, payment_voucher, attachments };
}

function answerFrom(body: AskBody, items: RequestDetail[], reference?: string): AskResult {
  const question = body.question.toLowerCase();
  const ar = /[\u0600-\u06ff]/.test(question);
  const tr = (en: string, arabic: string) => ar ? arabic : en;
  const subtotal = sumPaid(items);
  const subtitle = tr('Demo records · 2026', 'السجلات التجريبية · ٢٠٢٦');
  const title = tr('Paid assistance', 'المساعدات المدفوعة');
  const count = items.length;
  const countUnit = tr('requests', 'طلبات');
  const displayAmount = new Intl.NumberFormat(ar ? 'ar-AE' : 'en-AE').format(subtotal);
  const person = people.find(entry => entry.person_reference === reference);
  const name = person ? (ar ? person.name_ar : person.name_en) : null;
  const summary = tr(
    `${name ? `${name} received` : 'The demo records show'} ${count} paid assistance requests totaling AED ${displayAmount} in 2026.`,
    `${name ? `حصل ${name} على` : 'تُظهر السجلات'} ${count} طلبات مساعدة مدفوعة بإجمالي ${displayAmount} درهم في عام ٢٠٢٦.`,
  );
  const groups = byCategory(items);
  const compare = { labels: groups.map(entry => entry.category), values: groups.map(entry => entry.amount_aed), unit: 'AED' };
  let block: AnswerBlock;
  if (/donut|share|distribution|نسبة|توزيع/.test(question)) {
    block = { kind: 'donut', title, subtitle, payload: compare };
  } else if (/category|categories|bar|فئة/.test(question)) {
    block = { kind: 'bar', title, subtitle, payload: compare };
  } else if (/month|trend|شهري/.test(question) && !/this month|last month/.test(question)) {
    const months = [...new Set(items.flatMap(item => item.paid_date ? [item.paid_date.slice(0, 7)] : []))].sort();
    block = { kind: 'line', title, subtitle, payload: {
      x: months, unit: 'AED',
      series: [{ name: title, values: months.map(month => sumPaid(items.filter(item => item.paid_date?.startsWith(month)))) }],
    } };
  } else if (/timeline|history|تسلسل/.test(question)) {
    block = { kind: 'timeline', title, subtitle, payload: {
      items: items.map(item => ({ date: item.paid_date ?? item.created, label: item.reference, amount: item.paid_aed, status: item.status })),
    } };
  } else if (/table|جدول/.test(question)) {
    block = { kind: 'table', title, subtitle, payload: {
      columns: [tr('Request ID', 'رقم الطلب'), tr('Date', 'التاريخ'), 'AED'],
      rows: items.map(item => [item.reference, item.paid_date, item.paid_aed]),
    } };
  } else {
    block = { kind: 'kpi', title, subtitle, payload: {
      value: count, unit: countUnit, secondary: [{ label: tr('Total paid', 'إجمالي المدفوع'), value: subtotal, unit: 'AED' }],
    } };
  }
  return result(body, {
    status: 'answer', answer: summary, spoken_summary: summary, block,
    suggestions: [
      { label: tr('Break it down by category', 'التفصيل حسب الفئة'),
        question: tr('Show paid assistance by category', 'اعرض المساعدات المدفوعة حسب الفئة') + (reference ? ` (${reference})` : '') },
      { label: tr('View payment history', 'عرض سجل المدفوعات'),
        question: tr('Show paid assistance timeline', 'اعرض تسلسل المساعدات المدفوعة') + (reference ? ` (${reference})` : '') },
    ],
    evidence: { total_records: count, records: items.slice(0, 20).map(evidenceRecord) },
    steps: {
      ...result(body, {}).steps,
      person: person ? { name_en: person.name_en, person_reference: person.person_reference } : null,
      query_spec: {
        mode: block.kind === 'timeline' || block.kind === 'table' ? 'list' : 'aggregate',
        metrics: block.kind === 'kpi' ? ['paid_count', 'paid_aed'] : ['paid_aed'],
        group_by: block.kind === 'bar' || block.kind === 'donut' ? 'category' : block.kind === 'line' ? 'month' : 'none',
      },
      resolved_period: {
        label: '2026', start: '2026-01-01',
        end_exclusive: new Date(Date.parse(asOf) + 86_400_000).toISOString().slice(0, 10),
      },
      columns: ['paid_count', 'paid_aed'], rows: [[count, subtotal]], row_count: 1, truncated: false,
    },
  });
}

export async function mockAsk(body: AskBody): Promise<AskResult> {
  await pause(420);
  pending.delete(body.session_id);
  const question = body.question.toLowerCase();
  const ar = /[\u0600-\u06ff]/.test(question);
  if (/service error|خطأ الخدمة/.test(question)) {
    return result(body, { status: 'error', error: { stage: 'llm', message: 'Demo service error' } });
  }
  const explicitReference = question.match(/\bp\d{3,}\b/)?.[0]?.toUpperCase();
  const namedPerson = people.find(person =>
    person.person_reference === explicitReference ||
    question.includes(person.name_en.toLowerCase()) || question.includes(person.name_ar));
  if ((explicitReference && !namedPerson) || /unknown beneficiary|مستفيد مجهول/.test(question)) {
    return result(body, { status: 'not_found', answer: ar ? 'لم أجد مستفيداً مطابقاً.' : 'I couldn’t find a matching beneficiary.' });
  }
  const isPaidQuestion = /paid assistance|paid requests|paid grants|grants|total assistance|المساعدات المدفوعة|مساعدة مدفوع/.test(question);
  const hasOtherPeriod = /last year|last month|this month|yesterday|today|20(?!26)\d\d|العام الماضي|أمس|اليوم/.test(question);
  if (isPaidQuestion && !hasOtherPeriod && !namedPerson && /\bsaeed\b|سعيد/.test(question)) {
    pending.set(body.session_id, body);
    const candidates: Candidate[] = people.slice(5).map(person => ({
      person_reference: person.person_reference, name_en: person.name_en, name_ar: person.name_ar,
      occupation: person.occupation, registered_at: '2023-09-12',
      total_paid_aed: sumPaid(paid.filter(item => item.person_reference === person.person_reference)),
    }));
    return result(body, { status: 'clarify', answer: ar ? 'أي سعيد تقصد؟' : 'Which Saeed did you mean?', candidates });
  }
  if (isPaidQuestion && !hasOtherPeriod) {
    if (namedPerson) return answerFrom(body, paid.filter(item => item.person_reference === namedPerson.person_reference), namedPerson.person_reference);
    if (/\bdid .+ (get|receive)\b|حصل عليه/.test(question)) {
      return result(body, { status: 'not_found', answer: ar ? 'لم أجد مستفيداً مطابقاً.' : 'I couldn’t find a matching beneficiary.' });
    }
    if (/^(show|what is the total|اعرض)/.test(question)) return answerFrom(body, paid);
  }
  return result(body, { answer: ar ? 'لا تغطي البيانات التجريبية هذا السؤال.' : 'The demo records don’t cover this question.' });
}

export async function mockChoose(body: ChooseBody): Promise<AskResult> {
  await pause(420);
  const original = pending.get(body.session_id);
  const person = people.slice(5).find(entry => entry.person_reference === body.person_reference);
  if (!original || !person) {
    return result({ ...body, model: 'demo', llm: 'local', question: '', thinking: 'instant' }, { status: 'error',
      error: { stage: 'person', message: 'No matching pending clarification' } });
  }
  pending.delete(body.session_id);
  if (/last year|last month|this month|yesterday|today|20(?!26)\d\d|العام الماضي|أمس|اليوم/i.test(original.question)) {
    return result(original, { status: 'unsupported' });
  }
  return answerFrom(original, paid.filter(item => item.person_reference === person.person_reference), person.person_reference);
}
