import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api } from "../services/api";
import type { Level } from "../types";
import { useProfile } from "./ProfileContext";

const STORAGE_KEY = "cambridge:level";

interface LevelContextValue {
  level: string;
  setLevel: (level: string) => void;
  levels: Level[];
  levelsLoading: boolean;
  levelsError: string | null;
}

const LevelContext = createContext<LevelContextValue | null>(null);

export function LevelProvider({ children }: { children: ReactNode }) {
  const [level, setLevelState] = useState<string>(() => {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    return stored && /^(A2|B1|B2|C1|C2)$/.test(stored) ? stored : "B1";
  });
  const { profile } = useProfile();
  const [levels, setLevels] = useState<Level[]>([]);
  const [levelsLoading, setLevelsLoading] = useState(true);
  const [levelsError, setLevelsError] = useState<string | null>(null);

  // Each profile keeps its own preferred level. Switching profiles applies it
  // unless the learner picks another level in this session.
  useEffect(() => {
    if (profile?.preferred_level && /^(A2|B1|B2|C1|C2)$/.test(profile.preferred_level)) {
      setLevelState(profile.preferred_level);
      window.localStorage.setItem(STORAGE_KEY, profile.preferred_level);
    }
  }, [profile?.id, profile?.preferred_level]);

  useEffect(() => {
    let alive = true;
    api
      .levels()
      .then((data) => {
        if (!alive) return;
        setLevels(data);
        setLevelsError(null);
        setLevelState((current) =>
          data.some((entry) => entry.code === current) ? current : (data[0]?.code ?? "B1"),
        );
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

  const setLevel = useCallback((next: string) => {
    setLevelState(next);
    window.localStorage.setItem(STORAGE_KEY, next);
  }, []);

  const value = useMemo(
    () => ({ level, setLevel, levels, levelsLoading, levelsError }),
    [level, setLevel, levels, levelsLoading, levelsError],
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
