import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api/client';
import type { ServiceMode } from '../api/types';

interface Playback {
  controller: AbortController;
  audio?: HTMLAudioElement;
  url?: string;
}

// iOS Safari only lets an <audio> element play if it was first played inside a user gesture.
// Our clip arrives after an await (fetch), so we reuse ONE element and unlock it with a
// silent clip on the user's first tap; later play() calls on it are then allowed.
const SILENT_WAV = 'data:audio/wav;base64,UklGRnQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YVAAAACAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgA==';
let sharedAudio: HTMLAudioElement | null = null;
let unlocked = false;

function getAudio(): HTMLAudioElement {
  sharedAudio ??= new Audio();
  return sharedAudio;
}

const UNLOCK_EVENTS = ['pointerdown', 'touchend', 'keydown'];
let unlocking = false;

function unlockAudio() {
  const audio = getAudio();
  // Never touch an element that is busy: resetting src would cut off an answer that is already playing.
  if (unlocked || unlocking || (audio.src && audio.src !== SILENT_WAV && !audio.paused)) return;
  unlocking = true;
  audio.src = SILENT_WAV;
  audio.play().then(() => {
    unlocked = true;
    for (const event of UNLOCK_EVENTS) document.removeEventListener(event, unlockAudio, { capture: true });
  }, () => {}).finally(() => { unlocking = false; });
}

if (typeof document !== 'undefined') {
  for (const event of UNLOCK_EVENTS) {
    document.addEventListener(event, unlockAudio, { capture: true, passive: true });
  }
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
      const audio = getAudio();
      audio.pause();
      audio.src = playback.url;
      playback.audio = audio;
      for (const event of ['ended', 'error', 'pause']) {
        audio.addEventListener(event, finish, { once: true, signal: playback.controller.signal });
      }
      await audio.play();
      if (current.current === playback) setIsSpeaking(true);
    } catch {
      finish();
    }
  }

  return { isSpeaking, speak, stopSpeech };
}
