import { useEffect, useState } from 'react';
import type { ApiResult } from '../api/client';

export function useResource<T>(load: (signal: AbortSignal) => Promise<ApiResult<T>>, enabled = true) {
  const [state, setState] = useState<{ result?: ApiResult<T>; error: boolean }>({ error: false });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    setState({ error: false });
    load(controller.signal).then(
      result => { if (!controller.signal.aborted) setState({ result, error: false }); },
      () => { if (!controller.signal.aborted) setState({ error: true }); },
    );
    return () => controller.abort();
  }, [load, attempt, enabled]);

  return { ...state, retry: () => setAttempt(value => value + 1) };
}
