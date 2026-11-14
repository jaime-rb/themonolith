import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

/**
 * Appearance preferences: light/dark/system, and the accent colour.
 *
 * Stored on the device (`localStorage`), not on the profile, for the same reason
 * the sound toggle is: how bright the screen should be is a property of the
 * screen and the room, not of the learner. Two profiles on one laptop share a
 * monitor; a profile opened on a phone should follow the phone.
 *
 * The values are applied as attributes on `<html>`, which is what the stylesheet
 * keys off. That also means the theme is correct before React renders if the
 * bootstrap script in `index.html` has already set the attribute — which it does,
 * to avoid a flash of the wrong theme.
 */

export type ThemeMode = "light" | "dark" | "system";
export type AccentName = "teal" | "indigo" | "plum" | "forest" | "clay" | "slate";

export const ACCENTS: Array<{ name: AccentName; label: string; swatch: string }> = [
  { name: "teal", label: "Verde azulado", swatch: "#0f5f5a" },
  { name: "indigo", label: "Índigo", swatch: "#3f4b8f" },
  { name: "plum", label: "Ciruela", swatch: "#7b2f5e" },
  { name: "forest", label: "Bosque", swatch: "#2f6b3a" },
  { name: "clay", label: "Terracota", swatch: "#8a4b2b" },
  { name: "slate", label: "Pizarra", swatch: "#3d4f5c" },
];

export const THEME_MODES: Array<{ value: ThemeMode; label: string }> = [
  { value: "light", label: "Claro" },
  { value: "dark", label: "Oscuro" },
  { value: "system", label: "Sistema" },
];

const THEME_KEY = "cambridge:theme";
const ACCENT_KEY = "cambridge:accent";

interface ThemeContextValue {
  /** What the learner chose, which may be "system". */
  mode: ThemeMode;
  /** What is actually on screen once "system" is resolved. */
  resolved: "light" | "dark";
  accent: AccentName;
  setMode: (mode: ThemeMode) => void;
  setAccent: (accent: AccentName) => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

function readMode(): ThemeMode {
  try {
    const stored = window.localStorage.getItem(THEME_KEY);
    return stored === "light" || stored === "dark" || stored === "system" ? stored : "system";
  } catch {
    return "system";
  }
}

function readAccent(): AccentName {
  try {
    const stored = window.localStorage.getItem(ACCENT_KEY);
    const found = ACCENTS.find((entry) => entry.name === stored);
    return found ? found.name : "teal";
  } catch {
    return "teal";
  }
}

function systemPrefersDark(): boolean {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;
}

function apply(mode: ThemeMode, accent: AccentName): "light" | "dark" {
  const resolved = mode === "system" ? (systemPrefersDark() ? "dark" : "light") : mode;
  const root = document.documentElement;
  root.dataset.theme = resolved;
  root.dataset.accent = accent;
  return resolved;
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [mode, setModeState] = useState<ThemeMode>(readMode);
  const [accent, setAccentState] = useState<AccentName>(readAccent);
  const [resolved, setResolved] = useState<"light" | "dark">(() =>
    mode === "system" ? (systemPrefersDark() ? "dark" : "light") : mode,
  );

  // Apply on every change, and persist. `apply` returns what is really shown so
  // the UI can report "Oscuro" while the mode is "Sistema" on a dark machine.
  useEffect(() => {
    setResolved(apply(mode, accent));
    try {
      window.localStorage.setItem(THEME_KEY, mode);
      window.localStorage.setItem(ACCENT_KEY, accent);
    } catch {
      // Private mode: the choice still applies to this page view.
    }
  }, [mode, accent]);

  // Following the system means reacting while the page is open, not only on load.
  useEffect(() => {
    if (mode !== "system") return;
    const query = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => setResolved(apply("system", accent));
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, [mode, accent]);

  const setMode = useCallback((next: ThemeMode) => setModeState(next), []);
  const setAccent = useCallback((next: AccentName) => setAccentState(next), []);

  const value = useMemo(
    () => ({ mode, resolved, accent, setMode, setAccent }),
    [mode, resolved, accent, setMode, setAccent],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const context = useContext(ThemeContext);
  if (!context) throw new Error("useTheme must be used inside ThemeProvider");
  return context;
}
