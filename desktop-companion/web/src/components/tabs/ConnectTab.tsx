import { useId, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  Eye,
  EyeOff,
  Mic,
  Monitor,
  QrCode,
  RefreshCw,
  Smartphone,
} from 'lucide-react';
import type { DesktopStatus, LanInfo, MicSource, PairingMode, PairingPayload } from '../../types/api';
import { Button } from '../ui/Button';
import { Card } from '../ui/Card';
import { CopyButton } from '../ui/CopyButton';
import { Dialog } from '../ui/Dialog';
import { ErrorBanner } from '../ui/ErrorBanner';
import { Toggle } from '../ui/Toggle';

function maskTokenInUri(uri: string): string {
  return uri.replace(/([?#&]token=)([^&#]+)/gi, '$1••••••••••••');
}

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
  onOpenVoiceTab?: () => void;
}

const MIC_SOURCE_LABELS: Record<MicSource, string> = {
  auto: 'Tự động (ưu tiên ĐT)',
  phone: 'Chỉ Mic điện thoại',
  pc: 'Chỉ Mic máy tính',
};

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
  onOpenVoiceTab,
}: ConnectTabProps) {
  const [showToken, setShowToken] = useState(false);
  const [confirmRotateOpen, setConfirmRotateOpen] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [qrOpenWhenConnected, setQrOpenWhenConnected] = useState(false);

  const advancedPanelId = useId();
  const qrPanelId = useId();

  const lanRunning = pairing?.lan_running ?? lan.lan_running ?? lan.running ?? false;
  const lanIp = pairing?.lan_ip || lan.lan_ip || lan.ip || '127.0.0.1';
  const lanPort = pairing?.lan_port || lan.lan_port || lan.port || 8765;
  const lanToken = pairing?.lan_token || lan.lan_token || lan.token || '';
  const ipPort = `${lanIp}:${lanPort}`;

  const activeCaptureLabel =
    status.active_source === 'phone' && status.phone_connected
      ? 'Mic điện thoại'
      : 'Mic máy tính';
  const transportText =
    status.phone_transport === 'bluetooth' ? 'qua Bluetooth' : 'qua Wi-Fi LAN';

  const handleConfirmRotate = async () => {
    await onRotateToken();
    setConfirmRotateOpen(false);
  };

  const qrContent = (
    <div className="space-y-4">
      <div
        className="grid grid-cols-2 gap-1 p-1 bg-surface3 rounded-lg border border-line"
        role="group"
        aria-label="Chọn nền tảng ghép nối"
      >
        <button
          type="button"
          aria-pressed={pairingMode === 'android'}
          onClick={() => onSelectMode('android')}
          className={`px-3 py-2 rounded-md text-sm font-medium transition inline-flex items-center justify-center gap-2 focus:outline-none focus:ring-2 focus:ring-focus ${
            pairingMode === 'android'
              ? 'bg-selected text-selected-text shadow-sm border border-selected-border font-semibold'
              : 'text-muted hover:text-ink border border-transparent'
          }`}
        >
          <Smartphone className="w-4 h-4" aria-hidden="true" />
          <span>Android App</span>
        </button>
        <button
          type="button"
          aria-pressed={pairingMode === 'iphone'}
          onClick={() => onSelectMode('iphone')}
          className={`px-3 py-2 rounded-md text-sm font-medium transition inline-flex items-center justify-center gap-2 focus:outline-none focus:ring-2 focus:ring-focus ${
            pairingMode === 'iphone'
              ? 'bg-selected text-selected-text shadow-sm border border-selected-border font-semibold'
              : 'text-muted hover:text-ink border border-transparent'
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
          <div className="w-48 h-48 bg-surface3 animate-pulse rounded-lg" />
          <div className="h-4 w-48 bg-surface3 animate-pulse rounded" />
        </div>
      ) : pairing && pairing.qr_png_base64 ? (
        <div className="flex flex-col items-center gap-3">
          <div className="bg-qr-bg border border-line rounded-lg p-3 shadow-sm">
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
          <p className="text-xs text-muted text-center leading-relaxed max-w-md">
            {pairing.hint}
          </p>
          {pairing.uri && (
            <div className="w-full flex items-center gap-2">
              <input
                readOnly
                value={showToken ? pairing.uri : maskTokenInUri(pairing.uri)}
                title={showToken ? pairing.uri : maskTokenInUri(pairing.uri)}
                aria-label="Liên kết ghép nối QR"
                className="w-full px-3 py-2 text-xs rounded-lg border border-control-border bg-surface2 text-ink-body font-mono truncate focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
              />
              <button
                type="button"
                aria-label={showToken ? 'Ẩn token trong liên kết' : 'Hiện token trong liên kết'}
                onClick={() => setShowToken((prev) => !prev)}
                className="w-8 h-8 rounded-md border border-control-border bg-surface hover:bg-surface2 flex items-center justify-center text-ink-body hover:text-ink transition shrink-0 focus:outline-none focus:ring-2 focus:ring-focus"
              >
                {showToken ? (
                  <EyeOff className="w-4 h-4" aria-hidden="true" />
                ) : (
                  <Eye className="w-4 h-4" aria-hidden="true" />
                )}
              </button>
              <CopyButton value={pairing.uri} label="liên kết ghép nối" />
            </div>
          )}
        </div>
      ) : (
        <div className="flex flex-col items-center justify-center py-8 text-center gap-3">
          <QrCode className="w-10 h-10 text-muted" aria-hidden="true" />
          <p className="text-sm text-muted">Chưa có dữ liệu mã QR ghép nối.</p>
          <Button variant="secondary" onClick={onRetryPairing}>
            <RefreshCw className="w-4 h-4" aria-hidden="true" />
            <span>Tải mã QR</span>
          </Button>
        </div>
      )}
    </div>
  );

  const advancedSection = (
    <section className="bg-surface border border-line rounded-lg shadow-sm overflow-hidden">
      <button
        type="button"
        aria-expanded={advancedOpen}
        aria-controls={advancedPanelId}
        onClick={() => setAdvancedOpen((prev) => !prev)}
        className="w-full px-4 py-3 flex items-center justify-between gap-3 text-left hover:bg-surface2 transition focus:outline-none focus:ring-2 focus:ring-inset focus:ring-focus"
      >
        <div className="min-w-0">
          <span className="text-sm font-semibold text-ink block">
            Cấu hình nâng cao (MAC, IP, Token)
          </span>
          <span className="text-xs text-muted">
            Địa chỉ Bluetooth MAC, cầu Wi-Fi LAN, mã xác thực và xoay token.
          </span>
        </div>
        <ChevronDown
          className={`w-4 h-4 text-muted shrink-0 transition-transform duration-150 ${advancedOpen ? 'rotate-180' : ''}`}
          aria-hidden="true"
        />
      </button>

      {advancedOpen && (
        <div id={advancedPanelId} className="px-4 pb-4 pt-3 border-t border-line-subtle space-y-4">
          {status.phone_connected && (
            <div className="pb-3 border-b border-line-subtle">
              <Toggle
                checked={lanRunning}
                disabled={lanBusy}
                onChange={onToggleLan}
                label="Bật cầu nối Wi-Fi LAN"
                description="Mở cổng HTTP nội bộ có xác thực token trong mạng LAN hiện tại."
              />
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div>
              <label
                htmlFor="bt-mac-field"
                className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
              >
                Địa chỉ Bluetooth MAC
              </label>
              <div className="flex gap-2">
                <input
                  id="bt-mac-field"
                  readOnly
                  value={pairing?.bt_mac || 'Chưa phát hiện'}
                  title={pairing?.bt_mac || 'Chưa phát hiện'}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface2 text-ink font-mono truncate focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
                />
                <CopyButton value={pairing?.bt_mac || ''} label="địa chỉ Bluetooth MAC" />
              </div>
            </div>

            <div>
              <label
                htmlFor="lan-ip-port-field"
                className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
              >
                Wi-Fi LAN IP:Port
              </label>
              <div className="flex gap-2">
                <input
                  id="lan-ip-port-field"
                  readOnly
                  value={ipPort}
                  title={ipPort}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink font-mono tabular-nums truncate focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
                />
                <CopyButton value={ipPort} label="địa chỉ IP:Port" />
              </div>
            </div>

            <div>
              <label
                htmlFor="lan-token-field"
                className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
              >
                Token xác thực LAN
              </label>
              <div className="flex gap-2">
                <input
                  id="lan-token-field"
                  type={showToken ? 'text' : 'password'}
                  readOnly
                  value={lanToken}
                  title={showToken ? lanToken : 'Đang ẩn token xác thực'}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink font-mono truncate focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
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

          <div className="pt-3 border-t border-line-subtle flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-muted">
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
      )}
    </section>
  );

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-bold text-ink">Kết nối thiết bị</h1>
        {!status.phone_connected && (
          <p className="text-sm text-muted mt-0.5">
            Quét mã QR bằng ứng dụng PocketHID hoặc Safari trên iPhone để ghép nối với máy tính.
          </p>
        )}
      </div>

      {!status.bluetooth_bridge_running && (
        <div
          role="alert"
          className="bg-warning-bg border border-warning-border rounded-lg px-4 py-2.5 flex items-center gap-2 text-sm text-warning"
        >
          <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>Cầu Bluetooth đang tắt — hãy bật Wi-Fi LAN hoặc kiểm tra bộ thu Bluetooth trên PC.</span>
        </div>
      )}

      {status.phone_connected ? (
        <div className="space-y-4">
          <Card
            title="Thiết bị đang kết nối"
            actions={
              <Button
                variant="secondary"
                aria-expanded={qrOpenWhenConnected}
                aria-controls={qrPanelId}
                onClick={() => setQrOpenWhenConnected((prev) => !prev)}
              >
                <QrCode className="w-4 h-4" aria-hidden="true" />
                <span>{qrOpenWhenConnected ? 'Ẩn mã QR' : 'Đổi / thêm thiết bị'}</span>
              </Button>
            }
          >
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="flex items-start gap-3">
                <div className="w-10 h-10 rounded-lg bg-selected text-selected-text border border-selected-border flex items-center justify-center shrink-0">
                  <Smartphone className="w-5 h-5" aria-hidden="true" />
                </div>
                <div className="min-w-0">
                  <span className="text-xs font-semibold text-muted uppercase tracking-wider block">
                    Điện thoại
                  </span>
                  <p className="text-sm font-semibold text-ink truncate mt-0.5">
                    {status.phone_device || 'Điện thoại đã kết nối'}
                  </p>
                  <p className="text-xs text-muted mt-0.5">Liên kết {transportText}</p>
                </div>
              </div>

              <div className="flex items-start gap-3">
                <div className="w-10 h-10 rounded-lg bg-surface3 text-ink-body border border-line flex items-center justify-center shrink-0">
                  <Monitor className="w-5 h-5" aria-hidden="true" />
                </div>
                <div className="min-w-0">
                  <span className="text-xs font-semibold text-muted uppercase tracking-wider block">
                    Máy tính nhận
                  </span>
                  <p className="text-sm font-semibold text-ink font-mono truncate mt-0.5">
                    {pairing?.pc_name || 'PocketHID PC'}
                  </p>
                  <p className="text-xs text-muted mt-0.5">
                    Cầu LAN: {lanRunning ? 'Đang bật' : 'Đang tắt'}
                  </p>
                </div>
              </div>

              <div className="flex items-start gap-3">
                <div className="w-10 h-10 rounded-lg bg-surface3 text-ink-body border border-line flex items-center justify-center shrink-0">
                  <Mic className="w-5 h-5" aria-hidden="true" />
                </div>
                <div className="min-w-0">
                  <span className="text-xs font-semibold text-muted uppercase tracking-wider block">
                    Nguồn micro
                  </span>
                  <p className="text-sm font-semibold text-ink mt-0.5">
                    {activeCaptureLabel}
                  </p>
                  <div className="flex flex-wrap items-center gap-2 mt-0.5">
                    <span className="text-xs text-muted">
                      Chế độ: {MIC_SOURCE_LABELS[status.mic_source] || status.mic_source}
                    </span>
                    {onOpenVoiceTab && (
                      <button
                        type="button"
                        onClick={onOpenVoiceTab}
                        className="text-xs font-medium text-selected-text hover:underline inline-flex items-center gap-0.5 rounded focus:outline-none focus:ring-2 focus:ring-focus"
                      >
                        <span>Đổi</span>
                        <ArrowRight className="w-3 h-3" aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </Card>

          {qrOpenWhenConnected && (
            <div id={qrPanelId}>
              <Card title="Mã QR ghép nối">{qrContent}</Card>
            </div>
          )}

          {advancedSection}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <Card className="lg:col-span-7" title="Mã QR ghép nối">
              {qrContent}
            </Card>

            <Card className="lg:col-span-5" title="Hướng dẫn nhanh">
              <div className="space-y-4">
                <ol className="space-y-2.5 text-sm text-ink-body list-decimal list-inside leading-relaxed">
                  {pairingMode === 'android' ? (
                    <>
                      <li>Mở ứng dụng PocketHID trên điện thoại Android.</li>
                      <li>Chọn quét mã QR và hướng camera về mã bên trái.</li>
                      <li>Cho phép quyền Bluetooth &amp; Micro để bắt đầu đọc.</li>
                    </>
                  ) : (
                    <>
                      <li>Bật cầu nối Wi-Fi LAN bên dưới nếu đang tắt.</li>
                      <li>Quét mã QR bằng Camera iPhone và mở trong Safari.</li>
                      <li>Chọn Chia sẻ → Thêm vào Màn hình chính để dùng như app.</li>
                    </>
                  )}
                </ol>

                <div className="pt-3 border-t border-line-subtle space-y-3">
                  <div>
                    <label
                      htmlFor="pc-name-field"
                      className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
                    >
                      Tên máy tính
                    </label>
                    <input
                      id="pc-name-field"
                      readOnly
                      value={pairing?.pc_name || 'PocketHID PC'}
                      title={pairing?.pc_name || 'PocketHID PC'}
                      className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface2 text-ink font-mono truncate focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
                    />
                  </div>

                  <Toggle
                    checked={lanRunning}
                    disabled={lanBusy}
                    onChange={onToggleLan}
                    label="Bật cầu nối Wi-Fi LAN"
                    description="Dùng khi Bluetooth không khả dụng hoặc ghép nối iPhone Safari."
                  />
                </div>
              </div>
            </Card>
          </div>

          {advancedSection}
        </div>
      )}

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
        <p className="text-sm text-ink-body leading-relaxed">
          Mã token LAN hiện tại sẽ bị thay thế ngay lập tức. Các điện thoại đang kết nối qua Wi-Fi
          LAN sẽ cần quét lại mã QR mới để tiếp tục gửi âm thanh.
        </p>
      </Dialog>
    </div>
  );
}
