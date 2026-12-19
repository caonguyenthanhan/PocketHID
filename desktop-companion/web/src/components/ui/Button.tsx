import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { Loader2 } from 'lucide-react';

export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'destructive' | 'icon' | 'chrome';

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  onChrome?: boolean;
  loading?: boolean;
  children?: ReactNode;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    'px-4 py-2 bg-primary hover:bg-primary-hover disabled:opacity-60 text-primary-text rounded-lg text-sm font-semibold inline-flex items-center justify-center gap-2 transition shadow-sm focus:outline-none focus:ring-2',
  secondary:
    'px-4 py-2 bg-surface border border-control-border hover:bg-surface2 disabled:opacity-60 text-ink-body rounded-lg text-sm font-semibold inline-flex items-center justify-center gap-2 transition focus:outline-none focus:ring-2',
  ghost:
    'px-3 py-2 text-sm font-medium text-muted hover:bg-surface3 hover:text-ink disabled:opacity-60 rounded-md inline-flex items-center justify-center gap-2 transition focus:outline-none focus:ring-2',
  destructive:
    'px-4 py-2 bg-danger-solid hover:bg-danger-solid-hover disabled:opacity-60 text-danger-solid-text rounded-lg text-sm font-semibold inline-flex items-center justify-center gap-2 transition shadow-sm focus:outline-none focus:ring-2',
  icon:
    'w-8 h-8 rounded-md border border-control-border bg-surface hover:bg-surface3 disabled:opacity-60 inline-flex items-center justify-center text-muted hover:text-ink transition shrink-0 focus:outline-none focus:ring-2',
  chrome:
    'px-4 py-2 bg-chrome-hover border border-chrome-border hover:bg-chrome-active disabled:opacity-60 text-chrome-text rounded-lg text-sm font-semibold inline-flex items-center justify-center gap-2 transition focus:outline-none focus:ring-2',
};

export function Button({
  variant = 'secondary',
  onChrome = false,
  loading = false,
  disabled = false,
  className = '',
  type = 'button',
  children,
  ...rest
}: ButtonProps) {
  const ringClass = onChrome || variant === 'chrome' ? 'focus:ring-chrome-focus' : 'focus:ring-focus';
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`${VARIANT_CLASSES[variant]} ${ringClass} ${className}`.trim()}
      {...rest}
    >
      {loading && <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />}
      {children}
    </button>
  );
}
