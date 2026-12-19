export function formatNumber(value: number, decimals = 0): string {
  if (!Number.isFinite(value)) return '0';
  return value.toLocaleString('vi-VN', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function formatTimer(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function formatTimestamp(unixSeconds: number): string {
  if (!unixSeconds || unixSeconds <= 0) return 'Chưa có';
  const date = new Date(unixSeconds * 1000);
  return date.toLocaleString('vi-VN', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    day: '2-digit',
    month: '2-digit',
  });
}

export function formatRelativeTime(unixSeconds: number): string {
  if (!unixSeconds || unixSeconds <= 0) return 'Chưa đồng bộ';
  const date = new Date(unixSeconds * 1000);
  return date.toLocaleString('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function extractAudioLevel(data: unknown): number {
  if (typeof data === 'number' && Number.isFinite(data)) {
    return Math.max(0, Math.min(1, data));
  }
  if (data && typeof data === 'object') {
    const obj = data as Record<string, unknown>;
    const candidate = obj.level ?? obj.rms ?? obj.value ?? 0;
    if (typeof candidate === 'number' && Number.isFinite(candidate)) {
      return Math.max(0, Math.min(1, candidate));
    }
  }
  return 0;
}

export function parseKeywordsText(text: string): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const part of text.split(/[\r\n,]+/)) {
    const cleaned = part.trim().replace(/\s+/g, ' ');
    if (cleaned && !seen.has(cleaned.toLowerCase())) {
      seen.add(cleaned.toLowerCase());
      result.push(cleaned);
    }
  }
  return result.slice(0, 80);
}

export function parseAliasesText(text: string): {
  aliases: Record<string, string>;
  invalidLines: number[];
} {
  const aliases: Record<string, string> = {};
  const invalidLines: number[] = [];
  const lines = text.split(/\r?\n/);

  lines.forEach((rawLine, index) => {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) return;
    const eqIndex = line.indexOf('=');
    if (eqIndex <= 0 || eqIndex === line.length - 1) {
      invalidLines.push(index + 1);
      return;
    }
    const key = line.slice(0, eqIndex).trim().toLowerCase().slice(0, 80);
    const val = line.slice(eqIndex + 1).trim().slice(0, 80);
    if (!key || !val) {
      invalidLines.push(index + 1);
      return;
    }
    aliases[key] = val;
  });

  return { aliases, invalidLines };
}

export function formatAliasesToText(aliases: Record<string, string>): string {
  return Object.entries(aliases)
    .map(([k, v]) => `${k} = ${v}`)
    .join('\n');
}

export const RECOMMENDED_WHISPER_MODELS = [
  'mad1999/pho-whisper-small-ct2',
  'mad1999/pho-whisper-medium-ct2',
  'mad1999/pho-whisper-large-ct2',
  'large-v3',
  'large-v3-turbo',
  'medium',
  'small',
  'base',
];

export const RECOMMENDED_TINY_AI_MODELS = [
  'jncraton/Qwen2.5-0.5B-Instruct-ct2-int8',
  'jncraton/Qwen2.5-1.5B-Instruct-ct2-int8',
];
