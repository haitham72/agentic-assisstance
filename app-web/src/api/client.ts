import * as mock from './mock';
import type {
  AskBody, AskResult, ChooseBody, HealthResult, HomeResult, Language, ModelResult, PeopleResult,
  ProfileRange, ProfileResult, RequestDetail, RequestsQuery, RequestsResult, Role, ServiceMode, SttProvider, TtsBody, VoiceResult,
} from './types';

export const hosted = window.__HOSTED__ === true;
export const mockMode = import.meta.env.VITE_MOCK === '1';
const apiBase = import.meta.env.VITE_API_BASE?.trim().replace(/\/+$/, '') ?? '';
export const defaultLocalModel = 'qwen3.5-4b';

export interface ApiResult<T> {
  data: T;
  mock: boolean;
}

export class ApiError extends Error {
  constructor(public status: number, public body: unknown) {
    super(`API returned ${status}`);
  }
}

function query(path: string, params: Record<string, string | number | undefined>) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value));
  }
  return search.size ? `${path}?${search}` : path;
}

function json(body: object): RequestInit {
  return { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
}

export function mediaUrl(path: string): string {
  if (/^\/?files\//.test(path)) return `${apiBase}/${path.replace(/^\//, '')}`;
  return path;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(apiBase + path, init);
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    throw new ApiError(response.status, body);
  }
  return response.json() as Promise<T>;
}

async function call<T>(live: () => Promise<T>, fixture: () => T | Promise<T>): Promise<ApiResult<T>> {
  if (!mockMode) {
    try {
      return { data: await live(), mock: false };
    } catch (error) {
      if (hosted || !(error instanceof ApiError && error.status === 404)) throw error;   // a public demo never shows sample data
    }
  }
  return { data: await fixture(), mock: true };
}

/** The server's own plain-English refusal (daily limit, rate limit, too large). */
export function refusalMessage(error: unknown): string | null {
  if (!(error instanceof ApiError) || ![413, 429].includes(error.status) || !error.body || typeof error.body !== 'object') return null;
  return 'message' in error.body && typeof error.body.message === 'string' ? error.body.message : null;
}

export function isLegacyThinkingError(error: unknown): boolean {
  if (!(error instanceof ApiError) || error.status !== 422 || !error.body || typeof error.body !== 'object') return false;
  const issues = 'detail' in error.body ? error.body.detail : null;
  return Array.isArray(issues) && issues.some(issue =>
    issue?.type === 'bool_parsing' && Array.isArray(issue.loc) && issue.loc.join('.') === 'body.thinking');
}

async function askLive(body: AskBody) {
  try {
    return await request<AskResult>('/api/ask', json(body));
  } catch (error) {
    if (body.thinking === 'instant' && isLegacyThinkingError(error)) {
      return request<AskResult>('/api/ask', json({ ...body, thinking: false }));
    }
    throw error;
  }
}

export const api = {
  home: (role: Role, signal?: AbortSignal) =>
    call<HomeResult>(() => request(query('/api/home', { role }), { signal }), () => mock.mockHome(role)),
  requests: (filters: RequestsQuery, signal?: AbortSignal) =>
    call<RequestsResult>(() => request(query('/api/requests', { ...filters }), { signal }), () => mock.mockRequests(filters)),
  detail: (id: string, role: Role, signal?: AbortSignal) =>
    call<RequestDetail | null>(() => request(query(`/api/requests/${encodeURIComponent(id)}`, { role }), { signal }),
      () => mock.mockDetail(id, role)),
  people: (q: string, signal?: AbortSignal) =>
    call<PeopleResult>(() => request(query('/api/people', { q }), { signal }), () => mock.mockPeople(q)),
  profile: (reference: string, range: ProfileRange, role: Role, signal?: AbortSignal) =>
    call<ProfileResult | null>(() => request(query(`/api/people/${encodeURIComponent(reference)}`, { range, role }), { signal }),
      () => mock.mockProfile(reference, range, role)),
  async health(signal: AbortSignal): Promise<ApiResult<HealthResult | null>> {
    if (mockMode) return { data: { ok: true }, mock: true };
    try {
      return { data: await request<HealthResult>('/api/health', {
        signal: AbortSignal.any([signal, AbortSignal.timeout(4000)]),
      }), mock: false };
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return { data: null, mock: false };
      throw error;
    }
  },
  async reset(sessionId: string): Promise<void> {
    if (mockMode) return;
    await fetch(apiBase + '/api/reset', json({ session_id: sessionId }));
  },
  async tts(body: TtsBody, signal: AbortSignal): Promise<Blob | null> {
    if (mockMode) return null;
    const response = await fetch(apiBase + '/api/tts', { ...json(body), signal });
    if (response.status !== 200) return null;
    const audio = await response.blob();
    return audio.size ? audio : null;
  },
  model: (signal?: AbortSignal) =>
    call<ModelResult>(() => request('/api/model', { signal }),
      () => ({ lm_studio_ok: true, active: defaultLocalModel, loaded: [defaultLocalModel, 'qwen/qwen3.5-9b'], cloud_model: 'codex-cli', cloud_ok: true })),
  ask: (body: AskBody) => call(() => askLive(body), () => mock.mockAsk(body)),
  choose: (body: ChooseBody) =>
    call<AskResult>(() => request('/api/choose', json(body)), () => mock.mockChoose(body)),
  voice: (audio: Blob, audioMode: ServiceMode, lang: Language, sttProvider: SttProvider = 'google') => {
    const form = new FormData();
    const extension = audio.type.includes('mp4') ? 'm4a' : audio.type.includes('wav') ? 'wav' : 'webm';
    form.append('audio', audio, `recording.${extension}`);
    form.append('audio_mode', audioMode);
    form.append('lang', lang);
    form.append('stt_provider', sttProvider);
    return call<VoiceResult>(() => request('/api/voice', { method: 'POST', body: form }), () => mock.mockVoice(lang, audioMode));
  },
};

export async function requestFromReference(reference: string, role: Role, sourceIsMock: boolean, signal: AbortSignal) {
  const results = await api.requests({ q: reference, role }, signal);
  const match = results.mock === sourceIsMock ? results.data.items.find(item => item.reference === reference) : undefined;
  if (!match) return { data: null, mock: results.mock };
  const detail = await api.detail(match.id, role, signal);
  return { data: detail.mock === sourceIsMock ? detail.data : null, mock: results.mock || detail.mock };
}

export async function requestsOnDate(date: string, filters: RequestsQuery, signal: AbortSignal): Promise<ApiResult<RequestsResult>> {
  const items: RequestsResult['items'] = [];
  let offset = 0;
  let usedMock = false;
  while (true) {
    const page = await api.requests({ ...filters, limit: 200, offset }, signal);
    usedMock ||= page.mock;
    items.push(...page.data.items.filter(item => item.created === date));
    offset += page.data.items.length;
    const oldest = page.data.items.at(-1);
    if (!oldest || oldest.created < date || offset >= page.data.total) break;
  }
  return { data: { total: items.length, items }, mock: usedMock };
}
