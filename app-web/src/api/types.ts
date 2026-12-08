export type Role = 'staff' | 'approver';
export type Language = 'en' | 'ar';
export type ServiceMode = 'local' | 'cloud';
export type SttProvider = 'google' | 'openai';
export type Thinking = 'instant' | 'medium' | 'high';
export type ProfileRange = 'all' | '7d' | '30d' | '90d';
export type Category = 'cash' | 'office' | 'medical';
export type RequestStatus = 'pending' | 'on_hold' | 'approved' | 'paid' | 'rejected' | 'cancelled';
export type Scalar = string | number | boolean | null;
export type Json = Scalar | Json[] | { [key: string]: Json };

export interface Identity {
  person_reference: string;
  name_en: string;
  name_ar: string;
  photo_url: string | null;
  initials: string;
}

export interface RequestCard extends Identity {
  id: string;
  reference: string;
  category: Category;
  category_label: string;
  amount_aed: number | null;
  status: RequestStatus;
  status_label: string;
  created: string;
  attachments_count: number;
}

export interface CategorySummary {
  category: Category;
  label: string;
  count: number;
  amount_aed: number;
}

export interface HomeResult {
  total_assistance_aed: number;
  as_of: string;
  by_category: CategorySummary[];
  today: { label?: 'Today' | 'Latest'; count: number; items: RequestCard[] };
}

export interface RequestsQuery {
  role?: Role;
  status?: RequestStatus;
  category?: Category;
  q?: string;
  limit?: number;
  offset?: number;
}

export interface RequestsResult {
  total: number;
  items: RequestCard[];
}

export interface Attachment {
  id: string;
  url: string;
  kind: string;
  caption: string | null;
}

export interface RequestDetail extends RequestCard {
  subcategory: string;
  subcategory_label: string;
  description: string | null;
  story: string | null;
  requested_aed: number;
  approved_aed: number | null;
  paid_aed: number | null;
  is_partial: boolean;
  created_by: string | null;
  decided_by: string | null;
  decided_date: string | null;
  paid_date: string | null;
  payment_voucher: string | null;
  attachments: Attachment[];
  precheck: null;
}

export interface PersonSummary extends Identity {
  occupation: string | null;
  total_paid_aed: number;
}

export interface PeopleResult {
  items: PersonSummary[];
}

export interface Person extends Identity {
  occupation: string | null;
  nationality: string | null;
  emirates_id_masked: string | null;
}

export interface ProfileResult {
  person: Person;
  total_assistance_aed: number;
  requests_count: number;
  by_category: CategorySummary[];
  items: RequestCard[];
}

export interface ModelResult {
  lm_studio_ok: boolean;
  active: string | null;
  loaded: string[];
  cloud_model?: string | null;
  cloud_ok?: boolean;
}

type ServiceStatus = boolean | string;

export interface HealthResult {
  ok: boolean;
  llm_local_loaded?: string[];
  llm_cloud?: { model?: string | null; ok?: ServiceStatus };
  stt?: Partial<Record<ServiceMode, ServiceStatus>>;
  tts?: Partial<Record<ServiceMode, ServiceStatus>>;
  warm?: boolean;
}

export interface VoiceResult {
  text: string;
  lang: Language;
  ms: number;
  engine?: string;
}

export interface TtsBody {
  text: string;
  lang: Language;
  audio_mode: ServiceMode;
}

export interface AskBody {
  session_id: string;
  question: string;
  thinking?: Thinking;
  thinking_budget?: number;
  llm: ServiceMode;
  model: string;
}

export interface ChooseBody {
  session_id: string;
  person_reference: string;
}

export interface Candidate {
  person_reference: string;
  name_en: string;
  name_ar: string;
  occupation: string | null;
  registered_at: string | null;
  total_paid_aed: number;
}

export type EvidenceAttachment = Attachment | { kind: string; path: string; caption: string | null };

export interface EvidenceRecord {
  reference: string;
  person_reference?: string;
  name_en?: string;
  name_ar?: string;
  created: string;
  category: Category;
  subcategory: string;
  requested_aed: number;
  approved_aed: number | null;
  paid_aed: number | null;
  status: RequestStatus;
  paid_date: string | null;
  payment_voucher: string | null;
  attachments: EvidenceAttachment[];
}

export interface Evidence {
  total_records: number;
  records: EvidenceRecord[];
}

type Measure = number | string | null;
type Block<K extends string, P> = { kind: K; title: string; subtitle: string; payload: P };

export type KpiBlock = Block<'kpi', {
  value: Measure; unit: string; secondary: { label: string; value: Measure; unit: string }[];
}>;
export type BarBlock = Block<'bar', { labels: string[]; values: (number | null)[]; unit: string }>;
export type DonutBlock = Block<'donut', BarBlock['payload']>;
export type LineBlock = Block<'line', {
  x: string[]; series: { name: string; values: (number | null)[] }[]; unit: string;
}>;
export type TimelineBlock = Block<'timeline', {
  items: { date: string; label: string; amount: number | null; status: RequestStatus }[];
}>;
export type TableBlock = Block<'table', { columns: string[]; rows: Scalar[][] }>;
export type AnswerBlock = KpiBlock | BarBlock | DonutBlock | LineBlock | TimelineBlock | TableBlock;

export interface AskSteps {
  query_spec: Record<string, Json> | null;
  person: ({ person_reference: string; name_en: string } & Record<string, Json>) | null;
  people?: { person_reference: string; name_en: string }[];
  resolved_period: { label: string; start: string | null; end_exclusive: string } | null;
  sql: string | null;
  params: Record<string, Scalar> | null;
  columns: string[] | null;
  rows: Scalar[][] | null;
  row_count: number | null;
  truncated: boolean | null;
}

export interface AskResult {
  status: 'answer' | 'clarify' | 'not_found' | 'unsupported' | 'chat' | 'error';
  answer: string;
  spoken_summary?: string;
  candidates: Candidate[];
  steps: AskSteps;
  sql_calls: number;
  repairs: number;
  timing_ms: { llm?: number; db?: number; total?: number };
  model: string | null;
  thinking_budget: number | 'adaptive';
  reasoning_tokens: number;
  error: { stage: 'llm' | 'validate' | 'person' | 'compile' | 'db'; message: string } | null;
  evidence: Evidence | null;
  block: AnswerBlock | null;
  thinking?: string;
  llm?: ServiceMode;
  fallback?: 'local' | null;
  escalated?: boolean;
  thinking_effective?: boolean | null;
  evidence_calls?: number;
  suggestions?: { label: string; question: string }[];
}
