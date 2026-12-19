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
    return <span className="text-sm text-slate-500">Không có thông tin pin</span>;
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm text-slate-700 tabular-nums">
      {charging ? (
        <BatteryCharging className="w-4 h-4 text-emerald-700 shrink-0" aria-hidden="true" />
      ) : (
        <BatteryMedium
          className={`w-4 h-4 shrink-0 ${pct <= 20 ? 'text-red-700' : 'text-slate-600'}`}
          aria-hidden="true"
        />
      )}
      <span className="font-semibold text-slate-900">{formatNumber(pct)}%</span>
      {charging && <Badge tone="success">Đang sạc</Badge>}
      {!charging && drainPerHr !== null && (
        <span className="text-xs text-slate-500">
          {formatNumber(drainPerHr, 1)}%/giờ
        </span>
      )}
      {tempC !== undefined && tempC !== null && (
        <span className="text-xs text-slate-500">{formatNumber(tempC, 1)}°C</span>
      )}
    </div>
  );
}

function RamBar({ pct }: { pct: number }) {
  const clamped = Math.max(0, Math.min(100, pct));
  const barTone = clamped >= 85 ? 'bg-red-600' : clamped >= 70 ? 'bg-amber-600' : 'bg-blue-600';
  return (
    <div className="h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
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
  const maxWords = Math.max(10, ...series.map((d) => d.words));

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
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Hệ thống &amp; Thống kê</h1>
        <p className="text-sm text-slate-500 mt-0.5">
          Theo dõi RAM, pin, hiệu quả tiết kiệm thời gian và quản lý nhật ký ứng dụng.
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card
          title="Máy tính (Laptop)"
          subtitle="Bộ nhớ tiến trình PocketHID và pin hệ thống."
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
              <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                RAM tiến trình
              </span>
              <span className="text-sm font-semibold text-slate-900 tabular-nums">
                {formatNumber(stats.laptop.app_ram_mb, 1)} MB
              </span>
            </div>

            <div className="space-y-1.5">
              <div className="flex items-baseline justify-between">
                <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                  RAM hệ thống
                </span>
                <span className="text-xs text-slate-700 tabular-nums">
                  {formatNumber(stats.laptop.sys_ram_used_gb, 1)} /{' '}
                  {formatNumber(stats.laptop.sys_ram_total_gb, 1)} GB (
                  {formatNumber(stats.laptop.sys_ram_used_pct, 0)}%)
                </span>
              </div>
              <RamBar pct={stats.laptop.sys_ram_used_pct} />
            </div>

            <div className="pt-2 border-t border-slate-100 flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                Pin Laptop
              </span>
              {stats.laptop.has_battery ? (
                <BatteryLine
                  pct={stats.laptop.battery_pct}
                  charging={stats.laptop.charging}
                  drainPerHr={stats.laptop.battery_drain_per_hr}
                />
              ) : (
                <span className="text-sm text-slate-500">Nguồn điện trực tiếp</span>
              )}
            </div>
          </div>
        </Card>

        <Card
          title="Điện thoại"
          subtitle="Số liệu trực tiếp gửi về từ thiết bị đã kết nối."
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
                <span className="text-sm font-semibold text-slate-900 truncate">
                  {stats.phone.device_name || 'Điện thoại'}
                </span>
                <div className="flex items-center gap-1.5">
                  {stats.phone.screen_locked && (
                    <Badge tone="warning">
                      <Lock className="w-3 h-3" aria-hidden="true" />
                      <span>Đang khóa màn</span>
                    </Badge>
                  )}
                  <Badge tone="info">
                    <span>
                      {stats.phone.transport === 'bluetooth' ? 'Bluetooth' : 'LAN'}
                    </span>
                  </Badge>
                </div>
              </div>

              <div className="flex items-baseline justify-between">
                <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                  RAM ứng dụng
                </span>
                <span className="text-sm font-semibold text-slate-900 tabular-nums">
                  {formatNumber(stats.phone.app_ram_mb, 1)} MB
                </span>
              </div>

              <div className="space-y-1.5">
                <div className="flex items-baseline justify-between">
                  <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                    RAM điện thoại
                  </span>
                  <span className="text-xs text-slate-700 tabular-nums">
                    {formatNumber(stats.phone.sys_ram_used_gb, 1)} /{' '}
                    {formatNumber(stats.phone.sys_ram_total_gb, 1)} GB (
                    {formatNumber(stats.phone.sys_ram_used_pct, 0)}%)
                  </span>
                </div>
                <RamBar pct={stats.phone.sys_ram_used_pct} />
              </div>

              <div className="pt-2 border-t border-slate-100 flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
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
              <Smartphone className="w-8 h-8 text-slate-400" aria-hidden="true" />
              <p className="text-sm text-slate-600">
                Kết nối điện thoại để theo dõi RAM, pin và nhiệt độ trực tiếp.
              </p>
            </div>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Card>
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider block">
            Tiết kiệm hôm nay
          </span>
          <p className="text-2xl font-bold text-slate-900 tabular-nums mt-1">
            {formatNumber(stats.today.estimated_minutes_saved, 1)}{' '}
            <span className="text-xs font-medium text-slate-500">phút</span>
          </p>
        </Card>
        <Card>
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider block">
            Tổng từ hôm nay
          </span>
          <p className="text-2xl font-bold text-slate-900 tabular-nums mt-1">
            {formatNumber(stats.today.total_words)}
          </p>
        </Card>
        <Card>
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider block">
            Lệnh giọng nói (7 ngày)
          </span>
          <p className="text-2xl font-bold text-slate-900 tabular-nums mt-1">
            {formatNumber(stats.last_7_days.commands_count)}
          </p>
        </Card>
        <Card>
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider block">
            Tiết kiệm tổng cộng
          </span>
          <p className="text-2xl font-bold text-slate-900 tabular-nums mt-1">
            {formatNumber(stats.all_time.estimated_minutes_saved, 1)}{' '}
            <span className="text-xs font-medium text-slate-500">phút</span>
          </p>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 bg-white border border-slate-200 rounded-lg shadow-sm overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Bảng thống kê chi tiết (ROI so với gõ 40 WPM)
              </h2>
            </div>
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
            <div className="px-4 py-2 bg-emerald-50 border-b border-emerald-200 flex items-center gap-2">
              <span className="text-xs text-emerald-700 shrink-0">Đã xuất CSV:</span>
              <input
                readOnly
                value={exportedCsvPath}
                title={exportedCsvPath}
                aria-label="Đường dẫn tệp CSV đã xuất"
                className="w-full px-2 py-1 text-xs rounded border border-emerald-200 bg-white text-slate-900 font-mono truncate focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
              />
              <CopyButton value={exportedCsvPath} label="đường dẫn CSV" />
            </div>
          )}

          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead className="bg-slate-50 border-b border-slate-200">
                <tr>
                  <th
                    scope="col"
                    className="px-4 py-3 text-left text-xs font-semibold text-slate-500 uppercase tracking-wider"
                  >
                    Chỉ số
                  </th>
                  <th
                    scope="col"
                    className="px-4 py-3 text-right text-xs font-semibold text-slate-500 uppercase tracking-wider"
                  >
                    Hôm nay
                  </th>
                  <th
                    scope="col"
                    className="px-4 py-3 text-right text-xs font-semibold text-slate-500 uppercase tracking-wider"
                  >
                    7 ngày qua
                  </th>
                  <th
                    scope="col"
                    className="px-4 py-3 text-right text-xs font-semibold text-slate-500 uppercase tracking-wider"
                  >
                    Tổng cộng
                  </th>
                </tr>
              </thead>
              <tbody>
                {tableRows.map((row) => (
                  <tr key={row.label} className="hover:bg-slate-50 transition">
                    <td className="px-4 py-2.5 text-sm text-slate-700 border-b border-slate-100">
                      {row.label}
                    </td>
                    <td className="px-4 py-2.5 text-sm text-slate-900 border-b border-slate-100 text-right tabular-nums font-medium">
                      {row.today}
                    </td>
                    <td className="px-4 py-2.5 text-sm text-slate-700 border-b border-slate-100 text-right tabular-nums">
                      {row.week}
                    </td>
                    <td className="px-4 py-2.5 text-sm text-slate-700 border-b border-slate-100 text-right tabular-nums">
                      {row.total}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <Card
          className="lg:col-span-5 flex flex-col justify-between"
          title="Số từ 7 ngày qua"
          subtitle="Phân tách giữa micro Điện thoại và micro PC."
        >
          <div className="space-y-4">
            <div className="flex items-center gap-4 text-xs text-slate-600">
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-sm bg-blue-600 inline-block" />
                <span>Điện thoại</span>
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-sm bg-slate-400 inline-block" />
                <span>PC</span>
              </span>
            </div>

            {series.length === 0 ? (
              <p className="text-sm text-slate-500 py-12 text-center">
                Chưa có dữ liệu biểu đồ 7 ngày.
              </p>
            ) : (
              <svg
                viewBox="0 0 360 190"
                className="w-full h-48"
                role="img"
                aria-label="Biểu đồ cột số từ phiên âm trong 7 ngày qua"
              >
                <line x1="12" y1="150" x2="348" y2="150" className="stroke-slate-200" strokeWidth="1" />
                <line x1="12" y1="90" x2="348" y2="90" className="stroke-slate-100" strokeWidth="1" />
                <line x1="12" y1="30" x2="348" y2="30" className="stroke-slate-100" strokeWidth="1" />
                {series.map((point, idx) => {
                  const slotW = 336 / Math.max(1, series.length);
                  const barW = Math.min(28, slotW - 14);
                  const cx = 12 + idx * slotW + slotW / 2;
                  const x = cx - barW / 2;
                  const chartH = 120;
                  const phoneH = (point.words_phone / maxWords) * chartH;
                  const pcH = (point.words_pc / maxWords) * chartH;
                  const phoneY = 150 - phoneH;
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
                          className="fill-blue-600"
                        />
                      )}
                      {point.words_pc > 0 && (
                        <rect
                          x={x}
                          y={pcY}
                          width={barW}
                          height={Math.max(2, pcH)}
                          rx="2"
                          className="fill-slate-400"
                        />
                      )}
                      {point.words === 0 && (
                        <rect
                          x={x}
                          y={148}
                          width={barW}
                          height={2}
                          rx="1"
                          className="fill-slate-200"
                        />
                      )}
                      <text
                        x={cx}
                        y={Math.max(16, pcY - 6)}
                        textAnchor="middle"
                        className="fill-slate-500 text-xs tabular-nums"
                        fontSize="10"
                      >
                        {point.words > 0 ? formatNumber(point.words) : ''}
                      </text>
                      <text
                        x={cx}
                        y={170}
                        textAnchor="middle"
                        className="fill-slate-500 tabular-nums"
                        fontSize="11"
                      >
                        {point.label}
                      </text>
                    </g>
                  );
                })}
              </svg>
            )}
          </div>
        </Card>
      </div>

      <Card
        title="Khởi động &amp; Nhật ký"
        subtitle="Thiết lập chạy cùng Windows và mở nhanh tệp nhật ký chẩn đoán."
      >
        <div className="space-y-4">
          <Toggle
            checked={startupEnabled}
            disabled={updatingStartup}
            onChange={(next) => void onToggleStartup(next)}
            label="Khởi động cùng Windows"
            description="Tự động mở PocketHID Desktop ở chế độ khay hệ thống khi đăng nhập."
          />

          <div className="pt-2 border-t border-slate-100">
            <label
              htmlFor="system-log-path"
              className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1"
            >
              Đường dẫn tệp nhật ký
            </label>
            <div className="flex flex-wrap sm:flex-nowrap items-center gap-2">
              <input
                id="system-log-path"
                readOnly
                value={logPath}
                title={logPath}
                className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-white text-slate-900 font-mono truncate focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
              />
              <CopyButton value={logPath} label="đường dẫn nhật ký" />
              <Button variant="secondary" className="shrink-0" onClick={() => void onOpenLog()}>
                <ExternalLink className="w-4 h-4" aria-hidden="true" />
                <span>Mở nhật ký</span>
              </Button>
              <Button variant="secondary" className="shrink-0" onClick={() => void onOpenLogDir()}>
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
        <p className="text-sm text-slate-700 leading-relaxed">
          Toàn bộ lịch sử số từ, thời gian hoạt động và ước tính tiết kiệm thời gian sẽ về 0.
          Hành động này không ảnh hưởng đến cài đặt hay lịch sử văn bản.
        </p>
      </Dialog>
    </div>
  );
}
