import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api/client';
import type { ServiceMode } from '../api/types';

interface Playback {
  controller: AbortController;
  audio?: HTMLAudioElement;
  url?: string;
}

function releaseAudio(playback: Playback) {
  playback.controller.abort();
  if (playback.audio) {
    playback.audio.pause();
    playback.audio.removeAttribute('src');
    playback.audio.load();
  }
  if (playback.url) URL.revokeObjectURL(playback.url);
}

export function useSpeech(audioMode: ServiceMode) {
  const current = useRef<Playback | null>(null);
  const [isSpeaking, setIsSpeaking] = useState(false);

  const clearPlayback = useCallback(() => {
    const playback = current.current;
    current.current = null;
    if (playback) releaseAudio(playback);
  }, []);

  function stopSpeech() {
    clearPlayback();
    setIsSpeaking(false);
  }

  useEffect(() => clearPlayback, [clearPlayback]);

  async function speak(text: string) {
    if (!text.trim()) return;
    stopSpeech();
    const arabic = text.match(/\p{Script=Arabic}/gu)?.length ?? 0;
    const latin = text.match(/\p{Script=Latin}/gu)?.length ?? 0;
    const lang = arabic > latin ? 'ar' : 'en';
    const playback: Playback = { controller: new AbortController() };
    current.current = playback;

    function finish() {
      if (current.current === playback) stopSpeech();
    }

    const timeout = window.setTimeout(() => playback.controller.abort(), 2500);
    let blob: Blob | null;
    try {
      blob = await api.tts({ text, lang, audio_mode: audioMode }, playback.controller.signal);
    } catch {
      blob = null;
    } finally {
      window.clearTimeout(timeout);
    }
    if (current.current !== playback) return;
    if (!blob || playback.controller.signal.aborted) {
      finish();
      return;
    }

    try {
      playback.url = URL.createObjectURL(blob);
      const audio = new Audio(playback.url);
      playback.audio = audio;
      for (const event of ['ended', 'error', 'pause']) audio.addEventListener(event, finish, { once: true });
      await audio.play();
      if (current.current === playback) setIsSpeaking(true);
    } catch {
      finish();
    }
  }

  return { isSpeaking, speak, stopSpeech };
}
