import { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeftRight,
  Bluetooth,
  Check,
  Copy,
  GripVertical,
  Loader2,
  Mic,
  Minus,
  Monitor,
  PhoneOff,
  Pin,
  PinOff,
  Settings,
  Square,
  VolumeX,
  Wifi,
  X,
  Zap,
} from 'lucide-react';
import { PocketHidApiClient } from '../lib/api';
import { extractAudioLevel, formatTimer } from '../lib/format';
import {
  copyToClipboard,
  getPillDock,
  hidePillWindow,
  onPillDockChanged,
  setPillDock,
  showHubWindow,
  startWindowDrag,
  waitForServiceBootstrap,
  type PillDockMode,
} from '../lib/host';
import { subscribeToServiceEvents } from '../lib/sse';
import type {
  ControllerSseEvent,
  DesktopStatus,
  ServiceBootstrap,
} from '../types/api';

const INITIAL_STATUS: DesktopStatus = {
  state: 'idle',
  language: 'vi',
  backend: 'faster_whisper',
  hotkey: 'ctrl+alt+space',
  agent_hotkey: 'ctrl+alt+a',
  agent_ai_fallback: true,
  capture_mode: 'dictation',
  pending_confirm_label: '',
  last_transcript: '',
  version: '3.0.0',
  phone_connected: false,
  phone_device: '',
  phone_transport: '',
  bluetooth_bridge_running: true,
  mic_source: 'auto',
  active_source: 'pc',
  active_capture_source: '',
  whisper_model: '',
  whisper_initial_prompt: '',
  audio_input_device: '',
  append_trailing_space: true,
  inline_voice_punctuation: true,
  tiny_ai_mode: 'off',
  tiny_ai_model: '',
  tiny_ai_loaded: false,
  stt_loaded: false,
  glossary_enabled: true,
  domain_context_enabled: true,
  glossary_updated_at: 0,
  live_type_enabled: false,
  live_type_allow_unverified_apps: false,
};

const METER_FACTORS = [0.45, 0.85, 1.0, 0.72, 0.5];

export function PillApp() {
  const [bootstrap, setBootstrap] = useState<ServiceBootstrap | null>(null);
  const [status, setStatus] = useState<DesktopStatus>(INITIAL_STATUS);
  const [audioLevel, setAudioLevel] = useState(0);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [micBusyFallback, setMicBusyFallback] = useState(false);
  const [liveCaption, setLiveCaption] = useState('');
  const [dockMode, setDockMode] = useState<PillDockMode>('bottom_right');
  const [copiedLast, setCopiedLast] = useState(false);

  const micBusyTimerRef = useRef<number | null>(null);
  const copyTimerRef = useRef<number | null>(null);

  const copyableText = (
    status.pill_detached && status.detached_buffer?.trim()
      ? status.detached_buffer
      : status.latest_transcript ?? ''
  ).trim();

  const handleCopyLastTranscript = () => {
    if (!copyableText) return;
    void copyToClipboard(copyableText).then((ok) => {
      if (!ok) return;
      setCopiedLast(true);
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
      copyTimerRef.current = window.setTimeout(() => {
        setCopiedLast(false);
        copyTimerRef.current = null;
      }, 1500);
    });
  };

  const handleToggleDetach = () => {
    if (!api) return;
    const next = !status.pill_detached;
    setStatus((prev) => ({ ...prev, pill_detached: next }));
    void api
      .toggleDetachPill(next)
      .then((res) => {
        setStatus((prev) => ({
          ...prev,
          pill_detached: res.pill_detached,
          detached_count: res.detached_count,
          detached_buffer: res.detached_buffer,
        }));
      })
      .catch(() => {});
  };

  useEffect(() => {
    let active = true;
    void getPillDock().then((mode) => {
      if (active) setDockMode(mode);
    });
    const unsubscribe = onPillDockChanged((mode) => {
      if (active) setDockMode(mode);
    });
    return () => {
      active = false;
      unsubscribe();
    };
  }, []);

  const handleToggleDock = () => {
    const next: PillDockMode = dockMode === 'taskbar_left' ? 'bottom_right' : 'taskbar_left';
    setDockMode(next);
    void setPillDock(next).then((applied) => setDockMode(applied));
  };

  useEffect(() => {
    document.documentElement.classList.add('pill-mode');
    document.body.classList.add('pill-mode');
    return () => {
      document.documentElement.classList.remove('pill-mode');
      document.body.classList.remove('pill-mode');
    };
  }, []);

  useEffect(() => {
    let active = true;
    void waitForServiceBootstrap().then((result) => {
      if (active) setBootstrap(result);
    });
    return () => {
      active = false;
    };
  }, []);

  const api = useMemo(() => {
    if (!bootstrap?.port || !bootstrap.token) return null;
    return new PocketHidApiClient(bootstrap.port, bootstrap.token);
  }, [bootstrap?.port, bootstrap?.token]);

  useEffect(() => {
    if (!api) return;
    let active = true;
    void api
      .getState()
      .then((snap) => {
        if (active && snap.status) {
          setStatus(snap.status);
        }
      })
      .catch(() => {});

    const unsubscribe = subscribeToServiceEvents({
      baseUrl: api.baseUrl,
      token: api.token,
      initialSeq: 0,
      onMessage: (msg) => {
        if (msg.event === 'audio_level') {
          setAudioLevel(extractAudioLevel(msg.data));
          return;
        }
        if (msg.event === 'controller_event' && msg.data && typeof msg.data === 'object') {
          const ev = msg.data as Partial<ControllerSseEvent>;
          if (ev.message && ev.message.toLowerCase().includes('bận cuộc gọi')) {
            setMicBusyFallback(true);
            if (micBusyTimerRef.current !== null) {
              window.clearTimeout(micBusyTimerRef.current);
            }
            micBusyTimerRef.current = window.setTimeout(() => {
              setMicBusyFallback(false);
              micBusyTimerRef.current = null;
            }, 6000);
          }
          if (ev.state && ev.state !== 'recording') {
            setLiveCaption('');
          } else if (typeof ev.live_caption === 'string' && ev.live_caption.trim()) {
            setLiveCaption(ev.live_caption.trim());
          }
          setStatus((prev) => ({
            ...prev,
            state: ev.state ?? prev.state,
            active_source: ev.active_source ?? prev.active_source,
            phone_connected:
              ev.phone_connected !== undefined ? ev.phone_connected : prev.phone_connected,
            phone_device: ev.phone_device !== undefined ? ev.phone_device : prev.phone_device,
            phone_transport:
              ev.phone_transport !== undefined ? ev.phone_transport : prev.phone_transport,
            capture_mode: ev.capture_mode ?? prev.capture_mode,
            pending_confirm_label:
              ev.pending_confirm_label !== undefined
                ? ev.pending_confirm_label
                : prev.pending_confirm_label,
            pending_confirm_id:
              ev.pending_confirm_id !== undefined
                ? ev.pending_confirm_id
                : prev.pending_confirm_id,
            pending_confirm_source:
              ev.pending_confirm_source !== undefined
                ? ev.pending_confirm_source
                : prev.pending_confirm_source,
            audio_ducked:
              ev.audio_ducked !== undefined ? ev.audio_ducked : prev.audio_ducked,
            last_transcript:
              ev.last_transcript !== undefined ? ev.last_transcript : prev.last_transcript,
            latest_transcript:
              ev.latest_transcript !== undefined ? ev.latest_transcript : prev.latest_transcript,
          }));
        } else if (msg.event === 'status_snapshot' && msg.data && typeof msg.data === 'object') {
          const payload = msg.data as Record<string, unknown>;
          const maybeStatus = (
            payload.status && typeof payload.status === 'object' ? payload.status : payload
          ) as Partial<DesktopStatus>;
          setStatus((prev) => ({ ...prev, ...maybeStatus }));
        }
      },
    });

    return () => {
      active = false;
      unsubscribe();
      if (micBusyTimerRef.current !== null) {
        window.clearTimeout(micBusyTimerRef.current);
      }
    };
  }, [api]);

  useEffect(() => {
    if (status.state !== 'recording') {
      setElapsedSeconds(0);
      setAudioLevel(0);
      setLiveCaption('');
      return;
    }
    setElapsedSeconds(0);
    const id = window.setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(id);
  }, [status.state]);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (import.meta.env.PROD) {
        const key = event.key.toLowerCase();
        if (event.key === 'F5' || ((event.ctrlKey || event.metaKey) && key === 'r')) {
          event.preventDefault();
          return;
        }
      }
      if (event.key === 'Escape') {
        if (status.state === 'recording' && api) {
          void api.cancelRecording();
        } else {
          void hidePillWindow();
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [api, status.state]);

  const isRecording = status.state === 'recording';
  const isTranscribing = status.state === 'transcribing';
  const isAgentRecording = isRecording && status.capture_mode === 'agent';
  const hasPendingConfirm = Boolean(status.pending_confirm_label);
  const usingPhone = status.active_source === 'phone' && status.phone_connected && !micBusyFallback;

  const sourceChipLabel = micBusyFallback
    ? '→PC'
    : usingPhone
      ? status.phone_transport === 'bluetooth'
        ? 'ĐT BT'
        : 'ĐT LAN'
      : 'Mic PC';

  return (
    <div className="w-screen h-screen overflow-hidden flex items-center justify-center bg-transparent">
      <div
        role="toolbar"
        aria-label="Thanh điều khiển nhanh PocketHID"
        className="w-full h-full bg-slate-900 text-slate-100 border border-slate-700 rounded-lg px-1.5 flex items-center gap-1 overflow-hidden shadow-sm"
      >
        <div
          data-tauri-drag-region
          onMouseDown={(e) => {
            if (e.button === 0) void startWindowDrag();
          }}
          title="Kéo thanh điều khiển"
          aria-label="Vùng kéo thanh nổi"
          className="h-8 w-5 shrink-0 flex items-center justify-center text-slate-400 hover:text-slate-100 cursor-move rounded"
        >
          <GripVertical className="w-3.5 h-3.5 pointer-events-none" aria-hidden="true" />
        </div>

        {hasPendingConfirm ? (
          <>
            <div
              className="flex-1 min-w-0 flex items-center gap-1.5 px-2 h-8 rounded-md bg-amber-950/60 border border-amber-500/60"
              title={status.pending_confirm_label}
            >
              <AlertTriangle
                className="w-3.5 h-3.5 text-amber-400 shrink-0"
                aria-hidden="true"
              />
              <span className="text-xs font-medium text-amber-200 truncate">
                {status.pending_confirm_label}
              </span>
            </div>
            <button
              type="button"
              disabled={!api || !status.pending_confirm_id || !status.pending_confirm_source}
              onClick={() => {
                if (!status.pending_confirm_id || !status.pending_confirm_source) return;
                void api?.confirmAgent(
                  status.pending_confirm_id,
                  status.pending_confirm_source,
                );
              }}
              className="h-8 px-2 rounded-md bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-semibold inline-flex items-center gap-1 shrink-0 transition focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              <Check className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Xác nhận</span>
            </button>
            <button
              type="button"
              aria-label="Bỏ qua thao tác"
              title="Bỏ qua"
              disabled={!api}
              onClick={() => void api?.dismissAgent()}
              className="w-8 h-8 rounded-md border border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-200 inline-flex items-center justify-center shrink-0 transition focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              <X className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </>
        ) : (
          <>
            <button
              type="button"
              disabled={!api}
              title={
                micBusyFallback
                  ? 'Mic ĐT đang bận cuộc gọi — tự chuyển sang Mic PC'
                  : 'Đổi nhanh nguồn micro'
              }
              aria-label={`Nguồn micro hiện tại: ${sourceChipLabel}. Nhấn để đổi`}
              onClick={() => void api?.switchSource()}
              className={`h-8 px-2 rounded-md border text-xs font-semibold inline-flex items-center gap-1 shrink-0 whitespace-nowrap transition focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-60 ${
                micBusyFallback
                  ? 'bg-amber-500/20 border-amber-500/60 text-amber-300'
                  : usingPhone
                    ? status.phone_transport === 'bluetooth'
                      ? 'bg-emerald-500/15 border-emerald-500/50 text-emerald-300 hover:bg-emerald-500/25'
                      : 'bg-blue-500/20 border-blue-500/50 text-blue-200 hover:bg-blue-500/30'
                    : 'bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700'
              }`}
            >
              {micBusyFallback ? (
                <PhoneOff className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              ) : usingPhone ? (
                status.phone_transport === 'bluetooth' ? (
                  <Bluetooth className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                ) : (
                  <Wifi className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                )
              ) : (
                <Monitor className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              )}
              <span>{sourceChipLabel}</span>
            </button>

            <button
              type="button"
              disabled={!api || isTranscribing || isAgentRecording}
              onClick={() => void api?.toggleRecord()}
              aria-label={isRecording ? 'Dừng ghi âm' : 'Bắt đầu ghi âm'}
              title={isRecording && !isAgentRecording && liveCaption ? liveCaption : undefined}
              className={`flex-1 min-w-0 h-8 px-2.5 rounded-md text-xs font-semibold inline-flex items-center justify-center gap-1.5 whitespace-nowrap transition focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-60 ${
                isRecording && !isAgentRecording
                  ? 'bg-red-600 hover:bg-red-700 text-white'
                  : isTranscribing
                    ? 'bg-slate-800 text-slate-300 border border-slate-700'
                    : 'bg-blue-600 hover:bg-blue-700 text-white'
              }`}
            >
              {isTranscribing ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" aria-hidden="true" />
                  <span>Xử lý…</span>
                </>
              ) : isAgentRecording ? (
                <>
                  <Zap className="w-3.5 h-3.5 text-amber-400 shrink-0" aria-hidden="true" />
                  <span className="truncate text-amber-200 font-medium">
                    {liveCaption || 'Đang nghe lệnh…'}
                  </span>
                </>
              ) : isRecording && !isAgentRecording ? (
                <>
                  <Square className="w-3 h-3 shrink-0" aria-hidden="true" />
                  <span className="tabular-nums shrink-0">{formatTimer(elapsedSeconds)}</span>
                  {liveCaption ? (
                    <span
                      className="min-w-0 flex-1 text-left font-medium text-white/95 truncate"
                      dir="auto"
                    >
                      {liveCaption.length > 42 ? `…${liveCaption.slice(-41)}` : liveCaption}
                    </span>
                  ) : (
                    <span
                      aria-hidden="true"
                      className="flex items-end gap-0.5 h-3.5 ml-0.5 shrink-0"
                    >
                      {METER_FACTORS.map((factor, i) => {
                        const scale = Math.max(0.2, Math.min(1, audioLevel * factor * 1.4));
                        return (
                          <span
                            key={i}
                            className="w-0.5 h-full rounded-full bg-white pill-bar-meter"
                            style={{ transform: `scaleY(${scale})` }}
                          />
                        );
                      })}
                    </span>
                  )}
                </>
              ) : (
                <>
                  <Mic className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span>Ghi âm</span>
                </>
              )}
            </button>

            {status.audio_ducked && (
              <span
                role="status"
                aria-label="Đang tạm tắt loa máy tính khi ghi âm"
                title="Đang tạm tắt / giảm âm lượng loa PC khi ghi âm"
                className="w-6 h-8 rounded-md bg-amber-950/70 border border-amber-500/50 text-amber-300 inline-flex items-center justify-center shrink-0"
              >
                <VolumeX className="w-3.5 h-3.5" aria-hidden="true" />
              </span>
            )}

            <button
              type="button"
              disabled={!api || isTranscribing || (isRecording && !isAgentRecording)}
              onClick={() => void api?.toggleAgent()}
              aria-label={isAgentRecording ? 'Dừng ghi lệnh AI Agent' : 'Ghi lệnh AI Agent'}
              title={isAgentRecording ? 'Dừng Agent' : 'Ghi lệnh Agent'}
              className={`w-8 h-8 rounded-md border inline-flex items-center justify-center shrink-0 transition focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-60 ${
                isAgentRecording
                  ? 'bg-red-600 hover:bg-red-700 border-red-500 text-white'
                  : 'bg-slate-800 hover:bg-slate-700 border-slate-700 text-amber-400'
              }`}
            >
              {isAgentRecording ? (
                <Square className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <Zap className="w-3.5 h-3.5" aria-hidden="true" />
              )}
            </button>

            {isRecording && (
              <button
                type="button"
                disabled={!api}
                onClick={() => void api?.cancelRecording()}
                aria-label="Huỷ ghi âm"
                title="Huỷ (Esc)"
                className="w-8 h-8 rounded-md border border-slate-700 bg-slate-800 hover:bg-red-900/60 hover:border-red-500/60 text-slate-200 inline-flex items-center justify-center shrink-0 transition focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                <X className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            )}
          </>
        )}

        <button
          type="button"
          disabled={!api}
          onClick={handleToggleDetach}
          aria-pressed={Boolean(status.pill_detached)}
          aria-label={
            status.pill_detached
              ? 'Đang bật chế độ Chuyển tab (không gõ vào ô nhập) — nhấn để gắn lại'
              : 'Bật chế độ Chuyển tab để giữ chữ trên Pill thay vì gõ vào ô nhập'
          }
          title={
            status.pill_detached
              ? `Đang Chuyển tab (${status.detached_count ?? 0} đoạn) — không gõ vào ô mới`
              : 'Chuyển tab (giữ chữ trên Pill, không Live-Type vào ô nhập)'
          }
          className={`w-8 h-8 rounded-md border inline-flex items-center justify-center shrink-0 transition focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-40 ${
            status.pill_detached
              ? 'border-amber-500/70 bg-amber-950/70 text-amber-300 hover:bg-amber-900/70'
              : 'border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-300'
          }`}
        >
          <ArrowLeftRight className="w-3.5 h-3.5" aria-hidden="true" />
        </button>

        <button
          type="button"
          disabled={!copyableText}
          onClick={handleCopyLastTranscript}
          aria-label="Sao chép đoạn hội thoại gần nhất"
          title={
            copiedLast
              ? 'Đã sao chép!'
              : copyableText
                ? status.pill_detached && status.detached_buffer?.trim()
                  ? `Copy tất cả (${status.detached_count ?? 0} đoạn): ${copyableText.slice(0, 60)}`
                  : `Sao chép gần nhất: ${copyableText.slice(0, 60)}`
                : 'Chưa có nội dung để sao chép'
          }
          className={`w-8 h-8 rounded-md border inline-flex items-center justify-center shrink-0 transition focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-40 ${
            copiedLast
              ? 'border-emerald-500/70 bg-emerald-950/70 text-emerald-300'
              : 'border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-200'
          }`}
        >
          {copiedLast ? (
            <Check className="w-3.5 h-3.5" aria-hidden="true" />
          ) : (
            <Copy className="w-3.5 h-3.5" aria-hidden="true" />
          )}
        </button>

        <button
          type="button"
          onClick={handleToggleDock}
          aria-label={
            dockMode === 'taskbar_left'
              ? 'Bỏ ghim thanh nổi khỏi góc trái Taskbar'
              : 'Ghim thanh nổi vào góc trái Taskbar'
          }
          title={
            dockMode === 'taskbar_left'
              ? 'Đang ghim góc trái Taskbar — bấm để về góc phải nổi'
              : 'Ghim góc trái Taskbar (vùng Widgets)'
          }
          className={`w-8 h-8 rounded-md border inline-flex items-center justify-center shrink-0 transition focus:outline-none focus:ring-2 focus:ring-blue-500 ${
            dockMode === 'taskbar_left'
              ? 'border-cyan-500/70 bg-cyan-950/70 text-cyan-300 hover:bg-cyan-900/70'
              : 'border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-300'
          }`}
        >
          {dockMode === 'taskbar_left' ? (
            <PinOff className="w-3.5 h-3.5" aria-hidden="true" />
          ) : (
            <Pin className="w-3.5 h-3.5" aria-hidden="true" />
          )}
        </button>

        <button
          type="button"
          onClick={() => void showHubWindow()}
          aria-label="Mở trung tâm điều khiển PocketHID"
          title="Mở bảng điều khiển"
          className="w-8 h-8 rounded-md border border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-200 inline-flex items-center justify-center shrink-0 transition focus:outline-none focus:ring-2 focus:ring-blue-500"
        >
          <Settings className="w-3.5 h-3.5" aria-hidden="true" />
        </button>

        <button
          type="button"
          onClick={() => void hidePillWindow()}
          aria-label="Ẩn thanh nổi"
          title="Ẩn thanh nổi"
          className="w-8 h-8 rounded-md border border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-300 inline-flex items-center justify-center shrink-0 transition focus:outline-none focus:ring-2 focus:ring-blue-500"
        >
          <Minus className="w-3.5 h-3.5" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
