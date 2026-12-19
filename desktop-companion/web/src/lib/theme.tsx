import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';

export type ThemeMode = 'light' | 'dark' | 'ins';

export const THEME_STORAGE_KEY = 'pockethid_theme_v1';

const VALID_THEMES = new Set<ThemeMode>(['light', 'dark', 'ins']);

function isThemeMode(value: unknown): value is ThemeMode {
  return typeof value === 'string' && VALID_THEMES.has(value as ThemeMode);
}

export function readStoredTheme(): ThemeMode {
  try {
    if (typeof window === 'undefined' || !window.localStorage) {
      return 'light';
    }
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    return isThemeMode(stored) ? stored : 'light';
  } catch {
    return 'light';
  }
}

export function writeStoredTheme(theme: ThemeMode): void {
  try {
    if (typeof window === 'undefined' || !window.localStorage) {
      return;
    }
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // Storage failures must never break app operation (INS_MODE.md §6)
  }
}

export function applyThemeToDom(theme: ThemeMode): void {
  if (typeof document === 'undefined') return;
  document.documentElement.setAttribute('data-theme', theme);
  document.documentElement.style.colorScheme = theme === 'dark' ? 'dark' : 'light';
}

export function initTheme(): ThemeMode {
  const theme = readStoredTheme();
  applyThemeToDom(theme);
  return theme;
}

interface ThemeContextValue {
  theme: ThemeMode;
  setTheme: (next: ThemeMode) => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<ThemeMode>(() => readStoredTheme());

  useEffect(() => {
    applyThemeToDom(theme);
  }, [theme]);

  const setTheme = useCallback((next: ThemeMode) => {
    const safeNext = isThemeMode(next) ? next : 'light';
    setThemeState(safeNext);
    applyThemeToDom(safeNext);
    writeStoredTheme(safeNext);
  }, []);

  return <ThemeContext.Provider value={{ theme, setTheme }}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error('useTheme must be used inside ThemeProvider');
  }
  return ctx;
}
