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
      className="bg-red-50 border border-red-200 rounded-lg p-4 space-y-3"
    >
      <div className="flex items-start gap-3">
        <AlertCircle className="w-5 h-5 text-red-700 shrink-0 mt-0.5" aria-hidden="true" />
        <div className="min-w-0 space-y-1">
          <h2 className="text-sm font-semibold text-red-700">{title}</h2>
          <p className="text-sm text-red-700">{message}</p>
        </div>
      </div>

      {logPath && (
        <div className="space-y-1">
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider block">
            Đường dẫn tệp nhật ký
          </span>
          <input
            readOnly
            value={logPath}
            title={logPath}
            className="w-full px-3 py-2 text-sm rounded-lg border border-red-200 bg-white text-slate-900 font-mono truncate focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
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
