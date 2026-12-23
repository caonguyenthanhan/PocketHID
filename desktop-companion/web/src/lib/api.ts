import type {
  DesktopConfigPayload,
  EvalFeedbackPayload,
  EvalTracesResponse,
  FullStateSnapshot,
  GlossaryState,
  PairingMode,
  PairingPayload,
  TranscriptEntry,
  UsageStatsSummary,
} from '../types/api';

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export class PocketHidApiClient {
  readonly baseUrl: string;
  readonly token: string;

  constructor(port: number, token: string) {
    this.baseUrl = `http://127.0.0.1:${port}`;
    this.token = token;
  }

  private async request<T>(
    path: string,
    init: RequestInit = {},
  ): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set('X-PocketHID-Service-Token', this.token);
    if (init.body !== undefined && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }

    let response: Response;
    try {
      response = await fetch(`${this.baseUrl}${path}`, {
        ...init,
        headers,
      });
    } catch {
      throw new ApiError('Không kết nối được dịch vụ xử lý cục bộ.', 0);
    }

    const text = await response.text();
    let parsed: unknown = null;
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = null;
      }
    }

    if (!response.ok) {
      const serverErr =
        parsed && typeof parsed === 'object' && 'error' in parsed
          ? String((parsed as { error: unknown }).error)
          : `Yêu cầu thất bại (HTTP ${response.status}).`;
      throw new ApiError(serverErr, response.status);
    }

    return parsed as T;
  }

  getHealth(): Promise<{ ok: boolean; version: string; service_pid: number; uptime_s: number }> {
    return this.request('/api/health');
  }

  getState(): Promise<FullStateSnapshot> {
    return this.request('/api/state');
  }

  getPairing(mode: PairingMode): Promise<PairingPayload> {
    return this.request(`/api/pairing?mode=${encodeURIComponent(mode)}`);
  }

  rotatePairingToken(): Promise<PairingPayload> {
    return this.request('/api/pairing/rotate-token', { method: 'POST' });
  }

  setLanEnabled(enabled: boolean): Promise<{ ok: boolean; lan_running: boolean; lan_ip: string; lan_port: number }> {
    return this.request('/api/lan', {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    });
  }

  toggleRecord(): Promise<{ ok: boolean }> {
    return this.request('/api/action/toggle-record', { method: 'POST' });
  }

  toggleAgent(): Promise<{ ok: boolean }> {
    return this.request('/api/action/toggle-agent', { method: 'POST' });
  }

  cancelRecording(): Promise<{ ok: boolean }> {
    return this.request('/api/action/cancel', { method: 'POST' });
  }

  switchSource(): Promise<{ ok: boolean }> {
    return this.request('/api/action/switch-source', { method: 'POST' });
  }

  confirmAgent(planId: string, source: string): Promise<{ ok: boolean; action?: string; reason?: string }> {
    return this.request('/api/action/confirm-agent', {
      method: 'POST',
      body: JSON.stringify({ plan_id: planId, source }),
    });
  }

  dismissAgent(): Promise<{ ok: boolean }> {
    return this.request('/api/action/dismiss-agent', { method: 'POST' });
  }

  unloadAi(): Promise<{ ok: boolean; stats?: UsageStatsSummary }> {
    return this.request('/api/action/unload-ai', { method: 'POST' });
  }

  toggleDetachPill(
    detached?: boolean,
  ): Promise<{ ok: boolean; pill_detached: boolean; detached_count: number; detached_buffer: string }> {
    return this.request('/api/action/detach-pill', {
      method: 'POST',
      body: JSON.stringify(detached === undefined ? {} : { detached }),
    });
  }

  clearDetachedBuffer(): Promise<{ ok: boolean; detached_count: number; detached_buffer: string }> {
    return this.request('/api/action/clear-detached-buffer', { method: 'POST' });
  }

  updateSettings(
    partial: Partial<DesktopConfigPayload>,
  ): Promise<{ ok: boolean; config: DesktopConfigPayload; startup_enabled: boolean }> {
    return this.request('/api/settings', {
      method: 'POST',
      body: JSON.stringify(partial),
    });
  }

  getAudioDevices(): Promise<{ ok: boolean; devices: string[] }> {
    return this.request('/api/audio-devices');
  }

  getGlossary(): Promise<GlossaryState> {
    return this.request('/api/glossary');
  }

  saveGlossary(payload: {
    glossary_enabled: boolean;
    domain_context_enabled: boolean;
    enabled_glossary_packs?: string[];
    custom_glossary_packs?: Array<{
      id: string;
      name: string;
      enabled: boolean;
      keywords: string[];
      aliases: Record<string, string>;
    }>;
    user_keywords: string[];
    user_aliases: Record<string, string>;
  }): Promise<GlossaryState> {
    return this.request('/api/glossary', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  restoreGlossaryDefaults(): Promise<{
    ok: boolean;
    user_keywords: string[];
    user_aliases: Record<string, string>;
  }> {
    return this.request('/api/glossary/restore-defaults', { method: 'POST' });
  }

  getHistory(): Promise<{ ok: boolean; items: TranscriptEntry[] }> {
    return this.request('/api/history');
  }

  clearHistory(): Promise<{ ok: boolean }> {
    return this.request('/api/history', { method: 'DELETE' });
  }

  getEvalTraces(limit = 100): Promise<EvalTracesResponse> {
    return this.request(`/api/eval-traces?limit=${encodeURIComponent(String(limit))}`);
  }

  submitEvalFeedback(
    traceId: string,
    payload: EvalFeedbackPayload,
  ): Promise<{ ok: boolean; trace_id: string; user_status: string; feedback_reason: string }> {
    return this.request(`/api/eval-traces/${encodeURIComponent(traceId)}/feedback`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  clearEvalTraces(): Promise<{ ok: boolean }> {
    return this.request('/api/eval-traces', { method: 'DELETE' });
  }

  getStats(): Promise<UsageStatsSummary> {
    return this.request('/api/stats');
  }

  exportStatsCsv(): Promise<{ ok: boolean; path: string }> {
    return this.request('/api/stats/export-csv', { method: 'POST' });
  }

  resetStats(): Promise<{ ok: boolean; stats: UsageStatsSummary }> {
    return this.request('/api/stats/reset', { method: 'POST' });
  }

  openLog(): Promise<{ ok: boolean }> {
    return this.request('/api/system/open-log', { method: 'POST' });
  }

  openLogDir(): Promise<{ ok: boolean }> {
    return this.request('/api/system/open-log-dir', { method: 'POST' });
  }
}
