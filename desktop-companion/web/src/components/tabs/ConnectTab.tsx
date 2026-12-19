import { useState } from 'react';
import {
  Bluetooth,
  Eye,
  EyeOff,
  QrCode,
  RefreshCw,
  Smartphone,
  Wifi,
  WifiOff,
} from 'lucide-react';
import type { DesktopStatus, LanInfo, PairingMode, PairingPayload } from '../../types/api';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Card } from '../ui/Card';
import { CopyButton } from '../ui/CopyButton';
import { Dialog } from '../ui/Dialog';
import { ErrorBanner } from '../ui/ErrorBanner';
import { Toggle } from '../ui/Toggle';

export interface ConnectTabProps {
  status: DesktopStatus;
  lan: LanInfo;
  pairingMode: PairingMode;
  pairing: PairingPayload | null;
  pairingLoading: boolean;
  pairingError: string | null;
  lanBusy: boolean;
  rotating: boolean;
  onSelectMode: (mode: PairingMode) => void;
  onRetryPairing: () => void;
  onToggleLan: (enabled: boolean) => void;
  onRotateToken: () => Promise<void>;
}

export function ConnectTab({
  status,
  lan,
  pairingMode,
  pairing,
  pairingLoading,
  pairingError,
  lanBusy,
  rotating,
  onSelectMode,
  onRetryPairing,
  onToggleLan,
  onRotateToken,
}: ConnectTabProps) {
  const [showToken, setShowToken] = useState(false);
  const [confirmRotateOpen, setConfirmRotateOpen] = useState(false);

  const lanRunning = pairing?.lan_running ?? lan.lan_running ?? lan.running ?? false;
  const lanIp = pairing?.lan_ip || lan.lan_ip || lan.ip || '127.0.0.1';
  const lanPort = pairing?.lan_port || lan.lan_port || lan.port || 8765;
  const lanToken = pairing?.lan_token || lan.lan_token || lan.token || '';
  const ipPort = `${lanIp}:${lanPort}`;

  const handleConfirmRotate = async () => {
    await onRotateToken();
    setConfirmRotateOpen(false);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Kết nối thiết bị</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Ghép nối điện thoại Android hoặc iPhone Safari qua mã QR Bluetooth và Wi-Fi LAN.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone={status.bluetooth_bridge_running ? 'success' : 'idle'}>
            <Bluetooth className="w-3.5 h-3.5" aria-hidden="true" />
            <span>
              {status.bluetooth_bridge_running ? 'Bluetooth sẵn sàng' : 'Bluetooth tắt'}
            </span>
          </Badge>
          <Badge tone={lanRunning ? 'info' : 'idle'}>
            {lanRunning ? (
              <Wifi className="w-3.5 h-3.5" aria-hidden="true" />
            ) : (
              <WifiOff className="w-3.5 h-3.5" aria-hidden="true" />
            )}
            <span>{lanRunning ? 'Cầu LAN đang bật' : 'Cầu LAN tắt'}</span>
          </Badge>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <Card
          className="lg:col-span-5"
          title="Mã QR ghép nối"
          subtitle="Quét bằng camera ứng dụng PocketHID hoặc Safari trên iPhone."
        >
          <div className="space-y-4">
            <div
              className="grid grid-cols-2 gap-1 p-1 bg-slate-100 rounded-lg border border-slate-200"
              role="group"
              aria-label="Chọn nền tảng ghép nối"
            >
              <button
                type="button"
                aria-pressed={pairingMode === 'android'}
                onClick={() => onSelectMode('android')}
                className={`px-3 py-2 rounded-md text-sm font-medium transition inline-flex items-center justify-center gap-2 focus:outline-none focus:ring-2 focus:ring-blue-500 ${
                  pairingMode === 'android'
                    ? 'bg-white text-blue-700 shadow-sm border border-slate-200'
                    : 'text-slate-600 hover:text-slate-900 border border-transparent'
                }`}
              >
                <Smartphone className="w-4 h-4" aria-hidden="true" />
                <span>Android App</span>
              </button>
              <button
                type="button"
                aria-pressed={pairingMode === 'iphone'}
                onClick={() => onSelectMode('iphone')}
                className={`px-3 py-2 rounded-md text-sm font-medium transition inline-flex items-center justify-center gap-2 focus:outline-none focus:ring-2 focus:ring-blue-500 ${
                  pairingMode === 'iphone'
                    ? 'bg-white text-blue-700 shadow-sm border border-slate-200'
                    : 'text-slate-600 hover:text-slate-900 border border-transparent'
                }`}
              >
                <QrCode className="w-4 h-4" aria-hidden="true" />
                <span>iPhone Safari PWA</span>
              </button>
            </div>

            {pairingError ? (
              <ErrorBanner
                title="Không tạo được mã QR"
                message={pairingError}
                onRetry={onRetryPairing}
              />
            ) : pairingLoading && !pairing ? (
              <div className="flex flex-col items-center gap-3 py-4">
                <div className="w-48 h-48 bg-slate-100 animate-pulse rounded-lg" />
                <div className="h-4 w-48 bg-slate-100 animate-pulse rounded" />
              </div>
            ) : pairing && pairing.qr_png_base64 ? (
              <div className="flex flex-col items-center gap-3">
                <div className="bg-white border border-slate-200 rounded-lg p-3 shadow-sm">
                  <img
                    src={
                      pairing.qr_png_base64.startsWith('data:')
                        ? pairing.qr_png_base64
                        : `data:image/png;base64,${pairing.qr_png_base64}`
                    }
                    alt={
                      pairingMode === 'android'
                        ? 'Mã QR ghép nối ứng dụng Android PocketHID'
                        : 'Mã QR mở PocketHID PWA trên iPhone Safari'
                    }
                    className="w-48 h-48 qr-pixelated block"
                  />
                </div>
                <p className="text-xs text-slate-600 text-center leading-relaxed">
                  {pairing.hint}
                </p>
                {pairing.uri && (
                  <div className="w-full flex items-center gap-2">
                    <input
                      readOnly
                      value={pairing.uri}
                      title={pairing.uri}
                      aria-label="Liên kết ghép nối QR"
                      className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 bg-slate-50 text-slate-700 font-mono truncate focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                    />
                    <CopyButton value={pairing.uri} label="liên kết ghép nối" />
                  </div>
                )}
              </div>
            ) : (
              <div className="flex flex-col items-center justify-center py-8 text-center gap-3">
                <QrCode className="w-10 h-10 text-slate-400" aria-hidden="true" />
                <p className="text-sm text-slate-600">Chưa có dữ liệu mã QR ghép nối.</p>
                <Button variant="secondary" onClick={onRetryPairing}>
                  <RefreshCw className="w-4 h-4" aria-hidden="true" />
                  <span>Tải mã QR</span>
                </Button>
              </div>
            )}
          </div>
        </Card>

        <div className="lg:col-span-7 space-y-4">
          <Card
            title="Thông tin máy tính & Trạng thái"
            subtitle="Thiết bị hiện đang liên kết với PocketHID Desktop."
          >
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label
                  htmlFor="pc-name-field"
                  className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1"
                >
                  Tên máy tính
                </label>
                <input
                  id="pc-name-field"
                  readOnly
                  value={pairing?.pc_name || 'PocketHID PC'}
                  title={pairing?.pc_name || 'PocketHID PC'}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-slate-50 text-slate-900 font-mono truncate focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                />
              </div>

              <div>
                <label
                  htmlFor="bt-mac-field"
                  className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1"
                >
                  Địa chỉ Bluetooth MAC
                </label>
                <div className="flex gap-2">
                  <input
                    id="bt-mac-field"
                    readOnly
                    value={pairing?.bt_mac || 'Chưa phát hiện'}
                    title={pairing?.bt_mac || 'Chưa phát hiện'}
                    className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-slate-50 text-slate-900 font-mono truncate focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                  />
                  <CopyButton value={pairing?.bt_mac || ''} label="địa chỉ Bluetooth MAC" />
                </div>
              </div>
            </div>

            <div className="mt-4 pt-3 border-t border-slate-100 flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm text-slate-700">
                Điện thoại:{' '}
                <span className="font-semibold text-slate-900">
                  {status.phone_connected ? status.phone_device || 'Đã kết nối' : 'Chưa kết nối'}
                </span>
              </div>
              {status.phone_connected ? (
                <Badge tone={status.phone_transport === 'bluetooth' ? 'success' : 'info'}>
                  {status.phone_transport === 'bluetooth' ? (
                    <Bluetooth className="w-3.5 h-3.5" aria-hidden="true" />
                  ) : (
                    <Wifi className="w-3.5 h-3.5" aria-hidden="true" />
                  )}
                  <span>
                    {status.phone_transport === 'bluetooth' ? 'Kết nối Bluetooth' : 'Kết nối LAN'}
                  </span>
                </Badge>
              ) : (
                <Badge tone="idle">
                  <Smartphone className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Đang chờ thiết bị</span>
                </Badge>
              )}
            </div>
          </Card>

          <Card
            title="Cầu Wi-Fi LAN & Bảo mật Token"
            subtitle="Dùng khi Bluetooth không khả dụng hoặc kết nối iPhone Safari PWA."
          >
            <div className="space-y-4">
              <Toggle
                checked={lanRunning}
                disabled={lanBusy}
                onChange={onToggleLan}
                label="Bật cầu nối Wi-Fi LAN"
                description="Mở cổng HTTP nội bộ có xác thực token trong mạng LAN hiện tại."
              />

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label
                    htmlFor="lan-ip-port-field"
                    className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1"
                  >
                    Địa chỉ IP:Port
                  </label>
                  <div className="flex gap-2">
                    <input
                      id="lan-ip-port-field"
                      readOnly
                      value={ipPort}
                      title={ipPort}
                      className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-white text-slate-900 font-mono tabular-nums truncate focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                    />
                    <CopyButton value={ipPort} label="địa chỉ IP:Port" />
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="lan-token-field"
                    className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1"
                  >
                    Mã xác thực LAN (Token)
                  </label>
                  <div className="flex gap-2">
                    <input
                      id="lan-token-field"
                      type={showToken ? 'text' : 'password'}
                      readOnly
                      value={lanToken}
                      title={showToken ? lanToken : 'Đang ẩn token xác thực'}
                      className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-white text-slate-900 font-mono truncate focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                    />
                    <Button
                      variant="icon"
                      aria-label={showToken ? 'Ẩn token' : 'Hiện token'}
                      title={showToken ? 'Ẩn token' : 'Hiện token'}
                      onClick={() => setShowToken((prev) => !prev)}
                    >
                      {showToken ? (
                        <EyeOff className="w-4 h-4" aria-hidden="true" />
                      ) : (
                        <Eye className="w-4 h-4" aria-hidden="true" />
                      )}
                    </Button>
                    <CopyButton value={lanToken} label="token LAN" />
                  </div>
                </div>
              </div>

              <div className="pt-2 border-t border-slate-100 flex flex-wrap items-center justify-between gap-3">
                <p className="text-xs text-slate-500">
                  Xoay token sẽ vô hiệu hóa mã QR cũ và yêu cầu điện thoại quét lại.
                </p>
                <Button
                  variant="secondary"
                  loading={rotating}
                  onClick={() => setConfirmRotateOpen(true)}
                >
                  {!rotating && <RefreshCw className="w-4 h-4" aria-hidden="true" />}
                  <span>{rotating ? 'Đang xoay…' : 'Xoay QR & Token'}</span>
                </Button>
              </div>
            </div>
          </Card>
        </div>
      </div>

      <Dialog
        open={confirmRotateOpen}
        title="Xoay mã QR và Token LAN?"
        onClose={() => setConfirmRotateOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmRotateOpen(false)}>
              Hủy
            </Button>
            <Button
              variant="primary"
              loading={rotating}
              onClick={() => void handleConfirmRotate()}
            >
              <span>{rotating ? 'Đang xoay…' : 'Xác nhận xoay'}</span>
            </Button>
          </>
        }
      >
        <p className="text-sm text-slate-700 leading-relaxed">
          Mã token LAN hiện tại sẽ bị thay thế ngay lập tức. Các điện thoại đang kết nối qua Wi-Fi
          LAN sẽ cần quét lại mã QR mới để tiếp tục gửi âm thanh.
        </p>
      </Dialog>
    </div>
  );
}
