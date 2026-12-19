import { useEffect, useState } from 'react';
import { Check, Mic, Monitor, RefreshCw, Save, Smartphone, Sparkles } from 'lucide-react';
import {
  RECOMMENDED_TINY_AI_MODELS,
  RECOMMENDED_WHISPER_MODELS,
} from '../../lib/format';
import type {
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
  { value: 'format', label: 'Định dạng dấu câu cơ bản' },
  { value: 'polish', label: 'Biên tập câu mượt mà' },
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
  const [voicePunctuation, setVoicePunctuation] = useState(config.inline_voice_punctuation);
  const [trailingSpace, setTrailingSpace] = useState(config.append_trailing_space);
  const [whisperModel, setWhisperModel] = useState(config.whisper_model);
  const [audioDevice, setAudioDevice] = useState(config.audio_input_device);
  const [initialPrompt, setInitialPrompt] = useState(config.whisper_initial_prompt);
  const [tinyAiMode, setTinyAiMode] = useState<TinyAiMode>(config.tiny_ai_mode);
  const [tinyAiModel, setTinyAiModel] = useState(config.tiny_ai_model);
  const [agentAiFallback, setAgentAiFallback] = useState(config.agent_ai_fallback);
  const [justSaved, setJustSaved] = useState(false);

  useEffect(() => {
    setMicSource(config.mic_source);
    setLanguage(config.language);
    setLiveType(config.live_type_enabled);
    setVoicePunctuation(config.inline_voice_punctuation);
    setTrailingSpace(config.append_trailing_space);
    setWhisperModel(config.whisper_model);
    setAudioDevice(config.audio_input_device);
    setInitialPrompt(config.whisper_initial_prompt);
    setTinyAiMode(config.tiny_ai_mode);
    setTinyAiModel(config.tiny_ai_model);
    setAgentAiFallback(config.agent_ai_fallback);
  }, [config]);

  const { sttModels, tinyAiModels } = extractModelLists(models);
  const sttChoices = sttModels.includes(whisperModel)
    ? sttModels
    : [whisperModel, ...sttModels];
  const tinyChoices = tinyAiModels.includes(tinyAiModel)
    ? tinyAiModels
    : [tinyAiModel, ...tinyAiModels];

  const isDirty =
    micSource !== config.mic_source ||
    language !== config.language ||
    liveType !== config.live_type_enabled ||
    voicePunctuation !== config.inline_voice_punctuation ||
    trailingSpace !== config.append_trailing_space ||
    whisperModel !== config.whisper_model ||
    audioDevice !== config.audio_input_device ||
    initialPrompt !== config.whisper_initial_prompt ||
    tinyAiMode !== config.tiny_ai_mode ||
    tinyAiModel !== config.tiny_ai_model ||
    agentAiFallback !== config.agent_ai_fallback;

  const handleSave = async () => {
    await onSave({
      mic_source: micSource,
      language,
      live_type_enabled: liveType,
      inline_voice_punctuation: voicePunctuation,
      append_trailing_space: trailingSpace,
      whisper_model: whisperModel,
      audio_input_device: audioDevice,
      whisper_initial_prompt: initialPrompt,
      tiny_ai_mode: tinyAiMode,
      tiny_ai_model: tinyAiModel,
      agent_ai_fallback: agentAiFallback,
    });
    setJustSaved(true);
    window.setTimeout(() => setJustSaved(false), 2000);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Giọng nói &amp; AI</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Tùy chỉnh nguồn micro, nhận diện ngôn ngữ, mô hình STT trên PC và Tiny AI.
          </p>
        </div>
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
        <Card
          title="Nguồn Micro &amp; Hành vi gõ"
          subtitle="Chọn nguồn thu âm mặc định và cách chèn văn bản vào ứng dụng."
        >
          <div className="space-y-4">
            <fieldset>
              <legend className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-2">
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
                      className={`text-left p-3 rounded-lg border transition focus:outline-none focus:ring-2 focus:ring-blue-500 ${
                        selected
                          ? 'bg-blue-50 border-blue-200 text-blue-700'
                          : 'bg-white border-slate-200 text-slate-700 hover:bg-slate-50'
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
                      <p className="text-xs text-slate-500 mt-1 leading-snug">{opt.desc}</p>
                    </button>
                  );
                })}
              </div>
            </fieldset>

            <div>
              <label
                htmlFor="language-select"
                className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1"
              >
                Ngôn ngữ nhận diện
              </label>
              <select
                id="language-select"
                value={language}
                onChange={(e) => setLanguage(e.target.value as LanguageCode)}
                className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-white text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
              >
                {LANGUAGE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="pt-2 border-t border-slate-100 divide-y divide-slate-100">
              <Toggle
                checked={liveType}
                onChange={setLiveType}
                label="Gõ trực tiếp theo lời nói (Live-Type)"
                description="Hiển thị chữ tạm ngay khi đang nói và thay thế bằng bản chuẩn khi kết thúc."
              />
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
                  htmlFor="whisper-model-select"
                  className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1"
                >
                  Mô hình Whisper / PhoWhisper
                </label>
                <select
                  id="whisper-model-select"
                  value={whisperModel}
                  onChange={(e) => setWhisperModel(e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-white text-slate-900 font-mono focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                >
                  {sttChoices.map((modelName) => (
                    <option key={modelName} value={modelName}>
                      {modelName}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="audio-device-select"
                  className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1"
                >
                  Thiết bị micro PC
                </label>
                <div className="flex gap-2">
                  <select
                    id="audio-device-select"
                    value={audioDevice}
                    onChange={(e) => setAudioDevice(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-white text-slate-900 truncate focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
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
                  className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1"
                >
                  Prompt định hướng song ngữ VI + EN
                </label>
                <textarea
                  id="whisper-prompt-input"
                  rows={3}
                  value={initialPrompt}
                  onChange={(e) => setInitialPrompt(e.target.value)}
                  placeholder="Ví dụ: Tiếng Việt có dấu chuẩn xác, xen thuật ngữ kỹ thuật..."
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-white text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                />
              </div>
            </div>
          </Card>

          <Card
            title="Tiny AI &amp; Agent"
            subtitle="Biên tập câu văn nội bộ và phân tích lệnh Agent."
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
                    className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1"
                  >
                    Chế độ Tiny AI
                  </label>
                  <select
                    id="tiny-ai-mode-select"
                    value={tinyAiMode}
                    onChange={(e) => setTinyAiMode(e.target.value as TinyAiMode)}
                    className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-white text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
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
                    className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1"
                  >
                    Mô hình Tiny AI
                  </label>
                  <select
                    id="tiny-ai-model-select"
                    value={tinyAiModel}
                    onChange={(e) => setTinyAiModel(e.target.value)}
                    disabled={tinyAiMode === 'off'}
                    className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-white disabled:bg-slate-50 disabled:text-slate-400 disabled:cursor-not-allowed text-slate-900 font-mono focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                  >
                    {tinyChoices.map((modelName) => (
                      <option key={modelName} value={modelName}>
                        {modelName}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="pt-2 border-t border-slate-100">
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

      <div className="flex items-center justify-end gap-3 bg-white border border-slate-200 rounded-lg shadow-sm px-4 py-3">
        <span className="text-xs text-slate-500 mr-auto">
          Các thay đổi áp dụng ngay sau khi lưu cấu hình.
        </span>
        <Button
          variant="primary"
          loading={saving}
          disabled={!isDirty && !saving}
          onClick={() => void handleSave()}
        >
          {!saving && <Save className="w-4 h-4" aria-hidden="true" />}
          <span>{saving ? 'Đang lưu…' : 'Lưu cài đặt'}</span>
        </Button>
      </div>
    </div>
  );
}
