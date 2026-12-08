import type { AskSteps } from './types';

const metricLabels: Record<string, string> = {
  paid_aed: 'Total paid',
  net_paid_aed: 'Net paid (after refunds)',
  paid_count: 'Paid grants',
  refunded_aed: 'Total refunded',
  request_count: 'Requests',
  requested_aed: 'Total requested',
  approved_count: 'Approved requests',
  approved_aed: 'Total approved',
  rejected_count: 'Rejected requests',
  pending_count: 'Pending requests',
  on_hold_count: 'On-hold requests',
  pending_requested_aed: 'Amount requested in pending requests',
  partial_approval_count: 'Partially approved requests',
  approved_unpaid_aed: 'Approved but unpaid amount',
  distinct_recipients: 'People paid',
  distinct_people: 'People',
  approval_rate_pct: 'Approval rate (%)',
  avg_gap_days: 'Average days between grants',
  min_gap_days: 'Shortest gap between grants',
  max_gap_days: 'Longest gap between grants',
  largest_paid_aed: 'Largest single grant',
  first_paid_date: 'First grant date',
  last_paid_date: 'Last grant date',
};

const filterKeys = ['gender', 'nationality', 'category', 'subcategory', 'status', 'tags'] as const;

export function answerInterpretation(steps: AskSteps | undefined) {
  const person = steps?.person;
  const named = steps?.people && steps.people.length > 1 ? steps.people : null;
  const subject = named ? named.map(p => `${p.name_en} (${p.person_reference})`).join(' + ')
    : person ? [person.name_en, person.person_reference && `(${person.person_reference})`].filter(Boolean).join(' ') : 'Everyone';
  const spec = steps?.query_spec;
  const metrics = Array.isArray(spec?.metrics) ? spec.metrics.flatMap(metric => {
    if (typeof metric !== 'string') return [];
    return Object.hasOwn(metricLabels, metric) ? metricLabels[metric] : metric.replaceAll('_', ' ');
  }) : [];
  const label = spec?.mode === 'list' ? 'Requests list'
    : spec?.mode === 'gaps' ? 'Grant intervals' : metrics.join(', ') || 'Metric unavailable';
  const group = typeof spec?.group_by === 'string' && spec.group_by !== 'none' ? `by ${spec.group_by.replaceAll('_', ' ')}` : '';
  const comparison = typeof spec?.compare_to === 'string' && spec.compare_to
    ? `vs. ${spec.compare_to.replaceAll('_', ' ')}` : '';
  const rawFilters = spec?.filters;
  const filters = rawFilters && typeof rawFilters === 'object' && !Array.isArray(rawFilters)
    ? filterKeys.flatMap(key => {
      const value = rawFilters[key];
      return (Array.isArray(value) ? value : [value]).flatMap(entry =>
        typeof entry === 'string' && entry.trim() ? [entry.trim().replaceAll('_', ' ')] : []);
    })
    : [];
  const period = steps?.resolved_period;
  let dates = 'Period unavailable';
  if (period?.start === null) {
    dates = 'All time';
  } else if (period?.start && period.end_exclusive) {
    const end = new Date(`${period.end_exclusive.slice(0, 10)}T00:00:00Z`);
    if (Number.isFinite(end.getTime())) {
      end.setUTCDate(end.getUTCDate() - 1);
      dates = `${period.start.slice(0, 10)} – ${end.toISOString().slice(0, 10)}`;
    }
  }
  return { subject: subject || 'Everyone', label, group, comparison, dates, filters };
}
