import { ArrowUp, AudioLines, Mic, SquarePen, Square } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { mockMode } from '../api/client';
import type { Language, Role, Thinking } from '../api/types';
import type { AssistantState } from '../hooks/useAssistant';
import { translator } from '../i18n';
import { AssistantAnswer } from '../components/AssistantAnswer';
import { Header } from '../components/Header';
import { MockBadge } from '../components/MockBadge';
import type { DetailTarget } from './DetailScreen';

const prompts = [
  'How many paid assistance requests did Saeed get this year?',
  'Show paid assistance by category',
];

export function AssistantScreen({ lang, role, assistant, back, open, status }: {
  lang: Language; role: Role; assistant: AssistantState; back: () => void; open: (target: DetailTarget) => void; status: ReactNode;
}) {
  const [draft, setDraft] = useState('');
  const content = useRef<HTMLDivElement>(null);
  const latest = useRef<HTMLElement>(null);
  const t = translator(lang);
  const { turns, phase, busy, pendingQuestion, failure, transcript, isSpeaking, audioTurn, stopSpeech } = assistant;
  const listening = phase === 'Listening';
  const showToolbar = assistant.llm === 'local' || isSpeaking;

  useEffect(() => {
    const panel = content.current;
    if (!panel) return;
    if (busy || failure) panel.scrollTop = panel.scrollHeight;
    else if (latest.current) panel.scrollTop = latest.current.offsetTop;
  }, [turns.length, phase, busy, failure]);

  return (
    <div className={showToolbar ? 'assistant-page' : 'assistant-page assistant-page-no-toolbar'}>
      <Header title={t('Assistant')} lang={lang} back={back} action={<>{(mockMode || transcript?.mock) && <MockBadge lang={lang} />}{status}
        <button className="icon-btn" onClick={assistant.newChat} aria-label={t('New chat')} title={t('New chat')}
          disabled={!assistant.turns.length && !assistant.busy && !assistant.failure}><SquarePen size={17} /></button></>} />
      {showToolbar && <div className="assistant-toolbar">
        {assistant.llm === 'local' && <label><span>{t('Thinking mode')}</span>
          <select aria-label={t('Thinking mode')} value={assistant.thinking} onChange={event => assistant.setThinking(event.target.value as Thinking)} disabled={busy}>
            <option value="instant">{t('Instant')}</option>
            <option value="medium">{t('Medium')}</option>
            <option value="high">{t('High')}</option>
          </select>
        </label>}
        {isSpeaking && <button type="button" className="stop-audio" onClick={stopSpeech}>
          <Square size={12} fill="currentColor" /> {t('Stop audio')}
        </button>}
      </div>}
      <div className="assistant-scroll" ref={content}>
        {!turns.length && !busy && (
          <section className="assistant-welcome">
            <span className="assistant-symbol"><AudioLines size={32} strokeWidth={1.65} /></span>
            <h2>{t('Ask about assistance')}</h2>
            <p>{t('Ask about payments, requests, or a beneficiary.')}</p>
            <div className="suggestions">{prompts.map(prompt => (
              <button key={prompt} onClick={() => void assistant.ask(t(prompt))}>{t(prompt)} <ArrowUp size={14} /></button>
            ))}</div>
          </section>
        )}
        {turns.map((turn, index) => (
          <article className="answer-turn" key={index} ref={index === turns.length - 1 ? latest : undefined}>
            <AssistantAnswer {...{ turn, lang, role, open }} active={index === turns.length - 1 && !busy}
              choose={reference => void assistant.choose(index, reference)}
              followUp={question => void assistant.ask(question)} playAnswer={() => assistant.playAnswer(turn)}
              isSpeaking={isSpeaking && audioTurn === turn} stopSpeech={stopSpeech} />
          </article>
        ))}
        {busy && <div className="working-turn">
          {pendingQuestion && <div className="question-group">
            <p className="question-bubble" dir="auto">{pendingQuestion}</p>
            {transcript && <p className="transcript-meta">{t('Voice transcript')}
              {transcript.data.engine && <> · <bdi>{transcript.data.engine}</bdi></>}</p>}
          </div>}
          <p className="phase-label" role="status"><span />{phase && t(phase)}…</p>
        </div>}
        {failure && <p className="assistant-error" role="status">{t(failure)}</p>}
      </div>
      <div className="assistant-composer">
        <form onSubmit={event => {
          event.preventDefault();
          if (!draft.trim() || busy) return;
          void assistant.ask(draft);
          setDraft('');
        }}>
          <input type="text" value={draft} onChange={event => setDraft(event.target.value)}
            aria-label={t('Type a question')} placeholder={t('Type a question')} dir="auto" />
          <button className="send-btn" aria-label={t('Send question')} disabled={busy || !draft.trim()}><ArrowUp size={20} /></button>
        </form>
        {(!busy || listening) && <div className="mic-controls">
          {listening && <button type="button" className="cancel-recording" onClick={assistant.cancel}>
            {t('Cancel recording')}
          </button>}
          <span className="mic-instruction"><Mic size={13} /> {t(listening ? 'Tap to stop' : 'Tap to talk')}</span>
        </div>}
      </div>
    </div>
  );
}
