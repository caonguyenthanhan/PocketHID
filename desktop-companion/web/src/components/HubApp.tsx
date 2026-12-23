import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bluetooth,
  BookOpen,
  Check,
  History,
  Link2,
  Loader2,
  Mic,
  MicOff,
  Settings,
  Smartphone,
  Square,
  Wifi,
  X,
  Zap,
} from 'lucide-react';
import { PocketHidApiClient } from '../lib/api';
import { formatTimer } from '../lib/format';
import {
  hideHubWindow,
  openLogDirViaHost,
  openLogFileViaHost,
  waitForServiceBootstrap,
} from '../lib/host';
import { subscribeToServiceEvents } from '../lib/sse';
import type {
  ControllerSseEvent,
  DesktopConfigPayload,
  DesktopStatus,
  EvalFeedbackPayload,
  EvalTraceEntry,
  FullStateSnapshot,
  GlossaryState,
  PairingMode,
  PairingPayload,
  ServiceBootstrap,
} from '../types/api';
import { ConnectTab } from './tabs/ConnectTab';
import { GlossaryTab } from './tabs/GlossaryTab';
import { HistoryTab } from './tabs/HistoryTab';
import { SystemTab } from './tabs/SystemTab';
import { VoiceAiTab } from './tabs/VoiceAiTab';
import { AppearanceMenu } from './ui/AppearanceMenu';
import { Badge } from './ui/Badge';
import { Button } from './ui/Button';
import { ErrorBanner } from './ui/ErrorBanner';
import { SkeletonHub } from './ui/SkeletonHub';

type TabId = 'connect' | 'voice' | 'glossary' | 'history' | 'system';

const TABS: Array<{ id: TabId; label: string; icon: typeof Link2 }> = [
  { id: 'connect', label: 'Kết nối', icon: Link2 },
  { id: 'voice', label: 'Giọng nói & AI', icon: Mic },
  { id: 'glossary', label: 'Từ điển', icon: BookOpen },
  { id: 'history', label: 'Lịch sử', icon: History },
  { id: 'system', label: 'Hệ thống', icon: Settings },
];

export function HubApp() {
  const [bootstrap, setBootstrap] = useState<ServiceBootstrap | null>(null);
  const [bootstrapping, setBootstrapping] = useState(true);
  const [stateData, setStateData] = useState<FullStateSnapshot | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [sseConnected, setSseConnected] = useState(false);

  const [activeTab, setActiveTab] = useState<TabId>('connect');
  const [pairingMode, setPairingMode] = useState<PairingMode>('android');
  const [pairingPayload, setPairingPayload] = useState<PairingPayload | null>(null);
  const [pairingLoading, setPairingLoading] = useState(false);
  const [pairingError, setPairingError] = useState<string | null>(null);

  const [notice, setNotice] = useState<{ tone: 'info' | 'warning' | 'error' | 'success'; text: string } | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  const [lanBusy, setLanBusy] = useState(false);
  const [rotatingToken, setRotatingToken] = useState(false);
  const [savingVoice, setSavingVoice] = useState(false);
  const [refreshingDevices, setRefreshingDevices] = useState(false);
  const [savingGlossary, setSavingGlossary] = useState(false);
  const [restoringGlossary, setRestoringGlossary] = useState(false);
  const [refreshingHistory, setRefreshingHistory] = useState(false);
  const [clearingHistory, setClearingHistory] = useState(false);
  const [evalTraces, setEvalTraces] = useState<EvalTraceEntry[]>([]);
  const [evalEnabled, setEvalEnabled] = useState(false);
  const [evalLoading, setEvalLoading] = useState(false);
  const [evalClearing, setEvalClearing] = useState(false);
  const [evalSavingToggle, setEvalSavingToggle] = useState(false);
  const [busyTraceId, setBusyTraceId] = useState<string | null>(null);
  const [addingKeyword, setAddingKeyword] = useState(false);
  const [unloadingAi, setUnloadingAi] = useState(false);
  const [exportingCsv, setExportingCsv] = useState(false);
  const [resettingStats, setResettingStats] = useState(false);
  const [updatingStartup, setUpdatingStartup] = useState(false);
  const [exportedCsvPath, setExportedCsvPath] = useState('');

  const noticeTimerRef = useRef<number | null>(null);
  const prevAppStateRef = useRef<string>('idle');
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const api = useMemo(() => {
    if (!bootstrap?.port || !bootstrap.token) return null;
    return new PocketHidApiClient(bootstrap.port, bootstrap.token);
  }, [bootstrap?.port, bootstrap?.token]);

  const showNotice = useCallback(
    (tone: 'info' | 'warning' | 'error' | 'success', text: string, durationMs = 4500) => {
      if (noticeTimerRef.current !== null) {
        window.clearTimeout(noticeTimerRef.current);
        noticeTimerRef.current = null;
      }
      setNotice({ tone, text });
      if (durationMs > 0) {
        noticeTimerRef.current = window.setTimeout(() => {
          setNotice(null);
          noticeTimerRef.current = null;
        }, durationMs);
      }
    },
    [],
  );

  const runBootstrap = useCallback(async () => {
    setBootstrapping(true);
    setLoadError(null);
    const result = await waitForServiceBootstrap();
    setBootstrap(result);
    setBootstrapping(false);
  }, []);

  useEffect(() => {
    void runBootstrap();
  }, [runBootstrap]);

  const loadFullState = useCallback(async () => {
    if (!api) return;
    setLoadError(null);
    try {
      const snap = await api.getState();
      setStateData(snap);
      setEvalEnabled(Boolean(snap.config.eval_logging_enabled));
      if (snap.pairing) {
        setPairingPayload(snap.pairing);
        setPairingMode(snap.pairing.mode || 'android');
      }
      prevAppStateRef.current = snap.status.state;
      void api
        .getEvalTraces(100)
        .then((res) => {
          setEvalEnabled(Boolean(res.enabled));
          setEvalTraces(res.items ?? []);
        })
        .catch(() => {});
    } catch (err) {
      setLoadError(
        err instanceof Error ? err.message : 'Không tải được trạng thái từ dịch vụ cục bộ.',
      );
    }
  }, [api]);

  useEffect(() => {
    if (api) {
      void loadFullState();
    }
  }, [api, loadFullState]);

  const fetchPairing = useCallback(
    async (mode: PairingMode) => {
      if (!api) return;
      setPairingLoading(true);
      setPairingError(null);
      try {
        const data = await api.getPairing(mode);
        setPairingPayload(data);
      } catch (err) {
        setPairingError(err instanceof Error ? err.message : 'Không tạo được mã QR.');
      } finally {
        setPairingLoading(false);
      }
    },
    [api],
  );

  const handleSelectPairingMode = useCallback(
    (mode: PairingMode) => {
      setPairingMode(mode);
      void fetchPairing(mode);
    },
    [fetchPairing],
  );

  const refreshHistoryAndStats = useCallback(async () => {
    if (!api) return;
    try {
      const [hist, stats, traces] = await Promise.all([
        api.getHistory(),
        api.getStats(),
        api.getEvalTraces(100),
      ]);
      setStateData((prev) =>
        prev
          ? {
              ...prev,
              history: hist.items ?? [],
              stats,
            }
          : prev,
      );
      setEvalEnabled(Boolean(traces.enabled));
      setEvalTraces(traces.items ?? []);
    } catch {
      // Non-blocking background sync
    }
  }, [api]);

  // Subscribe to SSE stream
  useEffect(() => {
    if (!api) return;
    const unsubscribe = subscribeToServiceEvents({
      baseUrl: api.baseUrl,
      token: api.token,
      initialSeq: 0,
      onConnectionChange: (connected) => setSseConnected(connected),
      onMessage: (msg) => {
        if (msg.event === 'controller_event' && msg.data && typeof msg.data === 'object') {
          const ev = msg.data as Partial<ControllerSseEvent>;
          const prevState = prevAppStateRef.current;
          if (ev.state) {
            prevAppStateRef.current = ev.state;
          }
          setStateData((prev) => {
            if (!prev) return prev;
            const nextStatus: DesktopStatus = {
              ...prev.status,
              state: ev.state ?? prev.status.state,
              active_source: ev.active_source ?? prev.status.active_source,
              phone_connected:
                ev.phone_connected !== undefined
                  ? ev.phone_connected
                  : prev.status.phone_connected,
              phone_device:
                ev.phone_device !== undefined ? ev.phone_device : prev.status.phone_device,
              phone_transport:
                ev.phone_transport !== undefined
                  ? ev.phone_transport
                  : prev.status.phone_transport,
              capture_mode: ev.capture_mode ?? prev.status.capture_mode,
              pending_confirm_label:
                ev.pending_confirm_label !== undefined
                  ? ev.pending_confirm_label
                  : prev.status.pending_confirm_label,
              pending_confirm_id:
                ev.pending_confirm_id !== undefined
                  ? ev.pending_confirm_id
                  : prev.status.pending_confirm_id,
              pending_confirm_source:
                ev.pending_confirm_source !== undefined
                  ? ev.pending_confirm_source
                  : prev.status.pending_confirm_source,
              last_transcript:
                ev.last_transcript !== undefined
                  ? ev.last_transcript
                  : prev.status.last_transcript,
              live_caption:
                ev.live_caption !== undefined ? ev.live_caption : prev.status.live_caption,
              error: ev.error ?? prev.status.error,
              message: ev.message ?? prev.status.message,
            };
            return { ...prev, status: nextStatus };
          });

          if (ev.error) {
            showNotice('error', ev.error, 6000);
          } else if (ev.message) {
            const isMicBusy = ev.message.toLowerCase().includes('bận cuộc gọi');
            showNotice(isMicBusy ? 'warning' : 'info', ev.message, isMicBusy ? 6000 : 3500);
          }

          if (
            (prevState === 'recording' || prevState === 'transcribing') &&
            ev.state === 'idle'
          ) {
            void refreshHistoryAndStats();
          }
        } else if (msg.event === 'status_snapshot' && msg.data && typeof msg.data === 'object') {
          const payload = msg.data as Record<string, unknown>;
          const maybeStatus = (
            payload.status && typeof payload.status === 'object' ? payload.status : payload
          ) as Partial<DesktopStatus>;
          setStateData((prev) =>
            prev ? { ...prev, status: { ...prev.status, ...maybeStatus } } : prev,
          );
        }
      },
    });

    return () => {
      unsubscribe();
    };
  }, [api, refreshHistoryAndStats, showNotice]);

  // Recording elapsed timer
  useEffect(() => {
    const isRecording = stateData?.status.state === 'recording';
    if (!isRecording) {
      setElapsedSeconds(0);
      return;
    }
    setElapsedSeconds(0);
    const id = window.setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(id);
  }, [stateData?.status.state]);

  // Refresh live telemetry every 15s when viewing System tab
  useEffect(() => {
    if (!api || activeTab !== 'system') return;
    const id = window.setInterval(() => {
      void api
        .getStats()
        .then((stats) => setStateData((prev) => (prev ? { ...prev, stats } : prev)))
        .catch(() => {});
    }, 15_000);
    return () => window.clearInterval(id);
  }, [api, activeTab]);

  // Keyboard shortcuts: Esc hides Hub (if no modal consumed it), block Ctrl+R / F5 in prod
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (import.meta.env.PROD) {
        const key = event.key.toLowerCase();
        if (event.key === 'F5' || ((event.ctrlKey || event.metaKey) && key === 'r')) {
          event.preventDefault();
          return;
        }
      }
      if (event.key === 'Escape' && !event.defaultPrevented) {
        void hideHubWindow();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  const handleOpenLogDir = useCallback(async () => {
    const openedByHost = await openLogDirViaHost();
    if (openedByHost || !api) return;
    try {
      await api.openLogDir();
    } catch (err) {
      showNotice(
        'error',
        err instanceof Error ? err.message : 'Không mở được thư mục nhật ký.',
      );
    }
  }, [api, showNotice]);

  const handleOpenLog = useCallback(async () => {
    const openedByHost = await openLogFileViaHost();
    if (openedByHost || !api) return;
    try {
      await api.openLog();
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không mở được tệp nhật ký.');
    }
  }, [api, showNotice]);

  const handleToggleLan = async (enabled: boolean) => {
    if (!api) return;
    setLanBusy(true);
    try {
      const res = await api.setLanEnabled(enabled);
      setStateData((prev) =>
        prev
          ? {
              ...prev,
              lan: {
                ...prev.lan,
                running: res.lan_running,
                lan_running: res.lan_running,
                enabled: res.lan_running,
                lan_ip: res.lan_ip,
                lan_port: res.lan_port,
              },
            }
          : prev,
      );
      await fetchPairing(pairingMode);
      showNotice('success', enabled ? 'Đã bật cầu Wi-Fi LAN.' : 'Đã tắt cầu Wi-Fi LAN.');
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không đổi được trạng thái LAN.');
    } finally {
      setLanBusy(false);
    }
  };

  const handleRotateToken = async () => {
    if (!api) return;
    setRotatingToken(true);
    try {
      const updated = await api.rotatePairingToken();
      setPairingPayload(updated);
      setStateData((prev) =>
        prev
          ? {
              ...prev,
              pairing: updated,
              lan: {
                ...prev.lan,
                lan_token: updated.lan_token,
                lan_ip: updated.lan_ip,
                lan_port: updated.lan_port,
                lan_running: updated.lan_running,
              },
            }
          : prev,
      );
      showNotice('success', 'Đã xoay mã QR và token LAN mới.');
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không xoay được token LAN.');
    } finally {
      setRotatingToken(false);
    }
  };

  const handleSaveVoiceSettings = async (partial: Partial<DesktopConfigPayload>) => {
    if (!api) return;
    setSavingVoice(true);
    try {
      const res = await api.updateSettings(partial);
      setStateData((prev) =>
        prev
          ? {
              ...prev,
              config: { ...prev.config, ...res.config },
              startup_enabled: res.startup_enabled,
              status: {
                ...prev.status,
                mic_source: res.config.mic_source ?? prev.status.mic_source,
                language: res.config.language ?? prev.status.language,
                tiny_ai_mode: res.config.tiny_ai_mode ?? prev.status.tiny_ai_mode,
              },
            }
          : prev,
      );
      showNotice('success', 'Đã lưu cài đặt giọng nói & AI.');
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không lưu được cài đặt.');
    } finally {
      setSavingVoice(false);
    }
  };

  const handleRefreshAudioDevices = async () => {
    if (!api) return;
    setRefreshingDevices(true);
    try {
      const res = await api.getAudioDevices();
      setStateData((prev) => (prev ? { ...prev, audio_devices: res.devices ?? [] } : prev));
      showNotice('info', 'Đã làm mới danh sách micro PC.');
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không tải được danh sách micro.');
    } finally {
      setRefreshingDevices(false);
    }
  };

  const handleSaveGlossary = async (payload: {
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
  }) => {
    if (!api) return;
    setSavingGlossary(true);
    try {
      const updated: GlossaryState = await api.saveGlossary(payload);
      setStateData((prev) => (prev ? { ...prev, glossary: updated } : prev));
      showNotice('success', 'Đã lưu từ điển và đồng bộ ĐT ↔ PC.');
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không lưu được từ điển.');
    } finally {
      setSavingGlossary(false);
    }
  };

  const handleRestoreGlossaryDefaults = async () => {
    if (!api) {
      return { user_keywords: [], user_aliases: {} };
    }
    setRestoringGlossary(true);
    try {
      const res = await api.restoreGlossaryDefaults();
      return {
        user_keywords: res.user_keywords ?? [],
        user_aliases: res.user_aliases ?? {},
      };
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không nạp được mặc định.');
      return {
        user_keywords: stateData?.glossary.user_keywords ?? [],
        user_aliases: stateData?.glossary.user_aliases ?? {},
      };
    } finally {
      setRestoringGlossary(false);
    }
  };

  const handleRefreshHistory = async () => {
    if (!api) return;
    setRefreshingHistory(true);
    try {
      const res = await api.getHistory();
      setStateData((prev) => (prev ? { ...prev, history: res.items ?? [] } : prev));
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không tải được lịch sử.');
    } finally {
      setRefreshingHistory(false);
    }
  };

  const handleClearHistory = async () => {
    if (!api) return;
    setClearingHistory(true);
    try {
      await api.clearHistory();
      setStateData((prev) => (prev ? { ...prev, history: [] } : prev));
      setEvalTraces([]);
      showNotice('success', 'Đã xoá lịch sử văn bản lưu cục bộ.');
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không xoá được lịch sử.');
    } finally {
      setClearingHistory(false);
    }
  };

  const handleRefreshEvalTraces = async () => {
    if (!api) return;
    setEvalLoading(true);
    try {
      const res = await api.getEvalTraces(100);
      setEvalEnabled(Boolean(res.enabled));
      setEvalTraces(res.items ?? []);
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không tải được log đối chiếu AI.');
    } finally {
      setEvalLoading(false);
    }
  };

  const handleToggleEvalEnabled = async (next: boolean) => {
    if (!api) return;
    setEvalSavingToggle(true);
    try {
      const res = await api.updateSettings({ eval_logging_enabled: next });
      const active = Boolean(res.config.eval_logging_enabled ?? next);
      setEvalEnabled(active);
      setStateData((prev) => (prev ? { ...prev, config: res.config } : prev));
      showNotice(
        'success',
        active
          ? 'Đã bật ghi đối chiếu AI cục bộ (tối đa 500 câu / 14 ngày).'
          : 'Đã tắt ghi đối chiếu AI cục bộ.',
      );
      await handleRefreshEvalTraces();
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không đổi được trạng thái ghi đối chiếu.');
    } finally {
      setEvalSavingToggle(false);
    }
  };

  const handleClearEvalTraces = async () => {
    if (!api) return;
    setEvalClearing(true);
    try {
      await api.clearEvalTraces();
      setEvalTraces([]);
      showNotice('success', 'Đã xoá toàn bộ log đối chiếu trước/sau AI.');
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không xoá được log đối chiếu.');
    } finally {
      setEvalClearing(false);
    }
  };

  const handleSubmitEvalFeedback = async (
    traceId: string,
    payload: EvalFeedbackPayload,
  ) => {
    if (!api) return;
    setBusyTraceId(traceId);
    try {
      await api.submitEvalFeedback(traceId, payload);
      setEvalTraces((prev) =>
        prev.map((item) =>
          item.trace_id === traceId
            ? {
                ...item,
                user_status: payload.user_status,
                user_edited: payload.user_status === 'edited' ? (payload.user_edited ?? '') : '',
                feedback_reason:
                  payload.user_status === 'rejected_undo' ? (payload.feedback_reason ?? '') : '',
              }
            : item,
        ),
      );
      const label =
        payload.user_status === 'accepted'
          ? 'Đã đánh dấu Đúng.'
          : payload.user_status === 'rejected_undo'
            ? 'Đã đánh dấu Sai nghĩa.'
            : 'Đã lưu bản sửa của bạn.';
      showNotice('success', label, 2500);
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không lưu được đánh giá.');
    } finally {
      setBusyTraceId(null);
    }
  };

  const handleQuickAddKeyword = async (keyword: string): Promise<boolean> => {
    if (!api || !stateData) return false;
    const clean = keyword.trim();
    if (!clean) return false;
    const current = stateData.glossary;
    const exists = current.user_keywords.some(
      (k) => k.trim().toLowerCase() === clean.toLowerCase(),
    );
    if (exists) {
      showNotice('info', `Từ khóa "${clean}" đã có trong Từ điển ngữ cảnh.`, 2500);
      return true;
    }
    setAddingKeyword(true);
    try {
      const updated = await api.saveGlossary({
        glossary_enabled: current.glossary_enabled,
        domain_context_enabled: current.domain_context_enabled,
        user_keywords: [...current.user_keywords, clean],
        user_aliases: current.user_aliases,
      });
      setStateData((prev) => (prev ? { ...prev, glossary: updated } : prev));
      showNotice('success', `Đã thêm từ khóa "${clean}" vào ngữ cảnh AI.`, 3000);
      return true;
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không thêm được từ khóa.');
      return false;
    } finally {
      setAddingKeyword(false);
    }
  };

  const handleUnloadAi = async () => {
    if (!api) return;
    setUnloadingAi(true);
    try {
      const res = await api.unloadAi();
      if (res.stats) {
        setStateData((prev) => (prev ? { ...prev, stats: res.stats! } : prev));
      } else {
        await refreshHistoryAndStats();
      }
      showNotice('success', 'Đã giải phóng RAM của Tiny AI và STT.');
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không giải phóng được RAM AI.');
    } finally {
      setUnloadingAi(false);
    }
  };

  const handleExportCsv = async () => {
    if (!api) return;
    setExportingCsv(true);
    try {
      const res = await api.exportStatsCsv();
      setExportedCsvPath(res.path || '');
      showNotice('success', 'Đã xuất báo cáo thống kê CSV.');
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không xuất được tệp CSV.');
    } finally {
      setExportingCsv(false);
    }
  };

  const handleResetStats = async () => {
    if (!api) return;
    setResettingStats(true);
    try {
      const res = await api.resetStats();
      setStateData((prev) => (prev ? { ...prev, stats: res.stats } : prev));
      setExportedCsvPath('');
      showNotice('success', 'Đã đặt lại toàn bộ thống kê sử dụng.');
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không đặt lại được thống kê.');
    } finally {
      setResettingStats(false);
    }
  };

  const handleToggleStartup = async (enabled: boolean) => {
    if (!api) return;
    setUpdatingStartup(true);
    try {
      const res = await api.updateSettings({ startup_enabled: enabled });
      setStateData((prev) =>
        prev
          ? {
              ...prev,
              startup_enabled: res.startup_enabled,
              config: { ...prev.config, startup_enabled: res.startup_enabled },
            }
          : prev,
      );
      showNotice(
        'success',
        enabled ? 'Đã bật khởi động cùng Windows.' : 'Đã tắt khởi động cùng Windows.',
      );
    } catch (err) {
      showNotice(
        'error',
        err instanceof Error ? err.message : 'Không cập nhật được khởi động cùng Windows.',
      );
    } finally {
      setUpdatingStartup(false);
    }
  };

  const handleQuickRecord = async () => {
    if (!api) return;
    try {
      await api.toggleRecord();
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không điều khiển được ghi âm.');
    }
  };

  const handleQuickAgent = async () => {
    if (!api) return;
    try {
      await api.toggleAgent();
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không điều khiển được Agent.');
    }
  };

  const handleConfirmPending = async () => {
    if (!api || !stateData?.status.pending_confirm_id || !stateData?.status.pending_confirm_source) return;
    try {
      await api.confirmAgent(
        stateData.status.pending_confirm_id,
        stateData.status.pending_confirm_source,
      );
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không xác nhận được thao tác.');
    }
  };

  const handleDismissPending = async () => {
    if (!api) return;
    try {
      await api.dismissAgent();
    } catch (err) {
      showNotice('error', err instanceof Error ? err.message : 'Không bỏ qua được thao tác.');
    }
  };

  if (bootstrapping || (api && !stateData && !loadError)) {
    return <SkeletonHub />;
  }

  if (bootstrap?.error || !api || loadError || !stateData) {
    return (
      <div className="min-h-screen flex flex-col bg-bg">
        <header className="bg-chrome border-b border-chrome-border shadow-sm h-16 flex items-center px-4 sm:px-6 lg:px-8">
          <div className="ins-content flex items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="w-8 h-8 bg-logo-bg text-logo-text border border-chrome-border rounded-md flex items-center justify-center shrink-0">
                <Mic className="w-4 h-4" aria-hidden="true" />
              </div>
              <span className="text-sm font-semibold text-chrome-text">PocketHID Desktop</span>
              <Badge tone="chrome">
                <span className="font-mono">v{bootstrap?.version || '3.0.0'}</span>
              </Badge>
            </div>
            <AppearanceMenu />
          </div>
        </header>
        <main className="flex-1 px-4 sm:px-6 lg:px-8 py-8">
          <div className="ins-content">
            <ErrorBanner
              title="Không thể khởi động dịch vụ xử lý"
              message={
                bootstrap?.error ||
                loadError ||
                'Dịch vụ xử lý nền chưa sẵn sàng.'
              }
              logPath={bootstrap?.log_path || stateData?.log_path}
              onOpenLogDir={() => void handleOpenLogDir()}
              onRetry={() => void (api ? loadFullState() : runBootstrap())}
            />
          </div>
        </main>
      </div>
    );
  }

  const { status } = stateData;
  const isRecording = status.state === 'recording';
  const isTranscribing = status.state === 'transcribing';
  const isAgentRecording = isRecording && status.capture_mode === 'agent';
  const startupEnabled = Boolean(
    stateData.startup_enabled ?? stateData.config.startup_enabled ?? status.startup_enabled ?? false,
  );
  const versionLabel = status.version || bootstrap?.version || '3.0.0';

  const handleTabKeyDown = (event: React.KeyboardEvent, idx: number) => {
    if (event.key === 'ArrowRight') {
      event.preventDefault();
      const nextIdx = (idx + 1) % TABS.length;
      setActiveTab(TABS[nextIdx].id);
      tabRefs.current[nextIdx]?.focus();
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault();
      const nextIdx = (idx - 1 + TABS.length) % TABS.length;
      setActiveTab(TABS[nextIdx].id);
      tabRefs.current[nextIdx]?.focus();
    } else if (event.key === 'Home') {
      event.preventDefault();
      setActiveTab(TABS[0].id);
      tabRefs.current[0]?.focus();
    } else if (event.key === 'End') {
      event.preventDefault();
      const lastIdx = TABS.length - 1;
      setActiveTab(TABS[lastIdx].id);
      tabRefs.current[lastIdx]?.focus();
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-bg">
      <header className="bg-chrome border-b border-chrome-border shadow-sm px-4 sm:px-6 lg:px-8 sticky top-0 z-30">
        <div className="ins-content h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 bg-logo-bg text-logo-text border border-chrome-border rounded-md flex items-center justify-center shrink-0">
              <Mic className="w-4 h-4" aria-hidden="true" />
            </div>
            <span className="text-sm font-semibold text-chrome-text whitespace-nowrap">
              PocketHID
            </span>
            <Badge tone="chrome">
              <span className="font-mono">v{versionLabel}</span>
            </Badge>
            <div className="hidden sm:flex items-center gap-2 ml-1">
              {status.phone_connected ? (
                <Badge
                  tone={status.phone_transport === 'bluetooth' ? 'success' : 'info'}
                  title={status.phone_device || undefined}
                >
                  {status.phone_transport === 'bluetooth' ? (
                    <Bluetooth className="w-3.5 h-3.5" aria-hidden="true" />
                  ) : (
                    <Wifi className="w-3.5 h-3.5" aria-hidden="true" />
                  )}
                  <span className="truncate">
                    {status.phone_transport === 'bluetooth' ? 'Bluetooth' : 'LAN'}
                  </span>
                </Badge>
              ) : (
                <Badge tone="chrome">
                  <Smartphone className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Chờ ĐT</span>
                </Badge>
              )}
              {!sseConnected && (
                <Badge tone="warning">
                  <MicOff className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Đang nối lại…</span>
                </Badge>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {isRecording && !isAgentRecording ? (
              <Button variant="destructive" onChrome onClick={() => void handleQuickRecord()}>
                <Square className="w-4 h-4" aria-hidden="true" />
                <span className="tabular-nums">Dừng {formatTimer(elapsedSeconds)}</span>
              </Button>
            ) : (
              <Button
                variant="primary"
                onChrome
                disabled={isTranscribing || isAgentRecording}
                onClick={() => void handleQuickRecord()}
              >
                {isTranscribing ? (
                  <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Mic className="w-4 h-4" aria-hidden="true" />
                )}
                <span>{isTranscribing ? 'Đang xử lý…' : 'Ghi âm'}</span>
              </Button>
            )}

            <Button
              variant={isAgentRecording ? 'destructive' : 'chrome'}
              onChrome
              disabled={isTranscribing || (isRecording && !isAgentRecording)}
              onClick={() => void handleQuickAgent()}
            >
              {isAgentRecording ? (
                <Square className="w-4 h-4" aria-hidden="true" />
              ) : (
                <Zap className="w-4 h-4" aria-hidden="true" />
              )}
              <span className="tabular-nums">
                {isAgentRecording ? `Dừng ${formatTimer(elapsedSeconds)}` : 'Agent'}
              </span>
            </Button>

            <AppearanceMenu />
          </div>
        </div>

        <nav
          aria-label="Điều hướng chính"
          className="ins-content flex items-center gap-1 overflow-x-auto border-t border-chrome-border py-1.5"
        >
          <div role="tablist" aria-label="Các mục cấu hình" className="flex items-center gap-1">
            {TABS.map((tab, idx) => {
              const Icon = tab.icon;
              const selected = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  ref={(el) => {
                    tabRefs.current[idx] = el;
                  }}
                  id={`tab-${tab.id}`}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  aria-controls={`panel-${tab.id}`}
                  tabIndex={selected ? 0 : -1}
                  onKeyDown={(e) => handleTabKeyDown(e, idx)}
                  onClick={() => setActiveTab(tab.id)}
                  className={`px-3 py-2 rounded-t-md border-b-2 text-sm whitespace-nowrap inline-flex items-center gap-2 transition focus:outline-none focus:ring-2 focus:ring-chrome-focus ${
                    selected
                      ? 'bg-chrome-active text-chrome-active-text border-chrome-active-border font-semibold'
                      : 'text-chrome-muted hover:bg-chrome-hover hover:text-chrome-text border-transparent font-medium'
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </div>
        </nav>
      </header>

      <main className="flex-1 px-4 sm:px-6 lg:px-8 py-4">
        <div className="ins-content space-y-4">
          {status.pending_confirm_label && (
            <div
              role="alert"
              className="bg-warning-bg border border-warning-border rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-3"
            >
              <div className="flex items-center gap-2 min-w-0">
                <AlertTriangle
                  className="w-4 h-4 text-warning shrink-0"
                  aria-hidden="true"
                />
                <span className="text-sm font-medium text-warning truncate">
                  Xác nhận thao tác Agent: {status.pending_confirm_label}
                </span>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <Button variant="secondary" onClick={() => void handleDismissPending()}>
                  <X className="w-4 h-4" aria-hidden="true" />
                  <span>Bỏ qua</span>
                </Button>
                <Button variant="primary" onClick={() => void handleConfirmPending()}>
                  <Check className="w-4 h-4" aria-hidden="true" />
                  <span>Xác nhận</span>
                </Button>
              </div>
            </div>
          )}

          {notice && (
            <div
              role="status"
              className={`rounded-lg border px-4 py-2.5 flex items-center justify-between gap-3 text-sm ${
                notice.tone === 'error'
                  ? 'bg-danger-bg border-danger-border text-danger'
                  : notice.tone === 'warning'
                    ? 'bg-warning-bg border-warning-border text-warning'
                    : notice.tone === 'success'
                      ? 'bg-success-bg border-success-border text-success'
                      : 'bg-info-bg border-info-border text-info'
              }`}
            >
              <span className="min-w-0 break-words">{notice.text}</span>
              <button
                type="button"
                aria-label="Đóng thông báo"
                onClick={() => setNotice(null)}
                className="p-1 rounded hover:bg-surface/60 transition focus:outline-none focus:ring-2 focus:ring-focus shrink-0"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>
          )}

          <div
            id={`panel-${activeTab}`}
            role="tabpanel"
            aria-labelledby={`tab-${activeTab}`}
          >
            {activeTab === 'connect' && (
              <ConnectTab
                status={status}
                lan={stateData.lan}
                pairingMode={pairingMode}
                pairing={pairingPayload}
                pairingLoading={pairingLoading}
                pairingError={pairingError}
                lanBusy={lanBusy}
                rotating={rotatingToken}
                onSelectMode={handleSelectPairingMode}
                onRetryPairing={() => void fetchPairing(pairingMode)}
                onToggleLan={(enabled) => void handleToggleLan(enabled)}
                onRotateToken={handleRotateToken}
                onOpenVoiceTab={() => setActiveTab('voice')}
              />
            )}

            {activeTab === 'voice' && (
              <VoiceAiTab
                config={stateData.config}
                audioDevices={stateData.audio_devices}
                models={stateData.models}
                saving={savingVoice}
                refreshingDevices={refreshingDevices}
                onSave={handleSaveVoiceSettings}
                onRefreshDevices={handleRefreshAudioDevices}
              />
            )}

            {activeTab === 'glossary' && (
              <GlossaryTab
                glossary={stateData.glossary}
                saving={savingGlossary}
                restoring={restoringGlossary}
                onSave={handleSaveGlossary}
                onRestoreDefaults={handleRestoreGlossaryDefaults}
              />
            )}

            {activeTab === 'history' && (
              <HistoryTab
                items={stateData.history}
                refreshing={refreshingHistory}
                clearing={clearingHistory}
                onRefresh={handleRefreshHistory}
                onClear={handleClearHistory}
                evalTraces={evalTraces}
                evalEnabled={evalEnabled}
                evalLoading={evalLoading}
                evalClearing={evalClearing}
                evalSavingToggle={evalSavingToggle}
                busyTraceId={busyTraceId}
                glossary={stateData.glossary}
                addingKeyword={addingKeyword}
                onToggleEvalEnabled={handleToggleEvalEnabled}
                onRefreshEvalTraces={handleRefreshEvalTraces}
                onClearEvalTraces={handleClearEvalTraces}
                onSubmitEvalFeedback={handleSubmitEvalFeedback}
                onAddKeyword={handleQuickAddKeyword}
                onOpenGlossaryTab={() => setActiveTab('glossary')}
              />
            )}

            {activeTab === 'system' && (
              <SystemTab
                stats={stateData.stats}
                logPath={stateData.log_path || bootstrap?.log_path || '~/.pockethid/desktop.log'}
                startupEnabled={startupEnabled}
                unloadingAi={unloadingAi}
                exportingCsv={exportingCsv}
                resettingStats={resettingStats}
                updatingStartup={updatingStartup}
                exportedCsvPath={exportedCsvPath}
                onUnloadAi={handleUnloadAi}
                onExportCsv={handleExportCsv}
                onResetStats={handleResetStats}
                onToggleStartup={handleToggleStartup}
                onOpenLog={handleOpenLog}
                onOpenLogDir={handleOpenLogDir}
              />
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
