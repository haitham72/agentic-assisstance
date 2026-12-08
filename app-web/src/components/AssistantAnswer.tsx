import { ArrowUpRight, AudioLines, Square, Volume2 } from 'lucide-react';
import { useState } from 'react';
import { answerInterpretation } from '../api/answerInterpretation';
import type { AnswerBlock, Language, Role, Thinking } from '../api/types';
import type { AssistantTurn } from '../hooks/useAssistant';
import { localDate, money, number, translator } from '../i18n';
import type { DetailTarget } from '../screens/DetailScreen';
import { AnswerVisual } from './AnswerVisual';
import { Avatar } from './Avatar';
import { EvidenceCard } from './EvidenceCard';
import { MockBadge } from './MockBadge';

const thinkingLabels: Record<Thinking, string> = { instant: 'Instant', medium: 'Medium', high: 'High' };
const previewCount = 3;

/** Names the answer is about, taken from the structured result (never guessed from the text). */
function answerNames(data: AssistantTurn['result']['data']): string[] {
  const steps = data.steps;
  const names = [steps?.person?.name_en, ...(steps?.people ?? []).map(p => p.name_en),
    ...(data.evidence?.records ?? []).flatMap(r => [r.name_en, r.name_ar]),
    ...(data.candidates ?? []).map(c => c.name_en)];
  if (steps?.query_spec?.group_by === 'person') names.push(...(steps.rows ?? []).map(r => String(r[1] ?? "")));
  return [...new Set(names.filter((n): n is string => typeof n === 'string' && n.trim().length > 2))]
    .sort((a, b) => b.length - a.length);
}

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** Bold the names, keep ISO dates on one line. */
function rich(text: string, names: string[]) {
  // Whole names only: "حمد المنصوري" must not be bolded inside "أحمد المنصوري".
  const named = names.map(n => `|(?<![\\p{L}\\p{M}\\p{N}])${escapeRe(n)}(?![\\p{L}\\p{M}\\p{N}])`).join('');
  const pattern = new RegExp(`(\\b\\d{4}-\\d{2}-\\d{2}\\b${named})`, 'gu');
  return text.split(pattern).map((part, index) => index % 2 === 0 ? part
    : /^\d{4}-\d{2}-\d{2}$/.test(part) ? <bdi className="answer-date" key={index}>{part}</bdi>
      : <strong className="answer-name" key={index}><bdi>{part}</bdi></strong>);
}

export function AssistantAnswer({ turn, lang, role, active, choose, followUp, isSpeaking, playAnswer, stopSpeech, open }: {
  turn: AssistantTurn;
  lang: Language;
  role: Role;
  active: boolean;
  choose: (reference: string) => void;
  followUp: (question: string) => void;
  isSpeaking: boolean;
  playAnswer: () => void;
  stopSpeech: () => void;
  open: (target: DetailTarget) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const t = translator(lang);
  const { result, transcript } = turn;
  const answer = result.data;
  const answered = answer.status === 'answer';
  const clarify = answer.status === 'clarify';
  const chart: AnswerBlock | null = answer.block ?? (answer.steps?.columns?.length && answer.steps.rows?.length ? {
    kind: 'table', title: t('Answer'), subtitle: '',
    payload: { columns: answer.steps.columns, rows: answer.steps.rows },
  } : null);
  const evidence = answer.evidence;
  const records = evidence?.records ?? [];
  const message = answered || clarify || answer.status === 'chat' ? answer.answer : answer.status === 'not_found'
    ? t('I couldn’t find a matching beneficiary.') : answer.status === 'unsupported'
      ? t('I can’t answer that question with the available records.') : t('I couldn’t complete the request. Please try again.');
  const [headline, ...rest] = message.split('\n');
  const details = rest.join('\n').trim();
  const names = answerNames(answer);
  const actualThinking = answer.thinking;
  const mode = actualThinking === 'instant' || actualThinking === 'medium' || actualThinking === 'high' ? actualThinking : turn.thinking;
  const total = answer.timing_ms?.total;
  const showThinking = turn.llm === 'local' && answer.llm !== 'cloud' && answer.model !== 'codex-cli';
  const interpretation = answered ? answerInterpretation(answer.steps) : null;

  return (
    <>
      <div className="question-group">
        <p className="question-bubble" dir="auto">{turn.question}</p>
        {transcript && <p className="transcript-meta">{t('Voice transcript')}
          {transcript.data.engine && <> · <bdi>{transcript.data.engine}</bdi></>}</p>}
      </div>
      <div className="answer-content">
        <div className="answer-heading">
          <span className="answer-author"><span className="answer-avatar"><AudioLines size={16} /></span>{t('Assistant')}</span>
          {(result.mock || transcript?.mock) && <MockBadge lang={lang} />}
          {answered && <button className="icon-btn" aria-label={t(isSpeaking ? 'Stop audio' : 'Replay answer')}
            onClick={isSpeaking ? stopSpeech : playAnswer}>
            {isSpeaking ? <Square size={16} fill="currentColor" /> : <Volume2 size={19} />}
          </button>}
        </div>
        <p className={answered ? 'answer-headline' : 'answer-message'} dir="auto">{rich(headline, names)}</p>
        {!!details && <p className="answer-details" dir="auto">{rich(details, names)}</p>}
        {interpretation && <p className="answer-interpretation">
          {t('Interpreted as:')}{' '}
          <bdi>{t(interpretation.subject)}</bdi>{' · '}
          <bdi>{[t(interpretation.label), interpretation.group, interpretation.comparison].filter(Boolean).join(', ')}</bdi>{' · '}
          <bdi>{t(interpretation.dates)}</bdi>
          {!!interpretation.filters.length && <>{' · '}{t('Filter:')}{' '}<bdi>{interpretation.filters.join(', ')}</bdi></>}
        </p>}
        {clarify && <div className="candidate-list">{(answer.candidates ?? []).map(candidate => {
          const name = lang === 'ar' ? candidate.name_ar || candidate.name_en : candidate.name_en;
          return (
            <button className="person-row candidate-card" key={candidate.person_reference} disabled={!active}
              onClick={() => choose(candidate.person_reference)}>
              <Avatar photo={null} initials={candidate.name_en.split(' ').filter(Boolean).slice(0, 2).map(word => word[0]).join('')}
                seed={candidate.person_reference} size={40} />
              <span className="person-copy"><strong dir="auto">{name}</strong>
                <small><bdi>{candidate.person_reference}</bdi>{candidate.occupation && ` · ${t(candidate.occupation)}`}
                  {candidate.registered_at && ` · ${localDate(candidate.registered_at, lang)}`}</small>
              </span>
              <span className="person-total">{money(candidate.total_paid_aed, lang)}</span>
            </button>
          );
        })}</div>}
        {answered && chart && <AnswerVisual block={chart} lang={lang} role={role} />}
        {answered && evidence && !!records.length && <section className="evidence-section">
          <div className="evidence-heading">
            <h3>{t('Evidence')} <span className="count-badge">{number(records.length, lang)}
              {evidence.total_records > records.length && ` ${t('of')} ${number(evidence.total_records, lang)}`}</span></h3>
            {records.length > previewCount && <button className="icon-btn evidence-expand" aria-expanded={expanded}
              onClick={() => setExpanded(value => !value)}>{t(expanded ? 'Show less' : 'Show all')}</button>}
          </div>
          <div className="rows">{(expanded ? records : records.slice(0, previewCount)).map(record => (
            <EvidenceCard key={record.reference} record={record} lang={lang} role={role} open={() => open({ record, mock: result.mock })} />
          ))}</div>
        </section>}
        {answered && !!answer.suggestions?.length && <div className="follow-up-chips" aria-label={t('Follow-up questions')}>
          {answer.suggestions.map(suggestion => <button key={suggestion.question} disabled={!active}
            onClick={() => followUp(suggestion.question)}><bdi>{suggestion.label}</bdi><ArrowUpRight size={14} /></button>)}
        </div>}
        {answered && <p className="answer-meta">
          {answer.model && <bdi>{answer.model}</bdi>}
          {answer.llm && <span>{t(answer.llm === 'cloud' ? 'Cloud' : 'Local')}</span>}
          {showThinking && <span>{t(thinkingLabels[mode])}</span>}
          {typeof total === 'number' && <span>{number(total, lang)} {t('ms')}</span>}
          {answer.fallback === 'local' && <span className="answer-fallback">{t('answered locally')}</span>}
        </p>}
      </div>
    </>
  );
}
