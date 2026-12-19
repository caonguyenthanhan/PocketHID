/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_SERVICE_PORT?: string;
  readonly VITE_SERVICE_TOKEN?: string;
  readonly VITE_SERVICE_VERSION?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

interface Window {
  __POCKETHID_BOOTSTRAP__?: {
    port: number | null;
    token: string;
    version?: string;
    error?: string | null;
    log_dir?: string;
    log_path?: string;
    startup_enabled?: boolean;
  };
  __TAURI_INTERNALS__?: unknown;
}
