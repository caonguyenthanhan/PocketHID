import type { ServiceBootstrap } from '../types/api';

const BOOTSTRAP_TIMEOUT_MS = 30_000;
const BOOTSTRAP_POLL_INTERVAL_MS = 500;
const DEFAULT_VERSION = '3.0.0';

let cachedLogDir = '';
let cachedLogPath = '';

interface RawTauriServiceInfo {
  port?: number | null;
  token?: string;
  version?: string;
  error?: string | null;
  logDir?: string;
  logPath?: string;
  log_dir?: string;
  log_path?: string;
  startup_enabled?: boolean;
}

export function isTauriRuntime(): boolean {
  return typeof window !== 'undefined' && Boolean(window.__TAURI_INTERNALS__);
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

async function invokeTauri<T>(
  command: string,
  args?: Record<string, unknown>,
): Promise<T> {
  const { invoke } = await import('@tauri-apps/api/core');
  return invoke<T>(command, args);
}

function readBrowserBootstrap(): ServiceBootstrap {
  const injected = typeof window !== 'undefined' ? window.__POCKETHID_BOOTSTRAP__ : undefined;
  if (injected) {
    return {
      port: injected.port ?? null,
      token: injected.token ?? '',
      version: injected.version ?? DEFAULT_VERSION,
      error: injected.error ?? null,
      log_dir: injected.log_dir ?? '~/.pockethid',
      log_path: injected.log_path ?? '~/.pockethid/desktop.log',
      startup_enabled: injected.startup_enabled,
    };
  }

  const params =
    typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : new URLSearchParams();
  const queryPort = params.get('port');
  const queryToken = params.get('token');
  const envPort = import.meta.env.VITE_SERVICE_PORT;
  const envToken = import.meta.env.VITE_SERVICE_TOKEN;
  const rawPort = queryPort || envPort || '';
  const token = queryToken || envToken || '';
  const parsedPort = rawPort ? Number.parseInt(rawPort, 10) : NaN;

  if (Number.isInteger(parsedPort) && parsedPort > 0 && parsedPort <= 65535 && token) {
    return {
      port: parsedPort,
      token,
      version: import.meta.env.VITE_SERVICE_VERSION || DEFAULT_VERSION,
      error: null,
      log_dir: '~/.pockethid',
      log_path: '~/.pockethid/desktop.log',
    };
  }

  return {
    port: null,
    token: '',
    version: import.meta.env.VITE_SERVICE_VERSION || DEFAULT_VERSION,
    error:
      'Chưa kết nối được dịch vụ xử lý nền. Hãy mở ứng dụng PocketHID Desktop hoặc truyền VITE_SERVICE_PORT và VITE_SERVICE_TOKEN khi chạy chế độ phát triển.',
    log_dir: '~/.pockethid',
    log_path: '~/.pockethid/desktop.log',
  };
}

export async function waitForServiceBootstrap(): Promise<ServiceBootstrap> {
  if (!isTauriRuntime()) {
    return readBrowserBootstrap();
  }

  const deadline = Date.now() + BOOTSTRAP_TIMEOUT_MS;
  let lastBootstrap: ServiceBootstrap | null = null;

  while (Date.now() < deadline) {
    try {
      const payload = await invokeTauri<RawTauriServiceInfo>('get_service_info');
      const resolvedLogDir = payload.logDir || payload.log_dir || '~/.pockethid';
      const resolvedLogPath = payload.logPath || payload.log_path || '~/.pockethid/desktop.log';
      cachedLogDir = resolvedLogDir;
      cachedLogPath = resolvedLogPath;
      const normalized: ServiceBootstrap = {
        port: typeof payload.port === 'number' && payload.port > 0 ? payload.port : null,
        token: typeof payload.token === 'string' ? payload.token : '',
        version: typeof payload.version === 'string' && payload.version ? payload.version : DEFAULT_VERSION,
        error: payload.error ? String(payload.error) : null,
        log_dir: resolvedLogDir,
        log_path: resolvedLogPath,
        startup_enabled: payload.startup_enabled,
      };
      lastBootstrap = normalized;

      if (normalized.port !== null && normalized.token) {
        return normalized;
      }
      if (normalized.error) {
        return normalized;
      }
    } catch (err) {
      return {
        port: null,
        token: '',
        version: DEFAULT_VERSION,
        error: err instanceof Error ? err.message : 'Không thể đọc cấu hình khởi động từ vỏ ứng dụng.',
        log_dir: lastBootstrap?.log_dir ?? '~/.pockethid',
        log_path: lastBootstrap?.log_path ?? '~/.pockethid/desktop.log',
      };
    }

    await sleep(BOOTSTRAP_POLL_INTERVAL_MS);
  }

  return {
    port: null,
    token: '',
    version: lastBootstrap?.version ?? DEFAULT_VERSION,
    error: 'Dịch vụ xử lý không khởi động trong 30 giây. Kiểm tra nhật ký để xem chi tiết.',
    log_dir: lastBootstrap?.log_dir ?? '~/.pockethid',
    log_path: lastBootstrap?.log_path ?? '~/.pockethid/desktop.log',
  };
}

export async function openLogDirViaHost(): Promise<boolean> {
  if (!isTauriRuntime()) {
    return false;
  }
  try {
    await invokeTauri('open_path', { path: cachedLogDir || '~/.pockethid' });
    return true;
  } catch {
    return false;
  }
}

export async function openLogFileViaHost(): Promise<boolean> {
  if (!isTauriRuntime()) {
    return false;
  }
  try {
    await invokeTauri('open_path', { path: cachedLogPath || '~/.pockethid/desktop.log' });
    return true;
  } catch {
    return false;
  }
}

export async function showHubWindow(): Promise<void> {
  if (!isTauriRuntime()) {
    return;
  }
  try {
    await invokeTauri('show_hub');
  } catch {
    const { getCurrentWindow } = await import('@tauri-apps/api/window');
    await getCurrentWindow().show();
  }
}

export async function hideHubWindow(): Promise<void> {
  if (!isTauriRuntime()) {
    return;
  }
  try {
    await invokeTauri('hide_hub');
  } catch {
    try {
      const { getCurrentWindow } = await import('@tauri-apps/api/window');
      await getCurrentWindow().hide();
    } catch {
      // Ignore if window handle unavailable
    }
  }
}

export type PillDockMode = 'bottom_right' | 'taskbar_left';

export async function getPillDock(): Promise<PillDockMode> {
  if (!isTauriRuntime()) {
    return 'bottom_right';
  }
  try {
    const mode = await invokeTauri<string>('get_pill_dock');
    return mode === 'taskbar_left' ? 'taskbar_left' : 'bottom_right';
  } catch {
    return 'bottom_right';
  }
}

export async function setPillDock(mode: PillDockMode): Promise<PillDockMode> {
  if (!isTauriRuntime()) {
    return mode;
  }
  try {
    const next = await invokeTauri<string>('set_pill_dock', { mode });
    return next === 'taskbar_left' ? 'taskbar_left' : 'bottom_right';
  } catch {
    return mode;
  }
}

export function onPillDockChanged(
  callback: (mode: PillDockMode) => void,
): () => void {
  if (!isTauriRuntime()) {
    return () => undefined;
  }
  let unlisten: (() => void) | undefined;
  let disposed = false;
  void import('@tauri-apps/api/event')
    .then(({ listen }) =>
      listen<string>('pill-dock-changed', (event) => {
        const next: PillDockMode =
          event.payload === 'taskbar_left' ? 'taskbar_left' : 'bottom_right';
        callback(next);
      }),
    )
    .then((fn) => {
      if (disposed) {
        fn();
      } else {
        unlisten = fn;
      }
    })
    .catch(() => undefined);

  return () => {
    disposed = true;
    unlisten?.();
  };
}

export async function hidePillWindow(): Promise<void> {
  if (!isTauriRuntime()) {
    return;
  }
  try {
    await invokeTauri('hide_pill');
  } catch {
    try {
      const { getCurrentWindow } = await import('@tauri-apps/api/window');
      await getCurrentWindow().hide();
    } catch {
      // Ignore if window handle unavailable
    }
  }
}

export async function startWindowDrag(): Promise<void> {
  if (!isTauriRuntime()) {
    return;
  }
  try {
    const { getCurrentWindow } = await import('@tauri-apps/api/window');
    await getCurrentWindow().startDragging();
  } catch {
    // Drag region attribute handles native fallback
  }
}

export async function copyToClipboard(text: string): Promise<boolean> {
  if (!text) return false;
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fall through to execCommand fallback
  }
  try {
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.className = 'fixed opacity-0 pointer-events-none';
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(area);
    return ok;
  } catch {
    return false;
  }
}
