import { useState } from 'react';
import {
  BatteryCharging,
  BatteryMedium,
  Cpu,
  Download,
  ExternalLink,
  FolderOpen,
  Lock,
  RotateCcw,
  Smartphone,
  Trash2,
} from 'lucide-react';
import { formatNumber } from '../../lib/format';
import type { UsageStatsSummary } from '../../types/api';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Card } from '../ui/Card';
import { CopyButton } from '../ui/CopyButton';
import { Dialog } from '../ui/Dialog';
import { Toggle } from '../ui/Toggle';

export interface SystemTabProps {
  stats: UsageStatsSummary;
  logPath: string;
  startupEnabled: boolean;
  unloadingAi: boolean;
  exportingCsv: boolean;
  resettingStats: boolean;
  updatingStartup: boolean;
  exportedCsvPath: string;
  onUnloadAi: () => Promise<void>;
  onExportCsv: () => Promise<void>;
  onResetStats: () => Promise<void>;
  onToggleStartup: (enabled: boolean) => Promise<void>;
  onOpenLog: () => Promise<void>;
  onOpenLogDir: () => Promise<void>;
}

function BatteryLine({
  pct,
  charging,
  drainPerHr,
  tempC,
}: {
  pct: number;
  charging: boolean;
  drainPerHr: number | null;
  tempC?: number | null;
}) {
  if (pct < 0) {
    return <span className="text-sm text-muted">Không có thông tin pin</span>;
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm text-ink-body tabular-nums">
      {charging ? (
        <BatteryCharging className="w-4 h-4 text-success shrink-0" aria-hidden="true" />
      ) : (
        <BatteryMedium
          className={`w-4 h-4 shrink-0 ${pct <= 20 ? 'text-danger' : 'text-muted'}`}
          aria-hidden="true"
        />
      )}
      <span className="font-semibold text-ink">{formatNumber(pct)}%</span>
      {charging && <Badge tone="success">Đang sạc</Badge>}
      {!charging && drainPerHr !== null && (
        <span className="text-xs text-muted">
          {formatNumber(drainPerHr, 1)}%/giờ
        </span>
      )}
      {tempC !== undefined && tempC !== null && (
        <span className="text-xs text-muted">{formatNumber(tempC, 1)}°C</span>
      )}
    </div>
  );
}

function RamBar({ pct }: { pct: number }) {
  const clamped = Math.max(0, Math.min(100, pct));
  const barTone =
    clamped >= 85 ? 'bg-danger-solid' : clamped >= 70 ? 'bg-warning' : 'bg-chart-primary';
  return (
    <div className="h-1.5 w-full rounded-full bg-surface3 overflow-hidden">
      <div
        className={`h-full rounded-full transition-all duration-200 ${barTone}`}
        style={{ width: `${clamped}%` }}
      />
    </div>
  );
}

export function SystemTab({
  stats,
  logPath,
  startupEnabled,
  unloadingAi,
  exportingCsv,
  resettingStats,
  updatingStartup,
  exportedCsvPath,
  onUnloadAi,
  onExportCsv,
  onResetStats,
  onToggleStartup,
  onOpenLog,
  onOpenLogDir,
}: SystemTabProps) {
  const [confirmResetOpen, setConfirmResetOpen] = useState(false);

  const series = stats.daily_series ?? [];
  const rawMax = Math.max(10, ...series.map((d) => d.words));
  const maxWords = Math.ceil(rawMax / 2) * 2;
  const totalSeriesWords = series.reduce((sum, d) => sum + d.words, 0);

  const plotLeft = 44;
  const plotRight = 388;
  const plotTop = 28;
  const plotBottom = 238;
  const plotW = plotRight - plotLeft;
  const plotH = plotBottom - plotTop;
  const plotMidY = plotTop + plotH / 2;

  const tableRows: Array<{ label: string; today: string; week: string; total: string }> = [
    {
      label: 'Tổng số từ',
      today: formatNumber(stats.today.total_words),
      week: formatNumber(stats.last_7_days.total_words),
      total: formatNumber(stats.all_time.total_words),
    },
    {
      label: 'Từ từ PC',
      today: formatNumber(stats.today.words_pc),
      week: formatNumber(stats.last_7_days.words_pc),
      total: formatNumber(stats.all_time.words_pc),
    },
    {
      label: 'Từ từ Điện thoại',
      today: formatNumber(stats.today.words_phone),
      week: formatNumber(stats.last_7_days.words_phone),
      total: formatNumber(stats.all_time.words_phone),
    },
    {
      label: 'Lượt đọc',
      today: formatNumber(stats.today.total_utterances),
      week: formatNumber(stats.last_7_days.total_utterances),
      total: formatNumber(stats.all_time.total_utterances),
    },
    {
      label: 'Thời gian ghi (giây)',
      today: formatNumber(stats.today.recording_seconds_total, 1),
      week: formatNumber(stats.last_7_days.recording_seconds_total, 1),
      total: formatNumber(stats.all_time.recording_seconds_total, 1),
    },
    {
      label: 'Lệnh giọng nói',
      today: formatNumber(stats.today.commands_count),
      week: formatNumber(stats.last_7_days.commands_count),
      total: formatNumber(stats.all_time.commands_count),
    },
    {
      label: 'Chỉnh sửa bằng AI',
      today: formatNumber(stats.today.ai_edits_count),
      week: formatNumber(stats.last_7_days.ai_edits_count),
      total: formatNumber(stats.all_time.ai_edits_count),
    },
    {
      label: 'Hoạt động (phút)',
      today: formatNumber(stats.today.active_minutes, 1),
      week: formatNumber(stats.last_7_days.active_minutes, 1),
      total: formatNumber(stats.all_time.active_minutes, 1),
    },
    {
      label: 'Kết nối ĐT (phút)',
      today: formatNumber(stats.today.connected_minutes, 1),
      week: formatNumber(stats.last_7_days.connected_minutes, 1),
      total: formatNumber(stats.all_time.connected_minutes, 1),
    },
    {
      label: 'Ước tính tiết kiệm (phút)',
      today: formatNumber(stats.today.estimated_minutes_saved, 1),
      week: formatNumber(stats.last_7_days.estimated_minutes_saved, 1),
      total: formatNumber(stats.all_time.estimated_minutes_saved, 1),
    },
  ];

  const handleConfirmReset = async () => {
    await onResetStats();
    setConfirmResetOpen(false);
  };

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-ink">Hệ thống &amp; Thống kê</h1>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card
          title="Máy tính (Laptop)"
          actions={
            <Button
              variant="secondary"
              loading={unloadingAi}
              onClick={() => void onUnloadAi()}
            >
              {!unloadingAi && <Cpu className="w-4 h-4" aria-hidden="true" />}
              <span>{unloadingAi ? 'Đang giải phóng…' : 'Giải phóng RAM AI'}</span>
            </Button>
          }
        >
          <div className="space-y-3">
            <div className="flex items-baseline justify-between">
              <span className="text-xs font-semibold text-muted uppercase tracking-wider">
                RAM tiến trình
              </span>
              <span className="text-sm font-semibold text-ink tabular-nums">
                {formatNumber(stats.laptop.app_ram_mb, 1)} MB
              </span>
            </div>

            <div className="space-y-1.5">
              <div className="flex items-baseline justify-between">
                <span className="text-xs font-semibold text-muted uppercase tracking-wider">
                  RAM hệ thống
                </span>
                <span className="text-xs text-ink-body tabular-nums">
                  {formatNumber(stats.laptop.sys_ram_used_gb, 1)} /{' '}
                  {formatNumber(stats.laptop.sys_ram_total_gb, 1)} GB (
                  {formatNumber(stats.laptop.sys_ram_used_pct, 0)}%)
                </span>
              </div>
              <RamBar pct={stats.laptop.sys_ram_used_pct} />
            </div>

            <div className="pt-2 border-t border-line-subtle flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-muted uppercase tracking-wider">
                Pin Laptop
              </span>
              {stats.laptop.has_battery ? (
                <BatteryLine
                  pct={stats.laptop.battery_pct}
                  charging={stats.laptop.charging}
                  drainPerHr={stats.laptop.battery_drain_per_hr}
                />
              ) : (
                <span className="text-sm text-muted">Nguồn điện trực tiếp</span>
              )}
            </div>
          </div>
        </Card>

        <Card
          title="Điện thoại"
          actions={
            <Badge tone={stats.phone.connected ? 'success' : 'idle'}>
              <Smartphone className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{stats.phone.connected ? 'Đã kết nối' : 'Ngoại tuyến'}</span>
            </Badge>
          }
        >
          {stats.phone.connected ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <span className="text-sm font-semibold text-ink truncate block">
                    {stats.phone.device_name || 'Điện thoại'}
                  </span>
                  <span className="text-xs text-muted">
                    {stats.phone.transport === 'bluetooth' ? 'Qua Bluetooth' : 'Qua Wi-Fi LAN'}
                  </span>
                </div>
                {stats.phone.screen_locked && (
                  <Badge tone="warning">
                    <Lock className="w-3 h-3" aria-hidden="true" />
                    <span>Đang khóa màn</span>
                  </Badge>
                )}
              </div>

              <div className="flex items-baseline justify-between">
                <span className="text-xs font-semibold text-muted uppercase tracking-wider">
                  RAM ứng dụng
                </span>
                <span className="text-sm font-semibold text-ink tabular-nums">
                  {formatNumber(stats.phone.app_ram_mb, 1)} MB
                </span>
              </div>

              <div className="space-y-1.5">
                <div className="flex items-baseline justify-between">
                  <span className="text-xs font-semibold text-muted uppercase tracking-wider">
                    RAM điện thoại
                  </span>
                  <span className="text-xs text-ink-body tabular-nums">
                    {formatNumber(stats.phone.sys_ram_used_gb, 1)} /{' '}
                    {formatNumber(stats.phone.sys_ram_total_gb, 1)} GB (
                    {formatNumber(stats.phone.sys_ram_used_pct, 0)}%)
                  </span>
                </div>
                <RamBar pct={stats.phone.sys_ram_used_pct} />
              </div>

              <div className="pt-2 border-t border-line-subtle flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-muted uppercase tracking-wider">
                  Pin ĐT
                </span>
                <BatteryLine
                  pct={stats.phone.battery_pct}
                  charging={stats.phone.charging}
                  drainPerHr={stats.phone.battery_drain_per_hr}
                  tempC={stats.phone.battery_temp_c}
                />
              </div>
            </div>
          ) : (
            <div className="py-6 flex flex-col items-center justify-center text-center gap-2">
              <Smartphone className="w-8 h-8 text-muted" aria-hidden="true" />
              <p className="text-sm text-muted">
                Kết nối điện thoại để theo dõi RAM, pin và nhiệt độ trực tiếp.
              </p>
            </div>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <div className="lg:col-span-7 bg-surface border border-line rounded-lg shadow-sm overflow-hidden flex flex-col">
          <div className="px-4 py-3 border-b border-line flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-ink">
              Bảng thống kê chi tiết (ROI so với gõ 40 WPM)
            </h2>
            <div className="flex items-center gap-2">
              <Button variant="secondary" loading={exportingCsv} onClick={() => void onExportCsv()}>
                {!exportingCsv && <Download className="w-4 h-4" aria-hidden="true" />}
                <span>{exportingCsv ? 'Đang xuất…' : 'Xuất CSV'}</span>
              </Button>
              <Button
                variant="secondary"
                disabled={resettingStats}
                onClick={() => setConfirmResetOpen(true)}
              >
                <RotateCcw className="w-4 h-4" aria-hidden="true" />
                <span>Đặt lại thống kê</span>
              </Button>
            </div>
          </div>

          {exportedCsvPath && (
            <div className="px-4 py-2 bg-success-bg border-b border-success-border flex items-center gap-2">
              <span className="text-xs text-success shrink-0">Đã xuất CSV:</span>
              <input
                readOnly
                value={exportedCsvPath}
                title={exportedCsvPath}
                aria-label="Đường dẫn tệp CSV đã xuất"
                className="w-full px-2 py-1 text-xs rounded border border-success-border bg-surface text-ink font-mono truncate focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
              />
              <CopyButton value={exportedCsvPath} label="đường dẫn CSV" />
            </div>
          )}

          <div className="overflow-x-auto flex-1">
            <table className="w-full border-collapse">
              <thead className="bg-surface2 border-b border-line">
                <tr>
                  <th
                    scope="col"
                    className="px-4 py-3 text-left text-xs font-semibold text-muted uppercase tracking-wider"
                  >
                    Chỉ số
                  </th>
                  <th
                    scope="col"
                    className="px-4 py-3 text-right text-xs font-semibold text-muted uppercase tracking-wider"
                  >
                    Hôm nay
                  </th>
                  <th
                    scope="col"
                    className="px-4 py-3 text-right text-xs font-semibold text-muted uppercase tracking-wider"
                  >
                    7 ngày qua
                  </th>
                  <th
                    scope="col"
                    className="px-4 py-3 text-right text-xs font-semibold text-muted uppercase tracking-wider"
                  >
                    Tổng cộng
                  </th>
                </tr>
              </thead>
              <tbody>
                {tableRows.map((row) => (
                  <tr key={row.label} className="hover:bg-surface2 transition">
                    <td className="px-4 py-2.5 text-sm text-ink-body border-b border-line-subtle">
                      {row.label}
                    </td>
                    <td className="px-4 py-2.5 text-sm text-ink border-b border-line-subtle text-right tabular-nums font-medium">
                      {row.today}
                    </td>
                    <td className="px-4 py-2.5 text-sm text-ink-body border-b border-line-subtle text-right tabular-nums">
                      {row.week}
                    </td>
                    <td className="px-4 py-2.5 text-sm text-ink-body border-b border-line-subtle text-right tabular-nums">
                      {row.total}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <Card className="lg:col-span-5 flex flex-col h-full" title="Số từ 7 ngày qua">
          <div className="flex flex-col flex-1 gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
              <div className="flex items-center gap-4">
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-sm bg-chart-primary inline-block" />
                  <span>Điện thoại</span>
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-sm bg-chart-secondary inline-block" />
                  <span>PC</span>
                </span>
              </div>
              <span className="tabular-nums font-medium text-ink-body">
                Tổng: {formatNumber(totalSeriesWords)} từ
              </span>
            </div>

            {series.length === 0 ? (
              <div className="flex-1 flex items-center justify-center min-h-[260px]">
                <p className="text-sm text-muted text-center">
                  Chưa có dữ liệu biểu đồ 7 ngày.
                </p>
              </div>
            ) : (
              <div className="flex-1 flex items-center justify-center min-h-[260px]">
                <svg
                  viewBox="0 0 400 280"
                  preserveAspectRatio="xMidYMid meet"
                  className="w-full h-full max-h-[380px]"
                  role="img"
                  aria-label="Biểu đồ cột số từ phiên âm trong 7 ngày qua"
                >
                  <line
                    x1={plotLeft}
                    y1={plotTop}
                    x2={plotRight}
                    y2={plotTop}
                    className="stroke-chart-grid"
                    strokeWidth="1"
                    strokeDasharray="3 3"
                  />
                  <line
                    x1={plotLeft}
                    y1={plotMidY}
                    x2={plotRight}
                    y2={plotMidY}
                    className="stroke-chart-grid"
                    strokeWidth="1"
                    strokeDasharray="3 3"
                  />
                  <line
                    x1={plotLeft}
                    y1={plotBottom}
                    x2={plotRight}
                    y2={plotBottom}
                    className="stroke-chart-grid"
                    strokeWidth="1.2"
                  />

                  <text
                    x={plotLeft - 8}
                    y={plotTop}
                    textAnchor="end"
                    dominantBaseline="middle"
                    className="fill-muted tabular-nums"
                    fontSize="11"
                  >
                    {formatNumber(maxWords)}
                  </text>
                  <text
                    x={plotLeft - 8}
                    y={plotMidY}
                    textAnchor="end"
                    dominantBaseline="middle"
                    className="fill-muted tabular-nums"
                    fontSize="11"
                  >
                    {formatNumber(maxWords / 2)}
                  </text>
                  <text
                    x={plotLeft - 8}
                    y={plotBottom}
                    textAnchor="end"
                    dominantBaseline="middle"
                    className="fill-muted tabular-nums"
                    fontSize="11"
                  >
                    0
                  </text>

                  {series.map((point, idx) => {
                    const slotW = plotW / Math.max(1, series.length);
                    const barW = Math.min(32, slotW - 14);
                    const cx = plotLeft + idx * slotW + slotW / 2;
                    const x = cx - barW / 2;
                    const phoneH = (point.words_phone / maxWords) * plotH;
                    const pcH = (point.words_pc / maxWords) * plotH;
                    const phoneY = plotBottom - phoneH;
                    const pcY = phoneY - pcH;
                    return (
                      <g key={point.date}>
                        <title>
                          {`${point.label}: ${formatNumber(point.words)} từ (ĐT: ${formatNumber(point.words_phone)}, PC: ${formatNumber(point.words_pc)})`}
                        </title>
                        {point.words_phone > 0 && (
                          <rect
                            x={x}
                            y={phoneY}
                            width={barW}
                            height={Math.max(2, phoneH)}
                            rx="2"
                            className="fill-chart-primary"
                          />
                        )}
                        {point.words_pc > 0 && (
                          <rect
                            x={x}
                            y={pcY}
                            width={barW}
                            height={Math.max(2, pcH)}
                            rx="2"
                            className="fill-chart-secondary"
                          />
                        )}
                        {point.words === 0 && (
                          <rect
                            x={x}
                            y={plotBottom - 3}
                            width={barW}
                            height={3}
                            rx="1"
                            className="fill-chart-grid"
                          />
                        )}
                        {point.words > 0 && (
                          <text
                            x={cx}
                            y={Math.max(14, pcY - 7)}
                            textAnchor="middle"
                            className="fill-muted tabular-nums"
                            fontSize="10.5"
                          >
                            {formatNumber(point.words)}
                          </text>
                        )}
                        <text
                          x={cx}
                          y={plotBottom + 20}
                          textAnchor="middle"
                          className="fill-muted tabular-nums"
                          fontSize="11"
                        >
                          {point.label}
                        </text>
                      </g>
                    );
                  })}
                </svg>
              </div>
            )}
          </div>
        </Card>
      </div>

      <Card title="Khởi động &amp; Nhật ký">
        <div className="space-y-3">
          <Toggle
            checked={startupEnabled}
            disabled={updatingStartup}
            onChange={(next) => void onToggleStartup(next)}
            label="Khởi động cùng Windows"
            description="Tự động mở PocketHID Desktop ở chế độ khay hệ thống khi đăng nhập."
          />

          <div className="pt-3 border-t border-line-subtle flex flex-wrap sm:flex-nowrap items-center gap-2">
            <label
              htmlFor="system-log-path"
              className="text-xs font-semibold text-muted uppercase tracking-wider shrink-0"
            >
              Nhật ký
            </label>
            <input
              id="system-log-path"
              readOnly
              value={logPath}
              title={logPath}
              className="flex-1 min-w-0 px-3 py-1.5 text-xs rounded-lg border border-control-border bg-surface2 text-ink font-mono truncate focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
            />
            <div className="flex items-center gap-2 shrink-0">
              <CopyButton value={logPath} label="đường dẫn nhật ký" />
              <Button variant="secondary" className="px-3 py-1.5" onClick={() => void onOpenLog()}>
                <ExternalLink className="w-4 h-4" aria-hidden="true" />
                <span>Mở nhật ký</span>
              </Button>
              <Button
                variant="secondary"
                className="px-3 py-1.5"
                onClick={() => void onOpenLogDir()}
              >
                <FolderOpen className="w-4 h-4" aria-hidden="true" />
                <span>Mở thư mục</span>
              </Button>
            </div>
          </div>
        </div>
      </Card>

      <Dialog
        open={confirmResetOpen}
        title="Đặt lại toàn bộ thống kê sử dụng?"
        onClose={() => setConfirmResetOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmResetOpen(false)}>
              Hủy
            </Button>
            <Button
              variant="destructive"
              loading={resettingStats}
              onClick={() => void handleConfirmReset()}
            >
              {!resettingStats && <Trash2 className="w-4 h-4" aria-hidden="true" />}
              <span>{resettingStats ? 'Đang đặt lại…' : 'Xác nhận đặt lại'}</span>
            </Button>
          </>
        }
      >
        <p className="text-sm text-ink-body leading-relaxed">
          Toàn bộ lịch sử số từ, thời gian hoạt động và ước tính tiết kiệm thời gian sẽ về 0.
          Hành động này không ảnh hưởng đến cài đặt hay lịch sử văn bản.
        </p>
      </Dialog>
    </div>
  );
}
