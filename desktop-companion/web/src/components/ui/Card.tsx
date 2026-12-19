import type { ReactNode } from 'react';

export interface CardProps {
  title?: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}

export function Card({ title, subtitle, actions, children, className = '' }: CardProps) {
  const hasHeader = Boolean(title || subtitle || actions);
  return (
    <section
      className={`bg-white border border-slate-200 rounded-lg shadow-sm p-4 ${className}`.trim()}
    >
      {hasHeader && (
        <div className="flex items-start justify-between gap-3 border-b border-slate-100 pb-3 mb-3">
          <div className="min-w-0">
            {title && <h2 className="text-sm font-semibold text-slate-900">{title}</h2>}
            {subtitle && <p className="text-xs text-slate-500 mt-1">{subtitle}</p>}
          </div>
          {actions && <div className="shrink-0 flex items-center gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}
