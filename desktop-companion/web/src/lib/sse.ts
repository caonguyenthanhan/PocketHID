import type { SseMessage } from '../types/api';

export interface SseSubscriptionOptions {
  baseUrl: string;
  token: string;
  initialSeq?: number;
  onMessage: (message: SseMessage) => void;
  onConnectionChange?: (connected: boolean) => void;
}

function parseBlock(block: string): SseMessage | null {
  let seq: number | null = null;
  let event = 'message';
  const dataLines: string[] = [];

  for (const rawLine of block.split(/\r?\n/)) {
    if (!rawLine || rawLine.startsWith(':')) {
      continue;
    }
    const colonIdx = rawLine.indexOf(':');
    const field = colonIdx === -1 ? rawLine : rawLine.slice(0, colonIdx);
    let value = colonIdx === -1 ? '' : rawLine.slice(colonIdx + 1);
    if (value.startsWith(' ')) {
      value = value.slice(1);
    }

    if (field === 'id') {
      const parsed = Number.parseInt(value, 10);
      if (Number.isFinite(parsed)) {
        seq = parsed;
      }
    } else if (field === 'event') {
      event = value || 'message';
    } else if (field === 'data') {
      dataLines.push(value);
    }
  }

  if (dataLines.length === 0 && seq === null) {
    return null;
  }

  const rawData = dataLines.join('\n');
  let parsedData: unknown = rawData;
  if (rawData) {
    try {
      parsedData = JSON.parse(rawData);
    } catch {
      parsedData = rawData;
    }
  }

  return { seq, event, data: parsedData };
}

/**
 * Subscribe to GET /api/events?from=<seq> using fetch() + ReadableStream
 * so the required X-PocketHID-Service-Token header is always sent.
 */
export function subscribeToServiceEvents(options: SseSubscriptionOptions): () => void {
  const { baseUrl, token, onMessage, onConnectionChange } = options;
  let lastSeq = options.initialSeq ?? 0;
  let stopped = false;
  let activeController: AbortController | null = null;
  let retryDelayMs = 1000;
  let timerId: number | null = null;

  const scheduleReconnect = () => {
    if (stopped) return;
    onConnectionChange?.(false);
    const delay = retryDelayMs;
    retryDelayMs = Math.min(5000, retryDelayMs * 2);
    timerId = window.setTimeout(() => {
      timerId = null;
      void connect();
    }, delay);
  };

  const connect = async () => {
    if (stopped) return;
    activeController = new AbortController();

    try {
      const response = await fetch(`${baseUrl}/api/events?from=${lastSeq}`, {
        method: 'GET',
        headers: {
          'X-PocketHID-Service-Token': token,
          Accept: 'text/event-stream',
        },
        cache: 'no-store',
        signal: activeController.signal,
      });

      if (!response.ok || !response.body) {
        scheduleReconnect();
        return;
      }

      retryDelayMs = 1000;
      onConnectionChange?.(true);

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      while (!stopped) {
        const { done, value } = await reader.read();
        if (done) {
          break;
        }
        buffer += decoder.decode(value, { stream: true });

        let boundaryMatch = buffer.match(/\r?\n\r?\n/);
        while (boundaryMatch && boundaryMatch.index !== undefined) {
          const block = buffer.slice(0, boundaryMatch.index);
          buffer = buffer.slice(boundaryMatch.index + boundaryMatch[0].length);
          const msg = parseBlock(block);
          if (msg) {
            if (msg.seq !== null && msg.seq > lastSeq) {
              lastSeq = msg.seq;
            }
            onMessage(msg);
          }
          boundaryMatch = buffer.match(/\r?\n\r?\n/);
        }
      }

      if (!stopped) {
        scheduleReconnect();
      }
    } catch {
      if (!stopped) {
        scheduleReconnect();
      }
    }
  };

  void connect();

  return () => {
    stopped = true;
    if (timerId !== null) {
      window.clearTimeout(timerId);
    }
    activeController?.abort();
  };
}
