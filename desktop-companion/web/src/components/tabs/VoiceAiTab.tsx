import { useEffect, useState } from 'react';
import { AlertCircle, Check, Mic, Monitor, RefreshCw, RotateCcw, Save, Smartphone, Sparkles } from 'lucide-react';
import {
  RECOMMENDED_TINY_AI_MODELS,
  RECOMMENDED_WHISPER_MODELS,
} from '../../lib/format';
import type {
  AudioDuckMode,
  AvailableModels,
  DesktopConfigPayload,
  LanguageCode,
  MicSource,
  TinyAiMode,
} from '../../types/api';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Card } from '../ui/Card';
import { Toggle } from '../ui/Toggle';

export interface VoiceAiTabProps {
  config: DesktopConfigPayload;
  audioDevices: string[];
  models?: AvailableModels | string[];
  saving: boolean;
  refreshingDevices: boolean;
  onSave: (partial: Partial<DesktopConfigPayload>) => Promise<void>;
  onRefreshDevices: () => Promise<void>;
}

const MIC_SOURCE_OPTIONS: Array<{
  value: MicSource;
  label: string;
  desc: string;
}> = [
  {
    value: 'auto',
    label: 'Tự động',
    desc: 'Ưu tiên ĐT khi kết nối, tự chuyển Mic PC nếu mất kết nối hoặc bận.',
  },
  {
    value: 'phone',
    label: 'Chỉ Mic ĐT',
    desc: 'Thu trực tiếp từ micro điện thoại Android / iPhone.',
  },
  {
    value: 'pc',
    label: 'Chỉ Mic PC',
    desc: 'Luôn thu từ micro gắn trên máy tính.',
  },
];

const LANGUAGE_OPTIONS: Array<{ value: LanguageCode; label: string }> = [
  { value: 'vi', label: 'Tiếng Việt (VI)' },
  { value: 'en', label: 'Tiếng Anh (EN)' },
  { value: 'auto', label: 'Tự động phát hiện' },
];

const TINY_AI_MODES: Array<{ value: TinyAiMode; label: string }> = [
  { value: 'off', label: 'Tắt (Nhanh nhất, 0 MB RAM)' },
  { value: 'patch', label: 'Chỉ sửa thuật ngữ (Patch-only · An toàn)' },
  { value: 'format', label: 'Định dạng dấu câu cơ bản' },
  { value: 'polish', label: 'Biên tập câu mượt mà' },
];

const AUDIO_DUCK_OPTIONS: Array<{ value: AudioDuckMode; label: string }> = [
  { value: 'keep', label: 'Giữ nguyên (mặc định)' },
  { value: 'duck', label: 'Giảm xuống 10%' },
  { value: 'mute', label: 'Tắt tiếng hoàn toàn (khuyến nghị)' },
];

interface ModelSpec {
  id: string;
  speed: string;
  ram: string;
  accuracy: string;
  bestFor: string;
}

const WHISPER_MODEL_SPECS: ModelSpec[] = [
  {
    id: 'mad1999/pho-whisper-small-ct2',
    speed: 'Nhanh (~2–5s)',
    ram: '~0.5 GB',
    accuracy: 'Tốt (chuyên VI)',
    bestFor: 'Mặc định cân bằng nhất cho laptop & tiếng Việt hằng ngày.',
  },
  {
    id: 'mad1999/pho-whisper-medium-ct2',
    speed: 'Trung bình',
    ram: '~1.5 GB',
    accuracy: 'Rất tốt (VI)',
    bestFor: 'Ưu tiên chuẩn dấu câu/từ địa phương, máy có RAM ≥ 16 GB.',
  },
  {
    id: 'mad1999/pho-whisper-large-ct2',
    speed: 'Chậm trên CPU',
    ram: '~3.0 GB',
    accuracy: 'Cao nhất (VI)',
    bestFor: 'Máy có GPU rời, cần độ chính xác tiếng Việt tối đa.',
  },
  {
    id: 'large-v3-turbo',
    speed: 'Khá nhanh (GPU)',
    ram: '~1.8 GB',
    accuracy: 'Rất tốt (VI+EN)',
    bestFor: 'Đọc xen nhiều tiếng Anh kỹ thuật khi có GPU.',
  },
  {
    id: 'large-v3',
    speed: 'Chậm',
    ram: '~3.2 GB',
    accuracy: 'Cao nhất (Đa ngữ)',
    bestFor: 'Đa ngôn ngữ chất lượng cao trên máy mạnh.',
  },
  {
    id: 'medium',
    speed: 'Trung bình',
    ram: '~1.5 GB',
    accuracy: 'Khá (Đa ngữ)',
    bestFor: 'Dùng song ngữ đều giữa VI và EN trên CPU khá.',
  },
  {
    id: 'small',
    speed: 'Nhanh',
    ram: '~0.5 GB',
    accuracy: 'Trung bình',
    bestFor: 'Đọc tiếng Anh nhiều trên laptop văn phòng.',
  },
  {
    id: 'base',
    speed: 'Rất nhanh',
    ram: '~0.25 GB',
    accuracy: 'Cơ bản',
    bestFor: 'Máy yếu, chỉ cần ghi chú nhanh hoặc lệnh ngắn.',
  },
];

const TINY_AI_MODEL_SPECS: ModelSpec[] = [
  {
    id: 'jncraton/Qwen2.5-0.5B-Instruct-ct2-int8',
    speed: 'Nhanh (~0.3–1s)',
    ram: '~0.5 GB',
    accuracy: 'Cơ bản',
    bestFor: 'Thử nghiệm định dạng dấu câu ít tốn tài nguyên.',
  },
  {
    id: 'jncraton/Qwen2.5-1.5B-Instruct-ct2-int8',
    speed: 'Trung bình (~1–3s)',
    ram: '~1.5 GB',
    accuracy: 'Khá hơn (ngữ cảnh)',
    bestFor: 'Sửa từ đồng âm theo ngữ cảnh câu khi máy còn dư RAM.',
  },
];

const FEATURE_GUIDE_ROWS: Array<{
  name: string;
  recommended: string;
  recommendedTone: 'success' | 'idle';
  whenToDisable: string;
}> = [
  {
    name: 'Live-Type (Chữ theo giọng nói · Thử nghiệm)',
    recommended: 'Mặc định TẮT',
    recommendedTone: 'idle',
    whenToDisable:
      'Chỉ nên thử trên ô nhập Win32 đơn giản (Notepad cũ). Ở Chrome/VS Code/Zalo hoặc khi dễ chạm con trỏ, hãy TẮT — Live Caption trên thanh nổi vẫn hiển thị chữ tạm và chèn bản chuẩn một lần an toàn.',
  },
  {
    name: 'Khẩu lệnh dấu câu',
    recommended: 'Nên BẬT',
    recommendedTone: 'success',
    whenToDisable: 'Khi đang đọc nội dung tự nhiên có nhắc đúng từ "phẩy", "chấm", "xuống dòng".',
  },
  {
    name: 'Thêm khoảng trắng cuối câu',
    recommended: 'Nên BẬT',
    recommendedTone: 'success',
    whenToDisable: 'Khi đọc mã code, URL, email hoặc tự nối chữ thủ công.',
  },
  {
    name: 'Tiny AI (Biên tập sau STT)',
    recommended: 'TẮT mặc định',
    recommendedTone: 'idle',
    whenToDisable: 'Tắt khi cần tốc độ tối đa, máy ít RAM hoặc đang chạy pin. Nên bật "format" trước khi thử "polish".',
  },
  {
    name: 'AI dự phòng cho Agent',
    recommended: 'Nên BẬT',
    recommendedTone: 'success',
    whenToDisable: 'Khi chỉ dùng tổ hợp phím cố định và muốn phản hồi 0 ms không qua mô hình.',
  },
];

function extractModelLists(models?: AvailableModels | string[]): {
  sttModels: string[];
  tinyAiModels: string[];
} {
  if (Array.isArray(models) && models.length > 0) {
    return {
      sttModels: models,
      tinyAiModels: RECOMMENDED_TINY_AI_MODELS,
    };
  }
  if (models && !Array.isArray(models)) {
    const stt = models.whisper ?? models.stt ?? [];
    const tiny = models.tiny_ai ?? [];
    return {
      sttModels: stt.length > 0 ? stt : RECOMMENDED_WHISPER_MODELS,
      tinyAiModels: tiny.length > 0 ? tiny : RECOMMENDED_TINY_AI_MODELS,
    };
  }
  return {
    sttModels: RECOMMENDED_WHISPER_MODELS,
    tinyAiModels: RECOMMENDED_TINY_AI_MODELS,
  };
}

export function VoiceAiTab({
  config,
  audioDevices,
  models,
  saving,
  refreshingDevices,
  onSave,
  onRefreshDevices,
}: VoiceAiTabProps) {
  const [micSource, setMicSource] = useState<MicSource>(config.mic_source);
  const [language, setLanguage] = useState<LanguageCode>(config.language);
  const [liveType, setLiveType] = useState(config.live_type_enabled);
  const [liveTypeAllowUnverified, setLiveTypeAllowUnverified] = useState(
    config.live_type_allow_unverified_apps ?? false,
  );
  const [sttBackend, setSttBackend] = useState<string>(config.stt_backend ?? 'faster_whisper');
  const [streamingVadEnabled, setStreamingVadEnabled] = useState<boolean>(
    config.streaming_vad_enabled ?? true,
  );
  const [streamingPauseMs, setStreamingPauseMs] = useState<number>(
    config.streaming_pause_ms ?? 950,
  );
  const [voicePunctuation, setVoicePunctuation] = useState(config.inline_voice_punctuation);
  const [trailingSpace, setTrailingSpace] = useState(config.append_trailing_space);
  const [whisperModel, setWhisperModel] = useState(config.whisper_model);
  const [audioDevice, setAudioDevice] = useState(config.audio_input_device);
  const [initialPrompt, setInitialPrompt] = useState(config.whisper_initial_prompt);
  const [tinyAiMode, setTinyAiMode] = useState<TinyAiMode>(config.tiny_ai_mode);
  const [tinyAiModel, setTinyAiModel] = useState(config.tiny_ai_model);
  const [agentAiFallback, setAgentAiFallback] = useState(config.agent_ai_fallback);
  const [audioDuckMode, setAudioDuckMode] = useState<AudioDuckMode>(
    config.audio_duck_mode ?? 'keep',
  );
  const [excludeHeadphones, setExcludeHeadphones] = useState<boolean>(
    config.audio_duck_exclude_headphones ?? true,
  );
  const [justSaved, setJustSaved] = useState(false);

  useEffect(() => {
    setMicSource(config.mic_source);
    setLanguage(config.language);
    setLiveType(config.live_type_enabled);
    setLiveTypeAllowUnverified(config.live_type_allow_unverified_apps ?? false);
    setSttBackend(config.stt_backend ?? 'faster_whisper');
    setStreamingVadEnabled(config.streaming_vad_enabled ?? true);
    setStreamingPauseMs(config.streaming_pause_ms ?? 950);
    setVoicePunctuation(config.inline_voice_punctuation);
    setTrailingSpace(config.append_trailing_space);
    setWhisperModel(config.whisper_model);
    setAudioDevice(config.audio_input_device);
    setInitialPrompt(config.whisper_initial_prompt);
    setTinyAiMode(config.tiny_ai_mode);
    setTinyAiModel(config.tiny_ai_model);
    setAgentAiFallback(config.agent_ai_fallback);
    setAudioDuckMode(config.audio_duck_mode ?? 'keep');
    setExcludeHeadphones(config.audio_duck_exclude_headphones ?? true);
  }, [config]);

  const { sttModels, tinyAiModels } = extractModelLists(models);
  const sttChoices = sttModels.includes(whisperModel)
    ? sttModels
    : [whisperModel, ...sttModels];
  const tinyChoices = tinyAiModels.includes(tinyAiModel)
    ? tinyAiModels
    : [tinyAiModel, ...tinyAiModels];
  const selectedWhisperSpec = WHISPER_MODEL_SPECS.find((m) => m.id === whisperModel);
  const selectedTinySpec = TINY_AI_MODEL_SPECS.find((m) => m.id === tinyAiModel);

  const isDirty =
    micSource !== config.mic_source ||
    language !== config.language ||
    liveType !== config.live_type_enabled ||
    liveTypeAllowUnverified !== (config.live_type_allow_unverified_apps ?? false) ||
    sttBackend !== (config.stt_backend ?? 'faster_whisper') ||
    streamingVadEnabled !== (config.streaming_vad_enabled ?? true) ||
    streamingPauseMs !== (config.streaming_pause_ms ?? 950) ||
    voicePunctuation !== config.inline_voice_punctuation ||
    trailingSpace !== config.append_trailing_space ||
    whisperModel !== config.whisper_model ||
    audioDevice !== config.audio_input_device ||
    initialPrompt !== config.whisper_initial_prompt ||
    tinyAiMode !== config.tiny_ai_mode ||
    tinyAiModel !== config.tiny_ai_model ||
    agentAiFallback !== config.agent_ai_fallback ||
    audioDuckMode !== (config.audio_duck_mode ?? 'keep') ||
    excludeHeadphones !== (config.audio_duck_exclude_headphones ?? true);

  const handleDiscard = () => {
    setMicSource(config.mic_source);
    setLanguage(config.language);
    setLiveType(config.live_type_enabled);
    setLiveTypeAllowUnverified(config.live_type_allow_unverified_apps ?? false);
    setSttBackend(config.stt_backend ?? 'faster_whisper');
    setStreamingVadEnabled(config.streaming_vad_enabled ?? true);
    setStreamingPauseMs(config.streaming_pause_ms ?? 950);
    setVoicePunctuation(config.inline_voice_punctuation);
    setTrailingSpace(config.append_trailing_space);
    setWhisperModel(config.whisper_model);
    setAudioDevice(config.audio_input_device);
    setInitialPrompt(config.whisper_initial_prompt);
    setTinyAiMode(config.tiny_ai_mode);
    setTinyAiModel(config.tiny_ai_model);
    setAgentAiFallback(config.agent_ai_fallback);
    setAudioDuckMode(config.audio_duck_mode ?? 'keep');
    setExcludeHeadphones(config.audio_duck_exclude_headphones ?? true);
  };

  const handleSave = async () => {
    await onSave({
      mic_source: micSource,
      language,
      live_type_enabled: liveType,
      live_type_allow_unverified_apps: liveTypeAllowUnverified,
      stt_backend: sttBackend,
      streaming_vad_enabled: streamingVadEnabled,
      streaming_pause_ms: streamingPauseMs,
      inline_voice_punctuation: voicePunctuation,
      append_trailing_space: trailingSpace,
      whisper_model: whisperModel,
      audio_input_device: audioDevice,
      whisper_initial_prompt: initialPrompt,
      tiny_ai_mode: tinyAiMode,
      tiny_ai_model: tinyAiModel,
      agent_ai_fallback: agentAiFallback,
      audio_duck_mode: audioDuckMode,
      audio_duck_exclude_headphones: excludeHeadphones,
    });
    setJustSaved(true);
    window.setTimeout(() => setJustSaved(false), 2000);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-ink">Giọng nói &amp; AI</h1>
        <div className="flex items-center gap-2">
          {isDirty ? (
            <Badge tone="warning">
              <span>Chưa lưu thay đổi</span>
            </Badge>
          ) : justSaved ? (
            <Badge tone="success">
              <Check className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Đã lưu</span>
            </Badge>
          ) : null}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card title="Nguồn Micro &amp; Hành vi gõ">
          <div className="space-y-4">
            <fieldset>
              <legend className="text-xs font-semibold text-muted uppercase tracking-wider block mb-2">
                Nguồn micro ưu tiên
              </legend>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                {MIC_SOURCE_OPTIONS.map((opt) => {
                  const selected = micSource === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => setMicSource(opt.value)}
                      className={`text-left p-3 rounded-lg border transition focus:outline-none focus:ring-2 focus:ring-focus ${
                        selected
                          ? 'bg-selected border-selected-border text-selected-text'
                          : 'bg-surface border-control-border text-ink-body hover:bg-surface2'
                      }`}
                    >
                      <div className="flex items-center gap-1.5 text-sm font-semibold">
                        {opt.value === 'phone' ? (
                          <Smartphone className="w-4 h-4 shrink-0" aria-hidden="true" />
                        ) : opt.value === 'pc' ? (
                          <Monitor className="w-4 h-4 shrink-0" aria-hidden="true" />
                        ) : (
                          <Mic className="w-4 h-4 shrink-0" aria-hidden="true" />
                        )}
                        <span>{opt.label}</span>
                      </div>
                      <p className="text-xs text-muted mt-1 leading-snug">{opt.desc}</p>
                    </button>
                  );
                })}
              </div>
            </fieldset>

            <div>
              <label
                htmlFor="language-select"
                className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
              >
                Ngôn ngữ nhận diện
              </label>
              <select
                id="language-select"
                value={language}
                onChange={(e) => setLanguage(e.target.value as LanguageCode)}
                className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
              >
                {LANGUAGE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="pt-2 border-t border-line-subtle divide-y divide-line-subtle">
              <Toggle
                checked={liveType}
                onChange={setLiveType}
                label="Gõ trực tiếp theo lời nói (Live-Type · Thử nghiệm)"
                description="Hiển thị chữ tạm ngay tại con trỏ nhấp nháy khi mở khóa màn hình dùng STT điện thoại. Trên Notepad/Win32 Edit luôn xác minh vị trí con trỏ & chữ ký SHA-256."
              />
              {liveType && (
                <div className="py-2.5 pl-3 border-l-2 border-amber-500/60 space-y-2">
                  <Toggle
                    checked={liveTypeAllowUnverified}
                    onChange={setLiveTypeAllowUnverified}
                    label="Cho phép Live-Type trong Chrome, VS Code, Zalo, IDE"
                    description="Tùy chọn mở rộng cho các ứng dụng không cung cấp vị trí con trỏ/vùng chọn cho Windows."
                  />
                  {liveTypeAllowUnverified ? (
                    <div
                      role="alert"
                      className="rounded-lg border border-amber-500/60 bg-amber-500/10 px-3 py-2 text-xs text-ink leading-relaxed"
                    >
                      <strong>Cảnh báo rủi ro:</strong> Chrome, VS Code, Zalo, IDE không cho
                      Windows đọc vị trí con trỏ/vùng chọn. Nếu bạn <strong>di chuyển con trỏ</strong>,{' '}
                      <strong>bôi đen</strong> hoặc <strong>gõ phím xen vào giữa câu</strong> khi
                      đang nói, PocketHID có thể gửi Backspace xóa nhầm số liệu/chữ đang có hoặc
                      chèn lệch vị trí. Chỉ nên bật khi đọc một mạch không đụng chuột/bàn phím. Văn
                      bản gốc vẫn luôn được lưu trong Lịch sử để Copy lại.
                    </div>
                  ) : (
                    <p className="text-xs text-muted leading-relaxed">
                      Đang ở chế độ an toàn: trên Chrome/VS Code/Zalo/IDE sẽ chỉ hiển thị{' '}
                      <strong>Live Caption trên thanh nổi</strong> và chèn bản cuối một lần khi kết
                      thúc.
                    </p>
                  )}
                </div>
              )}
              <Toggle
                checked={voicePunctuation}
                onChange={setVoicePunctuation}
                label="Chuyển khẩu lệnh dấu câu"
                description="Tự động đổi 'phẩy', 'chấm', 'xuống dòng' thành ký tự tương ứng."
              />
              <Toggle
                checked={trailingSpace}
                onChange={setTrailingSpace}
                label="Thêm khoảng trắng cuối câu"
                description="Tránh dính chữ khi đọc liên tiếp nhiều câu ngắn."
              />
            </div>

            <div className="pt-3 border-t border-line-subtle space-y-3">
              <div>
                <label
                  htmlFor="audio-duck-select"
                  className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
                >
                  Âm thanh máy tính khi ghi âm
                </label>
                <select
                  id="audio-duck-select"
                  value={audioDuckMode}
                  onChange={(e) => setAudioDuckMode(e.target.value as AudioDuckMode)}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
                >
                  {AUDIO_DUCK_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
                <p className="text-xs text-muted mt-1 leading-snug">
                  Tự khôi phục ngay sau khi ngừng thu; tôn trọng nếu bạn tự chỉnh âm lượng trong lúc ghi.
                </p>
              </div>
              <Toggle
                checked={excludeHeadphones}
                onChange={setExcludeHeadphones}
                disabled={audioDuckMode === 'keep'}
                label="Loại trừ tai nghe"
                description="Không tự tắt/giảm tiếng khi đang phát qua tai nghe hoặc headset."
              />
            </div>
          </div>
        </Card>

        <div className="space-y-4">
          <Card
            title="Nhận diện giọng nói cục bộ (PC STT)"
            subtitle="Dùng khi thu âm bằng micro máy tính hoặc dự phòng ngoại tuyến."
          >
            <div className="space-y-4">
              <div>
                <label
                  htmlFor="stt-backend-select"
                  className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
                >
                  Engine nhận diện (STT Backend)
                </label>
                <select
                  id="stt-backend-select"
                  value={sttBackend}
                  onChange={(e) => setSttBackend(e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
                >
                  <option value="faster_whisper">faster-whisper / PhoWhisper (mặc định)</option>
                  <option value="sherpa_zipformer">
                    sherpa-onnx Zipformer Vi (30M int8 — siêu nhẹ, nhanh trên CPU)
                  </option>
                  <option value="openai_compatible">API tương thích OpenAI</option>
                </select>
                {sttBackend === 'sherpa_zipformer' && (
                  <p className="mt-1 text-xs text-muted leading-snug">
                    Dùng model <code>sherpa-onnx-zipformer-vi-30M-int8-2026-02-09</code> (~30MB,
                    6.000h tiếng Việt). Tự cắt đoạn theo khoảng lặng VAD để trả chữ nhanh và cho
                    phép nói tiếp song song.
                  </p>
                )}
              </div>

              <div className="pt-2 border-t border-line-subtle space-y-2">
                <Toggle
                  checked={streamingVadEnabled}
                  onChange={setStreamingVadEnabled}
                  label="Tách đoạn tự động & xử lý song song (VAD)"
                  description="Tự cắt câu theo khoảng lặng ngắn để giải mã từng đoạn song song, không phải chờ cuối câu."
                />
                {streamingVadEnabled && (
                  <div className="flex items-center justify-between gap-2 text-xs text-muted">
                    <label htmlFor="vad-pause-select" className="font-medium text-ink-body">
                      Ngưỡng ngắt hơi
                    </label>
                    <select
                      id="vad-pause-select"
                      value={streamingPauseMs}
                      onChange={(e) => setStreamingPauseMs(Number(e.target.value))}
                      className="px-2 py-1 rounded-md border border-control-border bg-surface text-ink"
                    >
                      <option value={800}>0.8 giây (nhanh)</option>
                      <option value={950}>0.95 giây (khuyến nghị)</option>
                      <option value={1200}>1.2 giây (thong thả)</option>
                    </select>
                  </div>
                )}
              </div>

              <div>
                <label
                  htmlFor="whisper-model-select"
                  className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
                >
                  Mô hình Whisper / PhoWhisper
                </label>
                <select
                  id="whisper-model-select"
                  value={whisperModel}
                  onChange={(e) => setWhisperModel(e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink font-mono focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
                >
                  {sttChoices.map((modelName) => (
                    <option key={modelName} value={modelName}>
                      {modelName}
                    </option>
                  ))}
                </select>
                {selectedWhisperSpec && (
                  <p className="mt-1.5 text-xs text-muted leading-snug">
                    <span className="font-semibold text-ink-body">{selectedWhisperSpec.speed}</span>
                    {' · '}RAM {selectedWhisperSpec.ram}
                    {' · '}Độ chính xác: {selectedWhisperSpec.accuracy}
                    {' — '}
                    {selectedWhisperSpec.bestFor}
                  </p>
                )}
                <details className="mt-2 rounded-lg border border-line-subtle bg-surface2/60 px-3 py-2">
                  <summary className="cursor-pointer text-xs font-medium text-ink-body select-none">
                    So sánh nhanh thông số các mô hình STT
                  </summary>
                  <div className="mt-2 overflow-x-auto">
                    <table className="w-full text-left text-xs border-collapse">
                      <thead>
                        <tr className="border-b border-line-subtle text-muted">
                          <th className="py-1 pr-2 font-semibold">Mô hình</th>
                          <th className="py-1 pr-2 font-semibold">Tốc độ</th>
                          <th className="py-1 pr-2 font-semibold">RAM</th>
                          <th className="py-1 pr-2 font-semibold">Chính xác</th>
                          <th className="py-1 font-semibold">Phù hợp</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line-subtle">
                        {WHISPER_MODEL_SPECS.map((spec) => (
                          <tr
                            key={spec.id}
                            className={spec.id === whisperModel ? 'bg-selected/50 font-medium text-ink' : 'text-ink-body'}
                          >
                            <td className="py-1 pr-2 font-mono whitespace-nowrap">{spec.id}</td>
                            <td className="py-1 pr-2 whitespace-nowrap">{spec.speed}</td>
                            <td className="py-1 pr-2 whitespace-nowrap">{spec.ram}</td>
                            <td className="py-1 pr-2 whitespace-nowrap">{spec.accuracy}</td>
                            <td className="py-1">{spec.bestFor}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              </div>

              <div>
                <label
                  htmlFor="audio-device-select"
                  className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
                >
                  Thiết bị micro PC
                </label>
                <div className="flex gap-2">
                  <select
                    id="audio-device-select"
                    value={audioDevice}
                    onChange={(e) => setAudioDevice(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink truncate focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
                  >
                    <option value="">Mặc định của Windows</option>
                    {audioDevice && !audioDevices.includes(audioDevice) && (
                      <option value={audioDevice}>{audioDevice}</option>
                    )}
                    {audioDevices.map((dev) => (
                      <option key={dev} value={dev}>
                        {dev}
                      </option>
                    ))}
                  </select>
                  <Button
                    variant="icon"
                    aria-label="Làm mới danh sách micro PC"
                    title="Làm mới danh sách micro"
                    disabled={refreshingDevices}
                    onClick={() => void onRefreshDevices()}
                  >
                    <RefreshCw
                      className={`w-4 h-4 ${refreshingDevices ? 'animate-spin' : ''}`}
                      aria-hidden="true"
                    />
                  </Button>
                </div>
              </div>

              <div>
                <label
                  htmlFor="whisper-prompt-input"
                  className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
                >
                  Prompt định hướng song ngữ VI + EN
                </label>
                <textarea
                  id="whisper-prompt-input"
                  rows={3}
                  value={initialPrompt}
                  onChange={(e) => setInitialPrompt(e.target.value)}
                  placeholder="Ví dụ: Tiếng Việt có dấu chuẩn xác, xen thuật ngữ kỹ thuật..."
                  className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
                />
              </div>
            </div>
          </Card>

          <Card
            title="Tiny AI &amp; Agent"
            actions={
              <Badge tone={tinyAiMode === 'off' ? 'idle' : 'info'}>
                <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{tinyAiMode === 'off' ? 'Tiny AI tắt' : `Chế độ: ${tinyAiMode}`}</span>
              </Badge>
            }
          >
            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label
                    htmlFor="tiny-ai-mode-select"
                    className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
                  >
                    Chế độ Tiny AI
                  </label>
                  <select
                    id="tiny-ai-mode-select"
                    value={tinyAiMode}
                    onChange={(e) => setTinyAiMode(e.target.value as TinyAiMode)}
                    className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
                  >
                    {TINY_AI_MODES.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="tiny-ai-model-select"
                    className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
                  >
                    Mô hình Tiny AI
                  </label>
                  <select
                    id="tiny-ai-model-select"
                    value={tinyAiModel}
                    onChange={(e) => setTinyAiModel(e.target.value)}
                    disabled={tinyAiMode === 'off'}
                    className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface disabled:bg-surface2 disabled:text-muted disabled:opacity-70 disabled:cursor-not-allowed text-ink font-mono focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
                  >
                    {tinyChoices.map((modelName) => (
                      <option key={modelName} value={modelName}>
                        {modelName}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              {selectedTinySpec && (
                <p className="text-xs text-muted leading-snug">
                  <span className="font-semibold text-ink-body">{selectedTinySpec.speed}</span>
                  {' · '}RAM {selectedTinySpec.ram}
                  {' · '}Chất lượng: {selectedTinySpec.accuracy}
                  {' — '}
                  {selectedTinySpec.bestFor}
                </p>
              )}

              <div className="pt-2 border-t border-line-subtle">
                <Toggle
                  checked={agentAiFallback}
                  onChange={setAgentAiFallback}
                  label="Cho phép AI dự phòng cho lệnh Agent"
                  description="Dùng mô hình nội bộ để hiểu lệnh tự nhiên khi không khớp quy tắc cố định."
                />
              </div>
            </div>
          </Card>
        </div>
      </div>

      <Card
        title="Gợi ý Bật / Tắt tối ưu"
        subtitle="Tổng hợp thiết lập khuyên dùng và thời điểm nên tắt từng tính năng."
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-line-subtle text-muted">
                <th className="py-2 pr-3 font-semibold">Tính năng</th>
                <th className="py-2 pr-3 font-semibold whitespace-nowrap">Khuyến nghị</th>
                <th className="py-2 font-semibold">Khi nào nên tắt / Lưu ý</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {FEATURE_GUIDE_ROWS.map((row) => (
                <tr key={row.name} className="text-ink-body">
                  <td className="py-2 pr-3 font-medium text-ink whitespace-nowrap">{row.name}</td>
                  <td className="py-2 pr-3 whitespace-nowrap">
                    <Badge tone={row.recommendedTone}>{row.recommended}</Badge>
                  </td>
                  <td className="py-2 leading-snug">{row.whenToDisable}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div
        role="region"
        aria-label="Trạng thái lưu cài đặt"
        className={`sticky bottom-2 z-10 flex flex-wrap items-center justify-end gap-3 border rounded-lg shadow-sm px-4 py-3 transition-colors ${
          isDirty
            ? 'bg-warning-bg border-warning-border'
            : justSaved
              ? 'bg-success-bg border-success-border'
              : 'bg-surface border-line'
        }`}
      >
        <div className="flex items-center gap-2 text-xs mr-auto min-w-0">
          {isDirty ? (
            <>
              <AlertCircle className="w-4 h-4 text-warning shrink-0" aria-hidden="true" />
              <span className="font-semibold text-warning">
                Có thay đổi chưa lưu — nhấn &ldquo;Lưu thay đổi&rdquo; để áp dụng (không tự lưu).
              </span>
            </>
          ) : justSaved ? (
            <>
              <Check className="w-4 h-4 text-success shrink-0" aria-hidden="true" />
              <span className="font-semibold text-success">
                Đã lưu và áp dụng cấu hình.
              </span>
            </>
          ) : (
            <span className="text-muted">
              Cấu hình đã lưu. Khi chỉnh sửa, cần nhấn nút Lưu để áp dụng.
            </span>
          )}
        </div>
        {isDirty && (
          <Button
            variant="secondary"
            disabled={saving}
            onClick={handleDiscard}
          >
            <RotateCcw className="w-4 h-4" aria-hidden="true" />
            <span>Hoàn tác</span>
          </Button>
        )}
        <Button
          variant={isDirty ? 'destructive' : 'primary'}
          loading={saving}
          disabled={!isDirty && !saving}
          onClick={() => void handleSave()}
        >
          {!saving &&
            (isDirty ? (
              <Save className="w-4 h-4" aria-hidden="true" />
            ) : (
              <Check className="w-4 h-4" aria-hidden="true" />
            ))}
          <span>
            {saving ? 'Đang lưu…' : isDirty ? 'Lưu thay đổi' : 'Đã lưu'}
          </span>
        </Button>
      </div>
    </div>
  );
}
