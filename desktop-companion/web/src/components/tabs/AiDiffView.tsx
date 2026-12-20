import { Fragment, useMemo, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Edit3,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
  XCircle,
} from 'lucide-react';
import { formatNumber, formatTimestamp } from '../../lib/format';
import { computeWordDiff, hasMeaningfulChange, type DiffSegment } from '../../lib/textDiff';
import type {
  EvalFeedbackPayload,
  EvalTraceEntry,
  GlossaryState,
} from '../../types/api';
import { Badge, type BadgeTone } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Card } from '../ui/Card';
import { CopyButton } from '../ui/CopyButton';
import { Toggle } from '../ui/Toggle';

export type DiffFilter = 'all' | 'changed' | 'pending' | 'wrong' | 'edited';

export interface AiDiffViewProps {
  traces: EvalTraceEntry[];
  enabled: boolean;
  loading: boolean;
  clearing: boolean;
  savingToggle: boolean;
  busyTraceId: string | null;
  glossary: GlossaryState;
  addingKeyword: boolean;
  onToggleEnabled: (next: boolean) => Promise<void>;
  onRefresh: () => Promise<void>;
  onClear: () => Promise<void>;
  onSubmitFeedback: (traceId: string, payload: EvalFeedbackPayload) => Promise<void>;
  onAddKeyword: (keyword: string) => Promise<boolean>;
  onOpenGlossaryTab: () => void;
}

const APP_CLASS_LABELS: Record<string, string> = {
  electrical: 'Kỹ thuật điện',
  dev: 'Lập trình',
  qa: 'QA / Kiểm thử',
  video: 'Video',
  work_chat: 'Chat công việc',
  general: 'Chung',
};

function renderSegments(segments: DiffSegment[], side: 'before' | 'after') {
  if (segments.length === 0) {
    return <span className="text-muted italic">(trống)</span>;
  }
  const changedCls =
    side === 'before'
      ? 'bg-danger-bg text-danger line-through rounded px-0.5 font-medium'
      : 'bg-success-bg text-success rounded px-0.5 font-medium';
  return segments.map((seg, idx) => {
    if (seg.isNewline) {
      return (
        <span key={idx}>
          <span
            title="Ký tự xuống dòng"
            className={`inline-block font-mono text-xs px-1 rounded mx-0.5 align-baseline ${
              seg.changed
                ? side === 'before'
                  ? 'bg-danger-bg text-danger border border-danger-border line-through'
                  : 'bg-warning-bg text-warning border border-warning-border font-semibold'
                : 'bg-surface3 text-muted'
            }`}
          >
            ↵
          </span>
          {!seg.changed || side === 'after' ? '\n' : null}
        </span>
      );
    }
    if (!seg.changed) {
      return <span key={idx}>{seg.text}</span>;
    }
    return (
      <mark key={idx} className={changedCls}>
        {seg.text}
      </mark>
    );
  });
}

function getComparisonPair(trace: EvalTraceEntry): {
  before: string;
  after: string;
  stageLabel: string;
  stageTone: BadgeTone;
  hasChange: boolean;
} {
  const raw = trace.raw_text ?? '';
  const glossaryOut = trace.after_glossary || raw;
  const hasPunctSnapshot = Boolean(trace.after_punctuation);
  const punctOut = hasPunctSnapshot ? (trace.after_punctuation ?? '') : glossaryOut;
  const aiOut = trace.after_tiny_ai ?? '';
  const finalOut = trace.final_text || punctOut;

  if (aiOut && hasMeaningfulChange(punctOut, aiOut)) {
    return {
      before: punctOut,
      after: aiOut,
      stageLabel: 'AI sửa',
      stageTone: 'info',
      hasChange: true,
    };
  }
  if (hasPunctSnapshot && hasMeaningfulChange(glossaryOut, punctOut)) {
    return {
      before: glossaryOut,
      after: punctOut,
      stageLabel: 'Dấu câu',
      stageTone: 'warning',
      hasChange: true,
    };
  }
  if (hasMeaningfulChange(raw, glossaryOut)) {
    return {
      before: raw,
      after: glossaryOut,
      stageLabel: 'Từ điển',
      stageTone: 'info',
      hasChange: true,
    };
  }
  if (hasMeaningfulChange(raw, finalOut)) {
    return {
      before: raw,
      after: finalOut,
      stageLabel: 'Biến đổi',
      stageTone: 'warning',
      hasChange: true,
    };
  }
  if (trace.tiny_ai_reject_reason) {
    return {
      before: raw,
      after: finalOut,
      stageLabel: 'Đã chặn AI',
      stageTone: 'idle',
      hasChange: false,
    };
  }
  return {
    before: raw,
    after: finalOut,
    stageLabel: 'Giữ nguyên',
    stageTone: 'idle',
    hasChange: false,
  };
}

function getStatusBadge(trace: EvalTraceEntry): { label: string; tone: BadgeTone } {
  if (trace.user_status === 'accepted') {
    return { label: 'Đúng', tone: 'success' };
  }
  if (trace.user_status === 'rejected_undo') {
    return {
      label: trace.feedback_reason === 'wrong_meaning' ? 'Sai nghĩa' : 'Hoàn tác',
      tone: 'error',
    };
  }
  if (trace.user_status === 'edited') {
    return { label: 'Đã sửa', tone: 'info' };
  }
  return { label: 'Chờ duyệt', tone: 'idle' };
}

function getDecisionLabel(decision: string): { label: string; tone: BadgeTone } {
  if (!decision || decision === 'text') {
    return { label: 'Đã chèn', tone: 'success' };
  }
  if (decision.startsWith('skipped:')) {
    return { label: `Chưa chèn (${decision.slice(8)})`, tone: 'warning' };
  }
  if (decision.startsWith('command:')) {
    return { label: `Lệnh (${decision.slice(8)})`, tone: 'info' };
  }
  return { label: decision, tone: 'idle' };
}

export function AiDiffView({
  traces,
  enabled,
  loading,
  clearing,
  savingToggle,
  busyTraceId,
  glossary,
  addingKeyword,
  onToggleEnabled,
  onRefresh,
  onClear,
  onSubmitFeedback,
  onAddKeyword,
  onOpenGlossaryTab,
}: AiDiffViewProps) {
  const [filter, setFilter] = useState<DiffFilter>('all');
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftEdit, setDraftEdit] = useState('');
  const [confirmClear, setConfirmClear] = useState(false);
  const [keywordInput, setKeywordInput] = useState('');
  const [drawerKeywordInput, setDrawerKeywordInput] = useState('');

  const enriched = useMemo(
    () =>
      traces.map((trace) => {
        const pair = getComparisonPair(trace);
        const diff = computeWordDiff(pair.before, pair.after);
        return { trace, pair, diff };
      }),
    [traces],
  );

  const stats = useMemo(() => {
    let changed = 0;
    let accepted = 0;
    let wrong = 0;
    let edited = 0;
    let pending = 0;
    for (const item of enriched) {
      if (item.pair.hasChange) changed++;
      if (item.trace.user_status === 'accepted') accepted++;
      else if (item.trace.user_status === 'rejected_undo') wrong++;
      else if (item.trace.user_status === 'edited') edited++;
      else pending++;
    }
    return { total: enriched.length, changed, accepted, wrong, edited, pending };
  }, [enriched]);

  const filtered = useMemo(() => {
    if (filter === 'changed') return enriched.filter((x) => x.pair.hasChange);
    if (filter === 'pending') return enriched.filter((x) => x.trace.user_status === 'pending');
    if (filter === 'wrong') return enriched.filter((x) => x.trace.user_status === 'rejected_undo');
    if (filter === 'edited') return enriched.filter((x) => x.trace.user_status === 'edited');
    return enriched;
  }, [enriched, filter]);

  const handleSubmitKeyword = async (rawValue: string, clearFn: (v: string) => void) => {
    const clean = rawValue.trim();
    if (!clean) return;
    const ok = await onAddKeyword(clean);
    if (ok) clearFn('');
  };

  const handleStartEdit = (trace: EvalTraceEntry) => {
    setEditingId(trace.trace_id);
    setDraftEdit((trace.user_edited || trace.final_text || trace.raw_text).trim());
    setExpandedId(trace.trace_id);
  };

  const handleSaveEdit = async (traceId: string) => {
    if (!draftEdit.trim()) return;
    await onSubmitFeedback(traceId, {
      user_status: 'edited',
      user_edited: draftEdit.trim(),
    });
    setEditingId(null);
    setDraftEdit('');
  };

  const handleConfirmClear = async () => {
    await onClear();
    setConfirmClear(false);
    setExpandedId(null);
    setEditingId(null);
  };

  const previewKeywords = glossary.user_keywords.slice(-6).reverse();
  const extraKeywordCount = Math.max(0, glossary.user_keywords.length - previewKeywords.length);

  return (
    <div className="space-y-3">
      {/* Compact Opt-in Privacy + Real KPI Strip */}
      <Card>
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0 flex-1">
              <Toggle
                checked={enabled}
                disabled={savingToggle}
                onChange={(next) => void onToggleEnabled(next)}
                label="Ghi đối chiếu trước / sau AI cục bộ"
                description="Mặc định tắt để bảo mật. Khi bật, lưu tối đa 500 câu (14 ngày) ngay trên máy — không gửi dữ liệu ra ngoài."
              />
            </div>
            <div className="flex flex-wrap items-center gap-1.5 shrink-0">
              <Badge tone="idle">
                <span className="tabular-nums">Tổng: {formatNumber(stats.total)}</span>
              </Badge>
              <Badge tone={stats.changed > 0 ? 'warning' : 'idle'}>
                <span className="tabular-nums">Có sửa: {formatNumber(stats.changed)}</span>
              </Badge>
              <Badge tone={stats.accepted > 0 ? 'success' : 'idle'}>
                <span className="tabular-nums">Đúng: {formatNumber(stats.accepted)}</span>
              </Badge>
              <Badge tone={stats.wrong > 0 ? 'error' : 'idle'}>
                <span className="tabular-nums">Sai nghĩa: {formatNumber(stats.wrong)}</span>
              </Badge>
              <Badge tone={stats.edited > 0 ? 'info' : 'idle'}>
                <span className="tabular-nums">Đã sửa: {formatNumber(stats.edited)}</span>
              </Badge>
            </div>
          </div>

          {/* Quick Context Keyword Dashboard */}
          <div className="border-t border-line pt-3 flex flex-col gap-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs text-muted min-w-0">
                <Sparkles className="w-3.5 h-3.5 text-info shrink-0" aria-hidden="true" />
                <span className="font-semibold text-ink-body">Từ khóa ngữ cảnh nhanh cho AI</span>
                <Badge tone={glossary.glossary_enabled ? 'success' : 'idle'}>
                  <span className="tabular-nums">
                    {formatNumber(glossary.user_keywords.length)} từ khóa
                  </span>
                </Badge>
                {glossary.window_title && (
                  <span
                    className="hidden sm:inline font-mono text-xs bg-surface3 border border-line rounded px-1.5 py-0.5 truncate max-w-xs"
                    title={`Ngữ cảnh cửa sổ: ${glossary.window_title}`}
                  >
                    {glossary.window_title}
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={onOpenGlossaryTab}
                className="text-xs font-semibold text-info hover:underline inline-flex items-center gap-1 rounded px-1.5 py-0.5 focus:outline-none focus:ring-2 focus:ring-focus"
              >
                <BookOpen className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Mở Từ điển đầy đủ</span>
              </button>
            </div>

            <form
              className="flex flex-wrap items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                void handleSubmitKeyword(keywordInput, setKeywordInput);
              }}
            >
              <input
                type="text"
                value={keywordInput}
                onChange={(e) => setKeywordInput(e.target.value)}
                disabled={addingKeyword}
                placeholder="Thêm từ khóa chuyên ngành (vd: ETAP, PSCAD, checklist, 87T)..."
                aria-label="Từ khóa ngữ cảnh mới"
                className="flex-1 min-w-52 h-8 px-2.5 text-sm bg-surface2 text-ink placeholder:text-muted border border-control-border rounded-md focus:outline-none focus:ring-2 focus:ring-focus"
              />
              <Button
                type="submit"
                variant="primary"
                loading={addingKeyword}
                disabled={!keywordInput.trim()}
                className="h-8 px-3 py-0 text-xs"
              >
                {!addingKeyword && <Plus className="w-3.5 h-3.5" aria-hidden="true" />}
                <span>Thêm từ khóa</span>
              </Button>
            </form>

            {previewKeywords.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5">
                {previewKeywords.map((kw) => (
                  <span
                    key={kw}
                    className="text-xs bg-surface3 border border-line text-ink-body rounded px-2 py-0.5 font-medium"
                  >
                    {kw}
                  </span>
                ))}
                {extraKeywordCount > 0 && (
                  <span className="text-xs text-muted">
                    +{formatNumber(extraKeywordCount)} từ khác
                  </span>
                )}
              </div>
            )}
          </div>
        </div>
      </Card>

      {/* Filter & Actions Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div
          role="group"
          aria-label="Lọc bản ghi đối chiếu"
          className="inline-flex flex-wrap items-center gap-1 bg-surface2 border border-line rounded-lg p-1"
        >
          {(
            [
              { id: 'all', label: `Tất cả (${stats.total})` },
              { id: 'changed', label: `Có sửa đổi (${stats.changed})` },
              { id: 'pending', label: `Chờ duyệt (${stats.pending})` },
              { id: 'wrong', label: `Sai nghĩa (${stats.wrong})` },
              { id: 'edited', label: `Đã sửa (${stats.edited})` },
            ] as Array<{ id: DiffFilter; label: string }>
          ).map((f) => {
            const active = filter === f.id;
            return (
              <button
                key={f.id}
                type="button"
                aria-pressed={active}
                onClick={() => setFilter(f.id)}
                className={`px-2.5 py-1 text-xs font-semibold rounded-md transition focus:outline-none focus:ring-2 focus:ring-focus ${
                  active
                    ? 'bg-surface text-ink border border-line shadow-sm'
                    : 'text-muted hover:text-ink border border-transparent'
                }`}
              >
                {f.label}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            loading={loading}
            onClick={() => void onRefresh()}
            className="h-8 px-3 py-0 text-xs"
          >
            {!loading && <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />}
            <span>Làm mới</span>
          </Button>
          <Button
            variant="secondary"
            disabled={traces.length === 0 || clearing}
            onClick={() => setConfirmClear(true)}
            className="h-8 px-3 py-0 text-xs"
          >
            <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Xoá log đối chiếu</span>
          </Button>
        </div>
      </div>

      {confirmClear && (
        <div
          role="region"
          aria-label="Xác nhận xoá log đối chiếu AI"
          className="bg-danger-bg border border-danger-border rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-3"
        >
          <div className="flex items-center gap-2 text-sm text-danger">
            <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>Xoá toàn bộ bản ghi đối chiếu trước/sau AI lưu cục bộ?</span>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              onClick={() => setConfirmClear(false)}
              className="h-8 px-3 py-0 text-xs"
            >
              Hủy
            </Button>
            <Button
              variant="destructive"
              loading={clearing}
              onClick={() => void handleConfirmClear()}
              className="h-8 px-3 py-0 text-xs"
            >
              <span>Xác nhận xoá</span>
            </Button>
          </div>
        </div>
      )}

      {/* Comparison Table or Honest Empty State */}
      {filtered.length === 0 ? (
        <Card>
          <div className="py-10 flex flex-col items-center justify-center text-center gap-2.5">
            <ShieldCheck className="w-9 h-9 text-muted" aria-hidden="true" />
            <p className="text-sm font-semibold text-ink">
              {traces.length === 0
                ? enabled
                  ? 'Chưa có câu ghi âm nào sau khi bật đối chiếu'
                  : 'Chế độ ghi đối chiếu đang tắt'
                : 'Không có bản ghi khớp bộ lọc hiện tại'}
            </p>
            <p className="text-xs text-muted max-w-md">
              {traces.length === 0
                ? enabled
                  ? 'Hãy đọc thử một câu qua micro ĐT hoặc PC để xem đối chiếu 6 chặng (STT → Từ điển → Dấu câu → AI → Thực tế chèn → Sửa tay).'
                  : 'Bật công tắc phía trên khi muốn kiểm tra chính xác AI đang thay đổi những từ nào. Không có dữ liệu giả lập.'
                : 'Thử chọn bộ lọc "Tất cả" để xem toàn bộ lịch sử đối chiếu đã lưu.'}
            </p>
            {traces.length === 0 && !enabled && (
              <Button
                variant="primary"
                loading={savingToggle}
                onClick={() => void onToggleEnabled(true)}
                className="h-8 px-3 py-0 text-xs mt-1"
              >
                <span>Bật ghi đối chiếu cục bộ</span>
              </Button>
            )}
          </div>
        </Card>
      ) : (
        <div className="bg-surface border border-line rounded-lg shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-surface2 border-b border-line text-xs font-semibold text-muted uppercase tracking-wider">
                  <th className="py-2.5 px-3 w-8" aria-label="Chi tiết" />
                  <th className="py-2.5 px-3 min-w-44">Trước AI</th>
                  <th className="py-2.5 px-3 min-w-44">Sau AI</th>
                  <th className="py-2.5 px-3 w-28">Đánh giá</th>
                  <th className="py-2.5 px-3 w-64">Thao tác</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle text-sm">
                {filtered.map(({ trace, pair, diff }) => {
                  const isExpanded = expandedId === trace.trace_id;
                  const isEditing = editingId === trace.trace_id;
                  const busy = busyTraceId === trace.trace_id;
                  const statusBadge = getStatusBadge(trace);
                  const decisionBadge = getDecisionLabel(trace.decision);
                  const glossaryOut = trace.after_glossary || trace.raw_text;
                  const hasPunct = Boolean(trace.after_punctuation);
                  const punctOut = hasPunct ? (trace.after_punctuation ?? '') : glossaryOut;

                  return (
                    <Fragment key={trace.trace_id}>
                      <tr
                        className={`align-top transition ${
                          isExpanded ? 'bg-selected' : 'hover:bg-surface2'
                        }`}
                      >
                        <td className="py-2.5 px-2">
                          <button
                            type="button"
                            aria-expanded={isExpanded}
                            aria-label={isExpanded ? 'Thu gọn chi tiết 6 chặng' : 'Xem chi tiết 6 chặng'}
                            onClick={() => setExpandedId(isExpanded ? null : trace.trace_id)}
                            className="w-6 h-6 rounded inline-flex items-center justify-center text-muted hover:text-ink hover:bg-surface3 focus:outline-none focus:ring-2 focus:ring-focus"
                          >
                            {isExpanded ? (
                              <ChevronDown className="w-4 h-4" aria-hidden="true" />
                            ) : (
                              <ChevronRight className="w-4 h-4" aria-hidden="true" />
                            )}
                          </button>
                        </td>

                        <td className="py-2.5 px-3">
                          <div className="whitespace-pre-wrap break-words text-ink-body leading-relaxed">
                            {renderSegments(diff.before, 'before')}
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5 mt-1.5 text-xs text-muted">
                            <span className="tabular-nums">{formatTimestamp(trace.timestamp)}</span>
                            <span>·</span>
                            <span>{trace.source === 'phone' ? 'ĐT' : 'PC'}</span>
                            <span>·</span>
                            <span>{APP_CLASS_LABELS[trace.app_class] ?? trace.app_class}</span>
                          </div>
                        </td>

                        <td className="py-2.5 px-3">
                          <div className="whitespace-pre-wrap break-words text-ink leading-relaxed">
                            {renderSegments(diff.after, 'after')}
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5 mt-1.5">
                            <Badge tone={pair.stageTone}>{pair.stageLabel}</Badge>
                            {diff.hasNewlineChange && (
                              <Badge tone="warning">Có xuống dòng ↵</Badge>
                            )}
                            {trace.tiny_ai_elapsed_ms && trace.tiny_ai_elapsed_ms > 0 ? (
                              <span className="text-xs text-muted tabular-nums">
                                AI: {Math.round(trace.tiny_ai_elapsed_ms)} ms
                              </span>
                            ) : null}
                          </div>
                        </td>

                        <td className="py-2.5 px-3">
                          <Badge tone={statusBadge.tone}>{statusBadge.label}</Badge>
                        </td>

                        <td className="py-2.5 px-3">
                          <div className="flex flex-wrap items-center gap-1">
                            <button
                              type="button"
                              disabled={busy || !enabled}
                              onClick={() =>
                                void onSubmitFeedback(trace.trace_id, {
                                  user_status: 'accepted',
                                })
                              }
                              className="h-7 px-2 rounded-md border border-control-border bg-surface hover:bg-success-bg hover:text-success hover:border-success-border disabled:opacity-50 text-xs font-semibold text-ink-body inline-flex items-center gap-1 focus:outline-none focus:ring-2 focus:ring-focus"
                            >
                              <Check className="w-3 h-3" aria-hidden="true" />
                              <span>Đúng</span>
                            </button>
                            <button
                              type="button"
                              disabled={busy || !enabled}
                              onClick={() =>
                                void onSubmitFeedback(trace.trace_id, {
                                  user_status: 'rejected_undo',
                                  feedback_reason: 'wrong_meaning',
                                })
                              }
                              className="h-7 px-2 rounded-md border border-control-border bg-surface hover:bg-danger-bg hover:text-danger hover:border-danger-border disabled:opacity-50 text-xs font-semibold text-ink-body inline-flex items-center gap-1 focus:outline-none focus:ring-2 focus:ring-focus"
                            >
                              <XCircle className="w-3 h-3" aria-hidden="true" />
                              <span>Sai nghĩa</span>
                            </button>
                            <button
                              type="button"
                              disabled={busy || !enabled}
                              onClick={() => handleStartEdit(trace)}
                              className="h-7 px-2 rounded-md border border-control-border bg-surface hover:bg-info-bg hover:text-info hover:border-info-border disabled:opacity-50 text-xs font-semibold text-ink-body inline-flex items-center gap-1 focus:outline-none focus:ring-2 focus:ring-focus"
                            >
                              <Edit3 className="w-3 h-3" aria-hidden="true" />
                              <span>Sửa lại</span>
                            </button>
                            <CopyButton
                              value={trace.raw_text}
                              label="Copy bản gốc"
                              compact={false}
                              className="h-7 px-2 text-xs"
                            />
                          </div>
                        </td>
                      </tr>

                      {isExpanded && (
                        <tr className="bg-surface2 border-t border-line">
                          <td colSpan={5} className="p-3.5 space-y-3">
                            {isEditing && (
                              <div className="bg-surface border border-info-border rounded-lg p-3 space-y-2">
                                <label
                                  htmlFor={`edit-${trace.trace_id}`}
                                  className="text-xs font-semibold text-ink block"
                                >
                                  Nhập câu đúng ý của bạn (giúp đo tỷ lệ sửa sai thực tế):
                                </label>
                                <textarea
                                  id={`edit-${trace.trace_id}`}
                                  rows={2}
                                  value={draftEdit}
                                  onChange={(e) => setDraftEdit(e.target.value)}
                                  className="w-full p-2 text-sm bg-surface2 text-ink border border-control-border rounded-md focus:outline-none focus:ring-2 focus:ring-focus"
                                />
                                <div className="flex items-center justify-end gap-2">
                                  <Button
                                    variant="secondary"
                                    onClick={() => {
                                      setEditingId(null);
                                      setDraftEdit('');
                                    }}
                                    className="h-7 px-2.5 py-0 text-xs"
                                  >
                                    <X className="w-3.5 h-3.5" aria-hidden="true" />
                                    <span>Hủy</span>
                                  </Button>
                                  <Button
                                    variant="primary"
                                    loading={busy}
                                    disabled={!draftEdit.trim()}
                                    onClick={() => void handleSaveEdit(trace.trace_id)}
                                    className="h-7 px-2.5 py-0 text-xs"
                                  >
                                    <Check className="w-3.5 h-3.5" aria-hidden="true" />
                                    <span>Lưu bản sửa</span>
                                  </Button>
                                </div>
                              </div>
                            )}

                            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                              {/* Stage 1 */}
                              <div className="bg-surface border border-line rounded-md p-2.5 space-y-1">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="text-xs font-semibold text-ink">1. STT ban đầu</span>
                                  <span className="text-xs text-muted font-mono">
                                    {trace.stt_model || 'stt'}
                                    {trace.stt_elapsed_ms
                                      ? ` · ${Math.round(trace.stt_elapsed_ms)}ms`
                                      : ''}
                                  </span>
                                </div>
                                <p className="text-xs text-ink-body whitespace-pre-wrap break-words">
                                  {trace.raw_text || '(trống)'}
                                </p>
                              </div>

                              {/* Stage 2 */}
                              <div className="bg-surface border border-line rounded-md p-2.5 space-y-1">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="text-xs font-semibold text-ink">2. Sau từ điển</span>
                                  <Badge
                                    tone={hasMeaningfulChange(trace.raw_text, glossaryOut) ? 'info' : 'idle'}
                                  >
                                    {hasMeaningfulChange(trace.raw_text, glossaryOut)
                                      ? 'Có thay đổi'
                                      : 'Không đổi'}
                                  </Badge>
                                </div>
                                <p className="text-xs text-ink-body whitespace-pre-wrap break-words">
                                  {renderSegments(
                                    computeWordDiff(trace.raw_text, glossaryOut).after,
                                    'after',
                                  )}
                                </p>
                              </div>

                              {/* Stage 3 */}
                              <div className="bg-surface border border-line rounded-md p-2.5 space-y-1">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="text-xs font-semibold text-ink">3. Sau dấu câu</span>
                                  {!hasPunct ? (
                                    <Badge tone="idle">Log cũ chưa tách</Badge>
                                  ) : (
                                    <Badge
                                      tone={hasMeaningfulChange(glossaryOut, punctOut) ? 'warning' : 'idle'}
                                    >
                                      {hasMeaningfulChange(glossaryOut, punctOut)
                                        ? 'Có thay đổi'
                                        : 'Không đổi'}
                                    </Badge>
                                  )}
                                </div>
                                <p className="text-xs text-ink-body whitespace-pre-wrap break-words">
                                  {!hasPunct
                                    ? '(Bản ghi này được lưu trước khi tách chặng dấu câu.)'
                                    : renderSegments(
                                        computeWordDiff(glossaryOut, punctOut).after,
                                        'after',
                                      )}
                                </p>
                              </div>

                              {/* Stage 4 */}
                              <div className="bg-surface border border-line rounded-md p-2.5 space-y-1">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="text-xs font-semibold text-ink">4. Sau AI hiệu chỉnh</span>
                                  <Badge
                                    tone={
                                      trace.tiny_ai_reject_reason
                                        ? 'warning'
                                        : trace.after_tiny_ai
                                          ? 'info'
                                          : 'idle'
                                    }
                                  >
                                    {trace.tiny_ai_mode === 'off'
                                      ? 'Tiny AI tắt'
                                      : trace.tiny_ai_reject_reason
                                        ? `Chặn: ${trace.tiny_ai_reject_reason}`
                                        : trace.after_tiny_ai
                                          ? 'Có sửa'
                                          : 'Không đổi'}
                                  </Badge>
                                </div>
                                <p className="text-xs text-ink-body whitespace-pre-wrap break-words">
                                  {trace.after_tiny_ai
                                    ? renderSegments(
                                        computeWordDiff(punctOut, trace.after_tiny_ai).after,
                                        'after',
                                      )
                                    : trace.tiny_ai_mode === 'off'
                                      ? '(Không chạy AI — giữ nguyên đầu ra trước đó.)'
                                      : '(AI không sửa đổi câu này.)'}
                                </p>
                                {trace.shadow_proposal && (
                                  <p className="text-xs text-info border-t border-line-subtle pt-1">
                                    Shadow đề xuất:{' '}
                                    {trace.shadow_proposal.would_abstain
                                      ? 'Bỏ qua (không đủ tin cậy)'
                                      : String(trace.shadow_proposal.candidate || '')}
                                  </p>
                                )}
                              </div>

                              {/* Stage 5 */}
                              <div className="bg-surface border border-line rounded-md p-2.5 space-y-1">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="text-xs font-semibold text-ink">5. Thực tế được chèn</span>
                                  <Badge tone={decisionBadge.tone}>{decisionBadge.label}</Badge>
                                </div>
                                <p className="text-xs text-ink-body whitespace-pre-wrap break-words">
                                  {trace.final_text || '(không có)'}
                                </p>
                              </div>

                              {/* Stage 6 */}
                              <div className="bg-surface border border-line rounded-md p-2.5 space-y-1">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="text-xs font-semibold text-ink">6. Người dùng sửa lại</span>
                                  <Badge tone={statusBadge.tone}>{statusBadge.label}</Badge>
                                </div>
                                <p className="text-xs text-ink-body whitespace-pre-wrap break-words">
                                  {trace.user_status === 'edited' && trace.user_edited
                                    ? trace.user_edited
                                    : trace.user_status === 'accepted'
                                      ? 'Đã xác nhận đúng ý.'
                                      : trace.user_status === 'rejected_undo'
                                        ? 'Đã đánh dấu sai nghĩa / hoàn tác.'
                                        : 'Chưa có phản hồi từ người dùng.'}
                                </p>
                              </div>
                            </div>

                            {/* Quick add keyword right from the trace root-cause drawer */}
                            <form
                              className="flex flex-wrap items-center gap-2 pt-1"
                              onSubmit={(e) => {
                                e.preventDefault();
                                void handleSubmitKeyword(drawerKeywordInput, setDrawerKeywordInput);
                              }}
                            >
                              <input
                                type="text"
                                value={drawerKeywordInput}
                                onChange={(e) => setDrawerKeywordInput(e.target.value)}
                                disabled={addingKeyword}
                                placeholder="Bổ sung từ khóa đúng từ câu này (vd: checklist, ETAP)..."
                                aria-label="Bổ sung từ khóa từ bản ghi này"
                                className="flex-1 min-w-48 h-7 px-2.5 text-xs bg-surface text-ink placeholder:text-muted border border-control-border rounded-md focus:outline-none focus:ring-2 focus:ring-focus"
                              />
                              <Button
                                type="submit"
                                variant="secondary"
                                loading={addingKeyword}
                                disabled={!drawerKeywordInput.trim()}
                                className="h-7 px-2.5 py-0 text-xs"
                              >
                                <Plus className="w-3 h-3" aria-hidden="true" />
                                <span>Thêm vào ngữ cảnh</span>
                              </Button>
                            </form>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
