import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  History,
  Monitor,
  RefreshCw,
  Smartphone,
  Trash2,
} from 'lucide-react';
import { formatNumber, formatTimestamp } from '../../lib/format';
import type { TranscriptEntry } from '../../types/api';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Card } from '../ui/Card';
import { CopyButton } from '../ui/CopyButton';

export interface HistoryTabProps {
  items: TranscriptEntry[];
  refreshing: boolean;
  clearing: boolean;
  onRefresh: () => Promise<void>;
  onClear: () => Promise<void>;
}

export function HistoryTab({
  items,
  refreshing,
  clearing,
  onRefresh,
  onClear,
}: HistoryTabProps) {
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [confirmClear, setConfirmClear] = useState(false);

  useEffect(() => {
    if (selectedIndex >= items.length) {
      setSelectedIndex(0);
    }
  }, [items.length, selectedIndex]);

  const selected = items[selectedIndex] ?? null;

  const handleConfirmClear = async () => {
    await onClear();
    setConfirmClear(false);
    setSelectedIndex(0);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-ink">Lịch sử văn bản</h1>
          <p className="text-sm text-muted mt-0.5">
            Lưu cục bộ tối đa 30 đoạn văn bản đã phiên âm gần nhất (không lưu bản ghi âm).
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Badge tone="idle">
            <span className="tabular-nums">{formatNumber(items.length)}/30 đoạn</span>
          </Badge>
          <Button variant="secondary" loading={refreshing} onClick={() => void onRefresh()}>
            {!refreshing && <RefreshCw className="w-4 h-4" aria-hidden="true" />}
            <span>{refreshing ? 'Đang tải…' : 'Làm mới'}</span>
          </Button>
          <Button
            variant="secondary"
            disabled={items.length === 0 || clearing}
            onClick={() => setConfirmClear(true)}
          >
            <Trash2 className="w-4 h-4" aria-hidden="true" />
            <span>Xoá lịch sử</span>
          </Button>
        </div>
      </div>

      {confirmClear && (
        <div
          role="region"
          aria-label="Xác nhận xoá lịch sử văn bản"
          className="bg-danger-bg border border-danger-border rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-3"
        >
          <div className="flex items-center gap-2 text-sm text-danger">
            <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>Xoá vĩnh viễn toàn bộ văn bản đã phiên âm lưu cục bộ?</span>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="secondary" onClick={() => setConfirmClear(false)}>
              Hủy
            </Button>
            <Button
              variant="destructive"
              loading={clearing}
              onClick={() => void handleConfirmClear()}
            >
              <span>{clearing ? 'Đang xoá…' : 'Xác nhận xoá'}</span>
            </Button>
          </div>
        </div>
      )}

      {items.length === 0 ? (
        <Card>
          <div className="py-12 flex flex-col items-center justify-center text-center gap-3">
            <History className="w-10 h-10 text-muted" aria-hidden="true" />
            <div className="space-y-1">
              <p className="text-sm font-semibold text-ink">
                Chưa có văn bản đã phiên âm
              </p>
              <p className="text-sm text-muted">
                Mỗi lần ghi âm xong, văn bản sẽ được lưu cục bộ tại đây để tránh mất dữ liệu.
              </p>
            </div>
            <Button variant="secondary" loading={refreshing} onClick={() => void onRefresh()}>
              {!refreshing && <RefreshCw className="w-4 h-4" aria-hidden="true" />}
              <span>Làm mới danh sách</span>
            </Button>
          </div>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
          <div className="md:col-span-5 bg-surface border border-line rounded-lg shadow-sm overflow-hidden flex flex-col">
            <div className="bg-surface2 border-b border-line px-4 py-2.5 flex items-center justify-between">
              <span className="text-xs font-semibold text-muted uppercase tracking-wider">
                Danh sách gần nhất
              </span>
              <span className="text-xs text-muted tabular-nums">
                {formatNumber(items.length)} mục
              </span>
            </div>
            <div className="overflow-y-auto h-96 divide-y divide-line-subtle">
              {items.map((entry, idx) => {
                const isPhone = entry.source.toLowerCase() === 'phone';
                const active = idx === selectedIndex;
                return (
                  <button
                    key={`${entry.timestamp}-${idx}`}
                    type="button"
                    aria-current={active ? 'true' : undefined}
                    onClick={() => setSelectedIndex(idx)}
                    className={`w-full text-left px-4 py-3 transition block border-l-2 focus:outline-none focus:ring-2 focus:ring-inset focus:ring-focus ${
                      active
                        ? 'bg-selected border-primary'
                        : 'bg-surface border-transparent hover:bg-surface2'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <Badge tone={isPhone ? 'info' : 'idle'}>
                          {isPhone ? (
                            <Smartphone className="w-3 h-3" aria-hidden="true" />
                          ) : (
                            <Monitor className="w-3 h-3" aria-hidden="true" />
                          )}
                          <span>{isPhone ? 'ĐT' : 'PC'}</span>
                        </Badge>
                        {entry.unfocused_fallback && (
                          <Badge tone="warning">
                            <AlertTriangle className="w-3 h-3" aria-hidden="true" />
                            <span>Chưa đặt con trỏ</span>
                          </Badge>
                        )}
                      </div>
                      <span className="text-xs text-muted tabular-nums shrink-0">
                        {formatTimestamp(entry.timestamp)}
                      </span>
                    </div>
                    <p
                      className={`text-sm truncate ${
                        active ? 'text-selected-text font-medium' : 'text-ink-body'
                      }`}
                    >
                      {entry.text}
                    </p>
                  </button>
                );
              })}
            </div>
          </div>

          <Card
            className="md:col-span-7 flex flex-col"
            title="Nội dung văn bản đã phiên âm"
            subtitle={
              selected
                ? `${formatTimestamp(selected.timestamp)} · ${formatNumber(selected.char_count || selected.text.length)} ký tự`
                : undefined
            }
            actions={
              selected ? (
                <CopyButton value={selected.text} label="Chép văn bản" compact={false} />
              ) : undefined
            }
          >
            {selected && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={selected.source.toLowerCase() === 'phone' ? 'info' : 'idle'}>
                    {selected.source.toLowerCase() === 'phone' ? (
                      <Smartphone className="w-3.5 h-3.5" aria-hidden="true" />
                    ) : (
                      <Monitor className="w-3.5 h-3.5" aria-hidden="true" />
                    )}
                    <span>
                      {selected.source.toLowerCase() === 'phone' ? 'Nguồn: Điện thoại' : 'Nguồn: PC'}
                    </span>
                  </Badge>
                  {selected.unfocused_fallback && (
                    <Badge tone="warning">
                      <AlertTriangle className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>Không có ô nhập đang focus — đã lưu chống mất chữ</span>
                    </Badge>
                  )}
                  {selected.window_title && (
                    <span
                      className="text-xs font-mono text-muted bg-surface3 border border-line rounded px-2 py-0.5 truncate"
                      title={selected.window_title}
                    >
                      {selected.window_title}
                    </span>
                  )}
                </div>

                <div className="bg-surface2 border border-line rounded-lg p-4 h-72 overflow-y-auto">
                  <p className="text-sm text-ink whitespace-pre-wrap break-words leading-relaxed">
                    {selected.text}
                  </p>
                </div>
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
