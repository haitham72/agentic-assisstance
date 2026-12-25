import { useEffect, useRef, useState } from 'react';
import { api, defaultLocalModel, isLegacyThinkingError, refusalMessage } from '../api/client';
import type { ApiResult } from '../api/client';
import type { AskBody, AskResult, Language, ServiceMode, SttProvider, Thinking, VoiceResult } from '../api/types';
import { useRecording } from './useRecording';
import { useSpeech } from './useSpeech';

export interface AssistantTurn {
  question: string;
  result: ApiResult<AskResult>;
  thinking: Thinking;
  llm: ServiceMode;
  transcript?: ApiResult<VoiceResult>;
}

export function useAssistant({ lang, llm, audioMode, sttProvider, model, autoReadVoiceAnswers }: {
  lang: Language; llm: ServiceMode; audioMode: ServiceMode; sttProvider: SttProvider; model: string; autoReadVoiceAnswers: boolean;
}) {
  const { isSpeaking, speak, stopSpeech } = useSpeech(audioMode);
  const [audioTurn, setAudioTurn] = useState<AssistantTurn | null>(null);
  const autoRead = useRef(autoReadVoiceAnswers);
  useEffect(() => { autoRead.current = autoReadVoiceAnswers; }, [autoReadVoiceAnswers]);
  const session = useRef<string | null>(null);
  const working = useRef(false);
  const chat = useRef(0);          // bumped by newChat(); late results from an older chat are dropped
  const [thinking, setThinking] = useState<Thinking>('instant');
  const [phase, setPhase] = useState<'Listening' | 'Transcribing' | 'Thinking' | 'Answer' | null>(null);
  const [turns, setTurns] = useState<AssistantTurn[]>([]);
  const [pendingQuestion, setPendingQuestion] = useState('');
  const [failure, setFailure] = useState('');
  const [transcript, setTranscript] = useState<ApiResult<VoiceResult>>();

  function getSession() {
    if (!session.current) {
      session.current = window.crypto.randomUUID?.() ??
        'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, character => {
          const value = window.crypto.getRandomValues(new Uint8Array(1))[0];
          return (character === 'x' ? value & 15 : (value & 3) | 8).toString(16);
        });
    }
    return session.current;
  }

  function playAnswer(turn: AssistantTurn) {
    const answer = turn.result.data;
    const text = answer.spoken_summary || answer.answer;
    if ((answer.status !== 'answer' && answer.status !== 'chat') || !text.trim()) return;
    setAudioTurn(turn);
    void speak(text);
  }

  function save(turn: AssistantTurn) {
    setTurns(previous => [...previous, turn]);
    if (Boolean(turn.transcript) && autoRead.current) playAnswer(turn);
  }

  function finish(next: typeof phase = 'Answer') {
    working.current = false;
    setPendingQuestion('');
    setPhase(next);
  }

  async function runAsk(question: string, voice?: ApiResult<VoiceResult>) {
    const body: AskBody = {
      session_id: getSession(), question, llm, model: model || defaultLocalModel,
      ...(llm === 'local' ? { thinking } : {}),
    };
    const gen = chat.current;
    setPendingQuestion(question);
    setPhase('Thinking');
    try {
      const result = await api.ask(body);
      if (gen === chat.current) save({ question, thinking, llm, result, transcript: voice });
    } catch (error) {
      if (gen === chat.current) setFailure(refusalMessage(error) ?? (isLegacyThinkingError(error) ? 'This server supports Instant only. Select Instant and try again.'
        : 'I couldn’t complete the request. Please try again.'));
    } finally {
      if (gen === chat.current) finish();
    }
  }

  async function ask(text: string) {
    const question = text.trim();
    if (!question || working.current) return;
    working.current = true;
    setFailure('');
    setTranscript(undefined);
    stopSpeech();
    await runAsk(question);
  }

  async function choose(index: number, reference: string) {
    if (working.current || index !== turns.length - 1 || turns[index].result.data.status !== 'clarify') return;
    const turn = turns[index];
    working.current = true;
    const gen = chat.current;
    setFailure('');
    setPhase('Thinking');
    try {
      const result = await api.choose({ session_id: getSession(), person_reference: reference });
      if (gen === chat.current) save({ ...turn, result });
    } catch {
      if (gen === chat.current) setFailure('I couldn’t complete the request. Please try again.');
    } finally {
      if (gen === chat.current) finish();
    }
  }

  async function transcribe(blob: Blob) {
    const gen = chat.current;
    setPhase('Transcribing');
    let response: ApiResult<VoiceResult>;
    try {
      response = await api.voice(blob, audioMode, lang, sttProvider);
    } catch (error) {
      if (gen !== chat.current) return;
      setFailure(refusalMessage(error) ?? 'The recording couldn’t be transcribed. You can type your question below.');
      finish(null);
      return;
    }
    if (gen !== chat.current) return;
    setTranscript(response);
    const text = response.data.text.trim();
    if (!text) {
      setFailure('No speech was detected. Please try again.');
      finish(null);
      return;
    }
    await runAsk(text, response);
  }

  const recording = useRecording(
    blob => { void transcribe(blob); },
    () => { setFailure('Microphone access is unavailable. You can type your question below.'); finish(null); },
    () => finish(null),
  );

  function listen() {
    if (working.current) return;
    working.current = true;
    stopSpeech();
    setFailure('');
    setTranscript(undefined);
    setPhase('Listening');
    void recording.start();
  }

  /** Start over: clear the conversation and forget the server-side follow-up context. */
  function newChat() {
    chat.current += 1;
    recording.cancel();
    stopSpeech();
    working.current = false;
    setTurns([]);
    setPendingQuestion('');
    setFailure('');
    setTranscript(undefined);
    setAudioTurn(null);
    setPhase(null);
    const old = session.current;
    session.current = null;
    if (old) void api.reset(old).catch(() => {});
  }

  const busy = phase === 'Listening' || phase === 'Transcribing' || phase === 'Thinking';

  return {
    ask, choose, llm, thinking, setThinking, phase, pendingQuestion, failure, turns, transcript, busy,
    isSpeaking, audioTurn, playAnswer, stopSpeech, newChat,
    listen, stop: recording.stop, cancel: recording.cancel,
  };
}

export type AssistantState = ReturnType<typeof useAssistant>;
