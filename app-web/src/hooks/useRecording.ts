import { useEffect, useRef } from 'react';

interface Capture {
  stream?: MediaStream;
  recorder?: MediaRecorder;
  stopTimer?: number;
  chunks: Blob[];
}

const RECORDING_TAIL_MS = 1000;

export function useRecording(onAudio: (blob: Blob) => void, onError: () => void, onCancel: () => void) {
  const current = useRef<Capture | null>(null);

  function discard(capture: Capture) {
    if (current.current === capture) current.current = null;
    window.clearTimeout(capture.stopTimer);
    capture.stopTimer = undefined;
    if (capture.recorder?.state === 'recording') capture.recorder.stop();
    capture.stream?.getTracks().forEach(track => track.stop());
  }

  useEffect(() => () => {
    const capture = current.current;
    if (capture) discard(capture);
  }, []);

  async function start() {
    if (current.current) return;
    const capture: Capture = { chunks: [] };
    current.current = capture;
    try {
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) throw new Error('Microphone unavailable');
      capture.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (current.current !== capture) {
        discard(capture);
        return;
      }
      const mimeType = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/webm'].find(type => MediaRecorder.isTypeSupported(type));
      const recorder = new MediaRecorder(capture.stream, mimeType ? { mimeType } : undefined);
      capture.recorder = recorder;
      recorder.ondataavailable = event => {
        if (event.data.size) capture.chunks.push(event.data);
      };
      recorder.onstop = () => {
        if (current.current !== capture) return;
        discard(capture);
        const audio = new Blob(capture.chunks, { type: recorder.mimeType || capture.chunks[0]?.type });
        if (audio.size) onAudio(audio);
        else onCancel();
      };
      recorder.onerror = () => {
        if (current.current !== capture) return;
        discard(capture);
        onError();
      };
      recorder.start();
    } catch {
      if (current.current !== capture) return;
      discard(capture);
      onError();
    }
  }

  function stop() {
    const capture = current.current;
    if (!capture || capture.stopTimer !== undefined) return;
    const recorder = capture.recorder;
    if (recorder?.state === 'recording') {
      capture.stopTimer = window.setTimeout(() => {
        capture.stopTimer = undefined;
        if (current.current === capture && recorder.state === 'recording') recorder.stop();
      }, RECORDING_TAIL_MS);
    } else if (!recorder) {
      discard(capture);
      onCancel();
    }
  }

  function cancel() {
    const capture = current.current;
    if (!capture) return;
    discard(capture);
    onCancel();
  }

  return { start, stop, cancel };
}
