import { useEffect, useId, useRef, useState } from 'react';
import { Building2, Check, ChevronDown, Moon, Palette, Sun } from 'lucide-react';
import { useTheme, type ThemeMode } from '../../lib/theme';

const THEME_OPTIONS: Array<{ id: ThemeMode; label: string; icon: typeof Sun }> = [
  { id: 'light', label: 'Sáng (Light)', icon: Sun },
  { id: 'dark', label: 'Tối (Dark)', icon: Moon },
  { id: 'ins', label: 'INS Mode', icon: Building2 },
];

export function AppearanceMenu() {
  const { theme, setTheme } = useTheme();
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(() =>
    Math.max(0, THEME_OPTIONS.findIndex((o) => o.id === theme)),
  );

  const menuId = useId();
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const pendingFocusIndexRef = useRef<number | null>(null);

  useEffect(() => {
    if (!open) return;

    const targetIndex =
      pendingFocusIndexRef.current !== null
        ? pendingFocusIndexRef.current
        : Math.max(0, THEME_OPTIONS.findIndex((o) => o.id === theme));
    pendingFocusIndexRef.current = null;
    setActiveIndex(targetIndex);
    itemRefs.current[targetIndex]?.focus();

    const handlePointerDown = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };

    const handleGlobalKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        setOpen(false);
        triggerRef.current?.focus();
      }
    };

    document.addEventListener('mousedown', handlePointerDown);
    window.addEventListener('keydown', handleGlobalKeyDown, true);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      window.removeEventListener('keydown', handleGlobalKeyDown, true);
    };
  }, [open, theme]);

  const closeAndReturnFocus = () => {
    setOpen(false);
    triggerRef.current?.focus();
  };

  const focusItem = (index: number) => {
    const wrapped = (index + THEME_OPTIONS.length) % THEME_OPTIONS.length;
    setActiveIndex(wrapped);
    itemRefs.current[wrapped]?.focus();
  };

  const handleSelect = (next: ThemeMode) => {
    setTheme(next);
    closeAndReturnFocus();
  };

  const handleTriggerKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      pendingFocusIndexRef.current = Math.max(0, THEME_OPTIONS.findIndex((o) => o.id === theme));
      setOpen(true);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      pendingFocusIndexRef.current = THEME_OPTIONS.length - 1;
      setOpen(true);
    } else if (event.key === 'Escape' && open) {
      event.preventDefault();
      event.stopPropagation();
      closeAndReturnFocus();
    }
  };

  const handleMenuKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      closeAndReturnFocus();
    } else if (event.key === 'ArrowDown') {
      event.preventDefault();
      focusItem(activeIndex + 1);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      focusItem(activeIndex - 1);
    } else if (event.key === 'Home') {
      event.preventDefault();
      focusItem(0);
    } else if (event.key === 'End') {
      event.preventDefault();
      focusItem(THEME_OPTIONS.length - 1);
    } else if (event.key === 'Tab') {
      setOpen(false);
    }
  };

  const currentOption = THEME_OPTIONS.find((o) => o.id === theme) ?? THEME_OPTIONS[0];

  return (
    <div ref={containerRef} className="relative">
      <button
        ref={triggerRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={menuId}
        aria-label={`Giao diện: ${currentOption.label}`}
        title="Giao diện"
        onClick={() => {
          if (open) {
            setOpen(false);
          } else {
            pendingFocusIndexRef.current = Math.max(
              0,
              THEME_OPTIONS.findIndex((o) => o.id === theme),
            );
            setOpen(true);
          }
        }}
        onKeyDown={handleTriggerKeyDown}
        className="h-9 px-2.5 rounded-lg bg-chrome-hover hover:bg-chrome-active border border-chrome-border text-chrome-text text-sm font-medium inline-flex items-center gap-1.5 transition shrink-0 focus:outline-none focus:ring-2 focus:ring-chrome-focus"
      >
        <Palette className="w-4 h-4 shrink-0" aria-hidden="true" />
        <span className="hidden md:inline whitespace-nowrap">Giao diện</span>
        <ChevronDown
          className={`w-3.5 h-3.5 text-chrome-muted transition-transform ${open ? 'rotate-180' : ''}`}
          aria-hidden="true"
        />
      </button>

      {open && (
        <div
          id={menuId}
          role="menu"
          aria-label="Giao diện"
          onKeyDown={handleMenuKeyDown}
          className="absolute right-0 mt-2 w-52 rounded-lg bg-surface border border-line shadow-2xl py-1.5 z-50"
        >
          <div className="px-3 py-1.5 text-xs font-semibold text-muted uppercase tracking-wider border-b border-line-subtle mb-1">
            Giao diện
          </div>
          {THEME_OPTIONS.map((option, idx) => {
            const Icon = option.icon;
            const checked = theme === option.id;
            return (
              <button
                key={option.id}
                ref={(el) => {
                  itemRefs.current[idx] = el;
                }}
                type="button"
                role="menuitemradio"
                aria-checked={checked}
                tabIndex={activeIndex === idx ? 0 : -1}
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={() => handleSelect(option.id)}
                className={`w-full px-3 py-2 text-left text-sm flex items-center gap-2.5 transition focus:outline-none focus:ring-2 focus:ring-inset focus:ring-focus ${
                  checked
                    ? 'bg-selected text-selected-text font-semibold'
                    : 'text-ink-body hover:bg-surface2 hover:text-ink'
                }`}
              >
                <span
                  aria-hidden="true"
                  className={`w-4 h-4 rounded-full border inline-flex items-center justify-center shrink-0 ${
                    checked
                      ? 'border-selected-text bg-selected-text text-primary-text'
                      : 'border-control-border bg-surface'
                  }`}
                >
                  {checked && <Check className="w-2.5 h-2.5" strokeWidth={3} />}
                </span>
                <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{option.label}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
