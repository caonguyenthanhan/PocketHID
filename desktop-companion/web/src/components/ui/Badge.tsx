import type { ReactNode } from 'react';

export type BadgeTone = 'success' | 'warning' | 'error' | 'info' | 'idle' | 'chrome';

const TONE_CLASSES: Record<BadgeTone, string> = {
  success: 'bg-success-bg text-success border-success-border',
  warning: 'bg-warning-bg text-warning border-warning-border',
  error: 'bg-danger-bg text-danger border-danger-border',
  info: 'bg-info-bg text-info border-info-border',
  idle: 'bg-neutral-bg text-neutral-text border-neutral-border',
  chrome: 'bg-chrome-hover text-chrome-muted border-chrome-border',
};

export interface BadgeProps {
  tone: BadgeTone;
  children: ReactNode;
  className?: string;
  title?: string;
}

export function Badge({ tone, children, className = '', title }: BadgeProps) {
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-xs font-medium whitespace-nowrap ${TONE_CLASSES[tone]} ${className}`.trim()}
    >
      {children}
    </span>
  );
}
