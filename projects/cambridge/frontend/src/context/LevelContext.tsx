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
import { api } from "../services/api";
import type { Level } from "../types";
import { useProfile } from "./ProfileContext";

const STORAGE_KEY = "cambridge:level";
const LANGUAGE_STORAGE_KEY = "cambridge:language";
// A level id is a CEFR band, optionally prefixed with a language ("NO:B1").
// English keeps the bare band, so both shapes must be accepted here.
const LEVEL_PATTERN = /^([A-Z]{2,8}:)?(A1|A2|B1|B2|C1|C2)$/;

/** The language a level id belongs to. Unprefixed ids are English. */
export function levelLanguage(level: string | null | undefined): string {
  if (!level) return "en";
  return level.includes(":") ? level.split(":")[0].toLowerCase() : "en";
}

/** The bare CEFR band of a level id, for display. */
export function levelCefr(level: string | null | undefined): string {
  if (!level) return "";
  return (level.includes(":") ? level.split(":")[1] : level).toUpperCase();
}

interface LevelContextValue {
  level: string;
  /** Apply a level locally and persist it to the active profile. */
  setLevel: (level: string) => void;
  levels: Level[];
  levelsLoading: boolean;
  levelsError: string | null;
  /** Last failure while saving the level to the profile, if any. */
  levelSaveError: string | null;
  /** Language the current level belongs to: "en" or "no". */
  language: string;
  /** Languages present in the catalogue, in catalogue order. */
  languages: string[];
  /** Levels of the active language only. */
  languageLevels: Level[];
  /** Switch language, keeping the closest available band. */
  setLanguage: (language: string) => void | Promise<void>;
}

const LevelContext = createContext<LevelContextValue | null>(null);

function readStoredLevel(): string {
  const stored = window.localStorage.getItem(STORAGE_KEY);
  return stored && LEVEL_PATTERN.test(stored) ? stored : "B1";
}

function readStoredLanguage(): string {
  return window.localStorage.getItem(LANGUAGE_STORAGE_KEY) || "en";
}

export function LevelProvider({ children }: { children: ReactNode }) {
  const [level, setLevelState] = useState<string>(readStoredLevel);
  const [storedLanguage] = useState<string>(readStoredLanguage);
  const { profile } = useProfile();
  const [levels, setLevels] = useState<Level[]>([]);
  const [levelsLoading, setLevelsLoading] = useState(true);
  const [levelsError, setLevelsError] = useState<string | null>(null);
  const [levelSaveError, setLevelSaveError] = useState<string | null>(null);

  // The profile id is read inside callbacks, so a slow request never writes to
  // a profile the learner has already switched away from.
  const profileRef = useRef(profile);
  profileRef.current = profile;

  // Saves are serialised: a rapid A -> B -> A sequence must end with A on the
  // server, and two PATCHes in flight could otherwise land out of order.
  const sync = useRef<{ running: boolean; wanted: string | null }>({
    running: false,
    wanted: null,
  });

  const flush = useCallback(async () => {
    if (sync.current.running) return;
    sync.current.running = true;
    try {
      while (sync.current.wanted !== null) {
        const target = sync.current.wanted;
        sync.current.wanted = null;
        const active = profileRef.current;
        if (!active) continue;
        try {
          await api.updateProfile(active.id, { preferred_level: target });
          setLevelSaveError(null);
        } catch (caught) {
          // Keep the choice in this browser and report it: silently pretending
          // the level was saved would be worse than saying it was not.
          setLevelSaveError(
            caught instanceof Error ? caught.message : "Could not save the level",
          );
          break;
        }
      }
    } finally {
      sync.current.running = false;
    }
  }, []);

  const persist = useCallback(
    (next: string) => {
      if (!profileRef.current) return;
      sync.current.wanted = next;
      void flush();
    },
    [flush],
  );

  // Each profile keeps its own preferred level, so switching profiles applies
  // it. localStorage is only a fast local cache: the profile is the source of
  // truth across sessions and devices.
  useEffect(() => {
    const preferred = profile?.preferred_level;
    if (preferred && LEVEL_PATTERN.test(preferred)) {
      setLevelState(preferred);
      window.localStorage.setItem(STORAGE_KEY, preferred);
    }
  }, [profile?.id, profile?.preferred_level]);

  // A brand-new profile has no level yet. Adopt the one already chosen in this
  // browser so the backend fallbacks (sessions, writing, statistics) agree with
  // what the header shows instead of defaulting to B1.
  const adoptedFor = useRef<number | null>(null);
  useEffect(() => {
    if (!profile || profile.preferred_level) {
      adoptedFor.current = null;
      return;
    }
    if (adoptedFor.current === profile.id) return;
    adoptedFor.current = profile.id;
    persist(level);
  }, [profile?.id, profile?.preferred_level, level, persist]);

  useEffect(() => {
    let alive = true;
    api
      .levels()
      .then((data) => {
        if (!alive) return;
        setLevels(data);
        setLevelsError(null);
        setLevelState((current) => {
          const remembered = storedLanguage;
          if (remembered && levelLanguage(current) !== remembered) {
            const candidate = data.find((entry) => (entry.language || "en") === remembered);
            if (candidate) return candidate.code;
          }
          return data.some((entry) => entry.code === current) ? current : (data[0]?.code ?? "B1");
        });
      })
      .catch((error: unknown) => {
        if (alive) setLevelsError(error instanceof Error ? error.message : "Could not load levels");
      })
      .finally(() => {
        if (alive) setLevelsLoading(false);
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const setLevel = useCallback(
    (next: string) => {
      if (!LEVEL_PATTERN.test(next)) return;
      setLevelState(next);
      window.localStorage.setItem(STORAGE_KEY, next);
      persist(next);
    },
    [persist],
  );

  // The catalogue is the source of truth for which languages and levels exist,
  // so switching language never hardcodes a band list in the client.
  const languages = useMemo(
    () => Array.from(new Set(levels.map((entry) => entry.language || "en"))),
    [levels],
  );
  const language = levelLanguage(level);
  const languageLevels = useMemo(
    () => levels.filter((entry) => (entry.language || "en") === language),
    [levels, language],
  );

  /**
   * Switch language, restoring the band last used in that language.
   *
   * The server owns the memory (`level_by_language`), because the choice must
   * survive a reload and a different device. Picking a candidate here would
   * overwrite the level the learner had chosen in the other language, which is
   * exactly the bug this replaces.
   */
  const setLanguage = useCallback(
    async (next: string) => {
      if (next === language) return;
      const candidates = levels.filter((entry) => (entry.language || "en") === next);
      if (candidates.length === 0) return;
      window.localStorage.setItem(LANGUAGE_STORAGE_KEY, next);

      const active = profileRef.current;
      if (!active) {
        setLevel(candidates[0].code);
        return;
      }
      try {
        const updated = await api.updateProfile(active.id, { preferred_language: next });
        const resolved =
          updated.preferred_level &&
          candidates.some((entry) => entry.code === updated.preferred_level)
            ? updated.preferred_level
            : candidates[0].code;
        setLevelState(resolved);
        window.localStorage.setItem(STORAGE_KEY, resolved);
      } catch (caught) {
        setLevelSaveError(
          caught instanceof Error ? caught.message : "Could not switch language",
        );
      }
    },
    [language, levels],
  );

  const value = useMemo(
    () => ({
      level,
      setLevel,
      levels,
      levelsLoading,
      levelsError,
      levelSaveError,
      language,
      languages,
      languageLevels,
      setLanguage,
    }),
    [
      level,
      setLevel,
      levels,
      levelsLoading,
      levelsError,
      levelSaveError,
      language,
      languages,
      languageLevels,
      setLanguage,
    ],
  );

  return <LevelContext.Provider value={value}>{children}</LevelContext.Provider>;
}


export function useLevel(): LevelContextValue {
  const context = useContext(LevelContext);
  if (!context) {
    throw new Error("useLevel must be used inside LevelProvider");
  }
  return context;
}
