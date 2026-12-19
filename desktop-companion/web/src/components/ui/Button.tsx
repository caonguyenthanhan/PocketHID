import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { Loader2 } from 'lucide-react';

export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'destructive' | 'icon';

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  loading?: boolean;
  children?: ReactNode;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    'px-4 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white rounded-lg text-sm font-semibold inline-flex items-center justify-center gap-2 transition shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500',
  secondary:
    'px-4 py-2 bg-white border border-slate-200 hover:bg-slate-50 disabled:opacity-60 text-slate-700 rounded-lg text-sm font-semibold inline-flex items-center justify-center gap-2 transition focus:outline-none focus:ring-2 focus:ring-blue-500',
  ghost:
    'px-3 py-2 text-sm font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900 disabled:opacity-60 rounded-md inline-flex items-center justify-center gap-2 transition focus:outline-none focus:ring-2 focus:ring-blue-500',
  destructive:
    'px-4 py-2 bg-red-600 hover:bg-red-700 disabled:opacity-60 text-white rounded-lg text-sm font-semibold inline-flex items-center justify-center gap-2 transition shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500',
  icon:
    'w-8 h-8 rounded-md border border-slate-200 bg-white hover:bg-slate-100 disabled:opacity-60 inline-flex items-center justify-center text-slate-600 hover:text-slate-900 transition shrink-0 focus:outline-none focus:ring-2 focus:ring-blue-500',
};

export function Button({
  variant = 'secondary',
  loading = false,
  disabled = false,
  className = '',
  type = 'button',
  children,
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`${VARIANT_CLASSES[variant]} ${className}`.trim()}
      {...rest}
    >
      {loading && <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />}
      {children}
    </button>
  );
}
