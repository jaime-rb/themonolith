import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { ApiError, api } from "../services/api";
import type { Profile } from "../types";

interface ProfileContextValue {
  profile: Profile | null;
  profiles: Profile[];
  loading: boolean;
  error: string | null;
  refreshProfiles: () => Promise<void>;
  select: (profileId: number) => Promise<void>;
  create: (displayName: string, avatarColor?: string) => Promise<Profile>;
  update: (
    profileId: number,
    payload: {
      display_name?: string;
      avatar_color?: string;
      preferred_level?: string;
      preferred_language?: string;
      theme?: string;
      accent?: string;
      target_exam?: string | null;
      archived?: boolean;
    },
  ) => Promise<void>;
  remove: (profileId: number) => Promise<void>;
  clearSelection: () => Promise<void>;
}

const ProfileContext = createContext<ProfileContextValue | null>(null);

export function ProfileProvider({ children }: { children: ReactNode }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refreshProfiles = useCallback(async () => {
    try {
      const [me, list] = await Promise.all([api.me(), api.profiles()]);
      setProfile(me.profile);
      setProfiles(list);
      setError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load profiles");
    }
  }, []);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    Promise.all([api.me(), api.profiles()])
      .then(([me, list]) => {
        if (!alive) return;
        setProfile(me.profile);
        setProfiles(list);
        setError(null);
      })
      .catch((caught: unknown) => {
        if (alive) setError(caught instanceof Error ? caught.message : "Could not load profiles");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    const handleUnauthorized = () => {
      setProfile(null);
      api.profiles().then(setProfiles).catch(() => undefined);
    };
    window.addEventListener("cambridge:unauthorized", handleUnauthorized);
    return () => window.removeEventListener("cambridge:unauthorized", handleUnauthorized);
  }, []);

  const select = useCallback(async (profileId: number) => {
    const selected = await api.selectProfile(profileId);
    setProfile(selected);
    setProfiles(await api.profiles());
  }, []);

  const create = useCallback(async (displayName: string, avatarColor?: string) => {
    const created = await api.createProfile({
      display_name: displayName,
      avatar_color: avatarColor,
    });
    setProfile(created);
    setProfiles(await api.profiles());
    return created;
  }, []);

  const update = useCallback<ProfileContextValue["update"]>(async (profileId, payload) => {
    const updated = await api.updateProfile(profileId, payload);
    setProfiles(await api.profiles());
    setProfile((current) => (current && current.id === updated.id ? updated : current));
  }, []);

  const remove = useCallback(async (profileId: number) => {
    try {
      await api.deleteProfile(profileId);
    } catch (caught) {
      if (!(caught instanceof ApiError) || caught.status !== 401) throw caught;
    }
    setProfile(null);
    setProfiles(await api.profiles());
  }, []);

  const clearSelection = useCallback(async () => {
    await api.clearProfile();
    setProfile(null);
    setProfiles(await api.profiles());
  }, []);

  const value = useMemo(
    () => ({
      profile,
      profiles,
      loading,
      error,
      refreshProfiles,
      select,
      create,
      update,
      remove,
      clearSelection,
    }),
    [profile, profiles, loading, error, refreshProfiles, select, create, update, remove, clearSelection],
  );

  return <ProfileContext.Provider value={value}>{children}</ProfileContext.Provider>;
}

export function useProfile(): ProfileContextValue {
  const context = useContext(ProfileContext);
  if (!context) {
    throw new Error("useProfile must be used inside ProfileProvider");
  }
  return context;
}
