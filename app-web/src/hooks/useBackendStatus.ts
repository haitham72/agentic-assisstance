import { api } from '../api/client';
import type { BackendStatusState } from '../components/BackendStatus';
import { useResource } from './useResource';

function degraded(status: boolean | string | undefined) {
  if (typeof status === 'string') {
    return !['ok', 'ready', 'up', 'available', 'configured', 'enabled', 'healthy', 'true'].includes(status.trim().toLowerCase());
  }
  return status === false;
}

export function useBackendStatus() {
  const { result, error, retry: refresh } = useResource(api.health);
  const health = result?.data;
  let state: BackendStatusState = 'checking';
  if (error) state = 'offline';
  else if (result) {
    if (!health) state = 'unknown';
    else {
      const cloud = [health.llm_cloud?.ok, health.stt?.cloud, health.tts?.cloud];
      state = !health.ok || cloud.some(degraded) ? 'limited' : 'ready';
    }
  }
  return { state, refresh };
}
