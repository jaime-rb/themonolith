import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useProfile } from "./ProfileContext";

/**
 * Appearance preferences: light/dark/system, and the accent colour.
 *
 * Stored **on the profile**, because it is the learner's preference, not the
 * machine's: two people sharing a laptop can want different themes, and the
 * choice should follow the profile to another device.
 *
 * `localStorage` is still used, but only as a cache for the pre-paint script in
 * `index.html`. Without a cached value that script cannot know the theme before
 * the profile request resolves, and a dark-mode learner would see a white flash
 * on every full page load. The profile wins whenever it disagrees: the cache is
 * a guess, the profile is the answer.
 *
 * The values are applied as attributes on `<html>`, which is what the stylesheet
 * keys off.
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
const DEFAULT_MODE: ThemeMode = "system";
const DEFAULT_ACCENT: AccentName = "teal";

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

function isMode(value: unknown): value is ThemeMode {
  return value === "light" || value === "dark" || value === "system";
}

function isAccent(value: unknown): value is AccentName {
  return ACCENTS.some((entry) => entry.name === value);
}

/** The device cache, read only by the provider's initial state. */
function cached(): { mode: ThemeMode; accent: AccentName } {
  try {
    const mode = window.localStorage.getItem(THEME_KEY);
    const accent = window.localStorage.getItem(ACCENT_KEY);
    return {
      mode: isMode(mode) ? mode : DEFAULT_MODE,
      accent: isAccent(accent) ? accent : DEFAULT_ACCENT,
    };
  } catch {
    return { mode: DEFAULT_MODE, accent: DEFAULT_ACCENT };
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

function cache(mode: ThemeMode, accent: AccentName): void {
  try {
    window.localStorage.setItem(THEME_KEY, mode);
    window.localStorage.setItem(ACCENT_KEY, accent);
  } catch {
    // Private mode: the profile still holds the preference.
  }
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const { profile, update } = useProfile();
  const [initial] = useState(cached);
  const [mode, setModeState] = useState<ThemeMode>(initial.mode);
  const [accent, setAccentState] = useState<AccentName>(initial.accent);
  const [resolved, setResolved] = useState<"light" | "dark">(() =>
    initial.mode === "system" ? (systemPrefersDark() ? "dark" : "light") : initial.mode,
  );

  // Which profile the local state currently reflects. Lets the effect tell "the
  // profile changed" (adopt its theme) from "we just saved our own change" (do
  // not fight the write we already made).
  const syncedFor = useRef<number | null>(null);
  // Saves are serialised so a fast light→dark→light sequence ends on the value
  // the learner last clicked rather than on whichever request finished last.
  const saveQueue = useRef<{
    running: boolean;
    wanted: { mode: ThemeMode; accent: AccentName } | null;
  }>({ running: false, wanted: null });
  const profileRef = useRef(profile);
  profileRef.current = profile;

  // Paint immediately on every local change.
  useEffect(() => {
    setResolved(apply(mode, accent));
    cache(mode, accent);
  }, [mode, accent]);

  // Adopt the profile's preference when the profile arrives or changes.
  useEffect(() => {
    if (!profile) {
      // No profile (the picker): keep the device cache so the picker itself is
      // readable, rather than resetting to a default nobody chose.
      syncedFor.current = null;
      return;
    }
    if (syncedFor.current === profile.id) return;
    syncedFor.current = profile.id;
    setModeState(isMode(profile.theme) ? profile.theme : DEFAULT_MODE);
    setAccentState(isAccent(profile.accent) ? profile.accent : DEFAULT_ACCENT);
  }, [profile?.id, profile?.theme, profile?.accent]);

  const flush = useCallback(async () => {
    if (saveQueue.current.running) return;
    saveQueue.current.running = true;
    try {
      while (saveQueue.current.wanted !== null) {
        const next = saveQueue.current.wanted;
        saveQueue.current.wanted = null;
        const active = profileRef.current;
        if (!active) continue;
        try {
          await update(active.id, { theme: next.mode, accent: next.accent });
        } catch {
          // The choice already applies on this screen; a failed write is not
          // worth interrupting the learner over, and the next change retries.
        }
      }
    } finally {
      saveQueue.current.running = false;
    }
  }, [update]);

  const persist = useCallback(
    (nextMode: ThemeMode, nextAccent: AccentName) => {
      if (!profileRef.current) return;
      saveQueue.current.wanted = { mode: nextMode, accent: nextAccent };
      void flush();
    },
    [flush],
  );

  const setMode = useCallback(
    (next: ThemeMode) => {
      setModeState(next);
      persist(next, accent);
    },
    [accent, persist],
  );

  const setAccent = useCallback(
    (next: AccentName) => {
      setAccentState(next);
      persist(mode, next);
    },
    [mode, persist],
  );

  // Following the system means reacting while the page is open, not only on load.
  useEffect(() => {
    if (mode !== "system") return;
    const query = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => setResolved(apply("system", accent));
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, [mode, accent]);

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
