import { AlertCircle, FolderOpen, RotateCw } from 'lucide-react';
import { Button } from './Button';

export interface ErrorBannerProps {
  title: string;
  message: string;
  logPath?: string;
  onOpenLogDir?: () => void;
  onRetry?: () => void;
}

export function ErrorBanner({
  title,
  message,
  logPath,
  onOpenLogDir,
  onRetry,
}: ErrorBannerProps) {
  return (
    <div
      role="alert"
      className="bg-danger-bg border border-danger-border rounded-lg p-4 space-y-3"
    >
      <div className="flex items-start gap-3">
        <AlertCircle className="w-5 h-5 text-danger shrink-0 mt-0.5" aria-hidden="true" />
        <div className="min-w-0 space-y-1">
          <h2 className="text-sm font-semibold text-danger">{title}</h2>
          <p className="text-sm text-danger">{message}</p>
        </div>
      </div>

      {logPath && (
        <div className="space-y-1">
          <span className="text-xs font-semibold text-muted uppercase tracking-wider block">
            Đường dẫn tệp nhật ký
          </span>
          <input
            readOnly
            value={logPath}
            title={logPath}
            aria-label="Đường dẫn tệp nhật ký"
            className="w-full px-3 py-2 text-sm rounded-lg border border-danger-border bg-surface text-ink font-mono truncate focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
          />
        </div>
      )}

      {(onOpenLogDir || onRetry) && (
        <div className="flex flex-wrap items-center gap-2">
          {onOpenLogDir && (
            <Button variant="secondary" onClick={onOpenLogDir}>
              <FolderOpen className="w-4 h-4" aria-hidden="true" />
              <span>Mở thư mục nhật ký</span>
            </Button>
          )}
          {onRetry && (
            <Button variant="secondary" onClick={onRetry}>
              <RotateCw className="w-4 h-4" aria-hidden="true" />
              <span>Thử lại</span>
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
