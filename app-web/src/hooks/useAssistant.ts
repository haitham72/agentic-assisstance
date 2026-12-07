import { useEffect, useRef, useState } from 'react';
import { api, defaultLocalModel, isLegacyThinkingError } from '../api/client';
import type { ApiResult } from '../api/client';
import type { AskBody, AskResult, Language, ServiceMode, Thinking, VoiceResult } from '../api/types';
import { useRecording } from './useRecording';
import { useSpeech } from './useSpeech';

export interface AssistantTurn {
  question: string;
  result: ApiResult<AskResult>;
  thinking: Thinking;
  llm: ServiceMode;
  transcript?: ApiResult<VoiceResult>;
}

export function useAssistant({ lang, llm, audioMode, model, autoReadVoiceAnswers }: {
  lang: Language; llm: ServiceMode; audioMode: ServiceMode; model: string; autoReadVoiceAnswers: boolean;
}) {
  const { isSpeaking, speak, stopSpeech } = useSpeech(audioMode);
  const [audioTurn, setAudioTurn] = useState<AssistantTurn | null>(null);
  const autoRead = useRef(autoReadVoiceAnswers);
  useEffect(() => { autoRead.current = autoReadVoiceAnswers; }, [autoReadVoiceAnswers]);
  const session = useRef<string | null>(null);
  const working = useRef(false);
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
    if (answer.status !== 'answer' || !text.trim()) return;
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
    setPendingQuestion(question);
    setPhase('Thinking');
    try {
      save({ question, thinking, llm, result: await api.ask(body), transcript: voice });
    } catch (error) {
      setFailure(isLegacyThinkingError(error) ? 'This server supports Instant only. Select Instant and try again.'
        : 'I couldn’t complete the request. Please try again.');
    } finally {
      finish();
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
    setFailure('');
    setPhase('Thinking');
    try {
      save({ ...turn, result: await api.choose({ session_id: getSession(), person_reference: reference }) });
    } catch {
      setFailure('I couldn’t complete the request. Please try again.');
    } finally {
      finish();
    }
  }

  async function transcribe(blob: Blob) {
    setPhase('Transcribing');
    let response: ApiResult<VoiceResult>;
    try {
      response = await api.voice(blob, audioMode, lang);
    } catch {
      setFailure('The recording couldn’t be transcribed. You can type your question below.');
      finish(null);
      return;
    }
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

  const busy = phase === 'Listening' || phase === 'Transcribing' || phase === 'Thinking';

  return {
    ask, choose, llm, thinking, setThinking, phase, pendingQuestion, failure, turns, transcript, busy,
    isSpeaking, audioTurn, playAnswer, stopSpeech,
    listen, stop: recording.stop, cancel: recording.cancel,
  };
}

export type AssistantState = ReturnType<typeof useAssistant>;
