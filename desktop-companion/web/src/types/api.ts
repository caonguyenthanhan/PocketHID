export type AppStateValue = 'idle' | 'recording' | 'transcribing' | 'error';
export type CaptureMode = 'dictation' | 'agent';
export type MicSource = 'auto' | 'phone' | 'pc';
export type LanguageCode = 'vi' | 'en' | 'auto';
export type TinyAiMode = 'off' | 'patch' | 'format' | 'polish';
export type AudioDuckMode = 'keep' | 'duck' | 'mute';
export type PairingMode = 'android' | 'iphone';
export type PhoneTransport = 'bluetooth' | 'lan' | '';

export interface ServiceBootstrap {
  port: number | null;
  token: string;
  version: string;
  error: string | null;
  log_dir: string;
  log_path: string;
  startup_enabled?: boolean;
}

export interface DesktopStatus {
  state: AppStateValue;
  language: LanguageCode;
  backend: string;
  hotkey: string;
  agent_hotkey: string;
  agent_ai_fallback: boolean;
  capture_mode: CaptureMode;
  pending_confirm_label: string;
  pending_confirm_id?: string;
  pending_confirm_source?: string;
  last_transcript: string;
  version: string;
  phone_connected: boolean;
  phone_device: string;
  phone_transport: PhoneTransport;
  bluetooth_bridge_running: boolean;
  mic_source: MicSource;
  active_source: 'phone' | 'pc';
  active_capture_source: string;
  whisper_model: string;
  whisper_initial_prompt: string;
  audio_input_device: string;
  append_trailing_space: boolean;
  inline_voice_punctuation: boolean;
  tiny_ai_mode: TinyAiMode;
  tiny_ai_model: string;
  tiny_ai_loaded: boolean;
  stt_loaded: boolean;
  glossary_enabled: boolean;
  domain_context_enabled: boolean;
  glossary_updated_at: number;
  live_type_enabled: boolean;
  live_type_allow_unverified_apps?: boolean;
  stt_backend?: string;
  streaming_vad_enabled?: boolean;
  streaming_pause_ms?: number;
  streaming_preview_interval_ms?: number;
  pill_detached?: boolean;
  detached_count?: number;
  detached_buffer?: string;
  startup_enabled?: boolean;
  message?: string;
  error?: string;
  live_caption?: string;
  audio_ducked?: boolean;
  latest_transcript?: string;
}

export interface DesktopConfigPayload {
  mic_source: MicSource;
  language: LanguageCode;
  live_type_enabled: boolean;
  live_type_allow_unverified_apps?: boolean;
  stt_backend?: string;
  streaming_vad_enabled?: boolean;
  streaming_pause_ms?: number;
  streaming_preview_interval_ms?: number;
  inline_voice_punctuation: boolean;
  append_trailing_space: boolean;
  whisper_model: string;
  audio_input_device: string;
  whisper_initial_prompt: string;
  tiny_ai_mode: TinyAiMode;
  tiny_ai_model: string;
  agent_ai_fallback: boolean;
  audio_duck_mode?: AudioDuckMode;
  audio_duck_exclude_headphones?: boolean;
  eval_logging_enabled?: boolean;
  startup_enabled?: boolean;
  hotkey?: string;
  agent_hotkey?: string;
  lan_enabled?: boolean;
  lan_port?: number;
  lan_token?: string;
  glossary_enabled?: boolean;
  domain_context_enabled?: boolean;
}

export interface LanInfo {
  running?: boolean;
  lan_running?: boolean;
  enabled?: boolean;
  ip?: string;
  lan_ip?: string;
  port?: number;
  lan_port?: number;
  token?: string;
  lan_token?: string;
}

export interface PairingPayload {
  mode: PairingMode;
  pc_name: string;
  bt_mac: string;
  lan_ip: string;
  lan_port: number;
  lan_running: boolean;
  lan_token: string;
  uri: string;
  qr_png_base64: string;
  hint: string;
}

export interface GlossaryPack {
  id: string;
  name: string;
  description?: string;
  enabled?: boolean;
  keywords: string[];
  aliases: Record<string, string>;
}

export interface GlossaryState {
  glossary_enabled: boolean;
  domain_context_enabled: boolean;
  enabled_glossary_packs?: string[];
  custom_glossary_packs?: GlossaryPack[];
  builtin_glossary_packs?: GlossaryPack[];
  user_keywords: string[];
  user_aliases: Record<string, string>;
  window_title: string;
  recent_sentences: string[];
  updated_at: number;
}

export interface TranscriptEntry {
  timestamp: number;
  source: string;
  text: string;
  window_title: string;
  char_count: number;
  unfocused_fallback: boolean;
}

export type EvalUserStatus = 'pending' | 'accepted' | 'edited' | 'rejected_undo';

export interface EvalShadowProposal {
  would_abstain?: boolean;
  candidate?: string;
  reason?: string;
  [key: string]: unknown;
}

export interface EvalTraceEntry {
  trace_id: string;
  timestamp: number;
  source: string;
  capture_mode: string;
  app_class: string;
  decision: string;
  stt_model?: string;
  stt_elapsed_ms?: number;
  stt_avg_logprob?: number | null;
  stt_hypotheses?: string[];
  raw_text: string;
  after_glossary: string;
  after_punctuation?: string;
  after_tiny_ai: string;
  tiny_ai_mode: string;
  tiny_ai_model?: string;
  tiny_ai_elapsed_ms?: number;
  tiny_ai_reject_reason?: string;
  final_text: string;
  shadow_proposal?: EvalShadowProposal | null;
  user_status: EvalUserStatus;
  user_edited?: string;
  feedback_reason?: string;
  user_feedback_ts?: number;
  ttcr_ms?: number;
  total_ms?: number;
}

export interface EvalTracesResponse {
  ok: boolean;
  enabled: boolean;
  items: EvalTraceEntry[];
}

export interface EvalFeedbackPayload {
  user_status: EvalUserStatus;
  user_edited?: string;
  feedback_reason?: string;
}

export interface UsageAggregate {
  active_seconds: number;
  active_minutes: number;
  connected_seconds: number;
  connected_minutes: number;
  recording_seconds_pc: number;
  recording_seconds_phone: number;
  recording_seconds_total: number;
  utterances_pc: number;
  utterances_phone: number;
  total_utterances: number;
  words_pc: number;
  words_phone: number;
  total_words: number;
  commands_count: number;
  ai_edits_count: number;
  estimated_minutes_saved: number;
}

export interface DailySeriesPoint {
  date: string;
  label: string;
  words: number;
  words_pc: number;
  words_phone: number;
  active_minutes: number;
  saved_minutes: number;
}

export interface LaptopTelemetry {
  app_ram_mb: number;
  sys_ram_used_gb: number;
  sys_ram_total_gb: number;
  sys_ram_used_pct: number;
  battery_pct: number;
  charging: boolean;
  has_battery: boolean;
  battery_drain_per_hr: number | null;
}

export interface PhoneTelemetry {
  connected: boolean;
  device_name: string;
  transport: PhoneTransport;
  battery_pct: number;
  charging: boolean;
  battery_temp_c: number | null;
  battery_drain_per_hr: number | null;
  app_ram_mb: number;
  sys_ram_used_gb: number;
  sys_ram_total_gb: number;
  sys_ram_used_pct: number;
  screen_locked: boolean;
  updated_at: number;
}

export interface UsageStatsSummary {
  today: UsageAggregate;
  last_7_days: UsageAggregate;
  all_time: UsageAggregate;
  daily_series: DailySeriesPoint[];
  laptop: LaptopTelemetry;
  phone: PhoneTelemetry;
}

export interface AvailableModels {
  whisper?: string[];
  stt?: string[];
  tiny_ai?: string[];
}

export interface FullStateSnapshot {
  status: DesktopStatus;
  config: DesktopConfigPayload;
  lan: LanInfo;
  pairing: PairingPayload;
  stats: UsageStatsSummary;
  glossary: GlossaryState;
  history: TranscriptEntry[];
  log_path: string;
  log_dir: string;
  audio_devices: string[];
  models?: AvailableModels | string[];
  startup_enabled?: boolean;
}

export interface ControllerSseEvent {
  state: AppStateValue;
  message?: string;
  last_transcript?: string;
  error?: string;
  active_source?: 'phone' | 'pc';
  phone_connected?: boolean;
  phone_device?: string;
  phone_transport?: PhoneTransport;
  capture_mode?: CaptureMode;
  pending_confirm_label?: string;
  pending_confirm_id?: string;
  pending_confirm_source?: string;
  live_caption?: string;
  audio_ducked?: boolean;
  latest_transcript?: string;
  mic_busy?: boolean;
}

export type SseEventName =
  | 'controller_event'
  | 'audio_level'
  | 'status_snapshot'
  | 'heartbeat';

export interface SseMessage {
  seq: number | null;
  event: SseEventName | string;
  data: unknown;
}
