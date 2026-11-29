import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  api,
  ApiError,
  getGuest,
  getToken,
  setGuest as storeGuest,
  setToken,
  type StoredGuest,
} from "../api/client";
import type { Token, User } from "../types";

interface AuthState {
  user: User | null;
  // A guest pass from a magic link (only when nobody is signed in).
  guest: StoredGuest | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, displayName: string) => Promise<void>;
  logout: () => void;
  setUser: (user: User) => void;
  setGuest: (guest: StoredGuest | null) => void;
}

const AuthContext = createContext<AuthState | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [guest, setGuestState] = useState<StoredGuest | null>(() => getGuest());
  const [loading, setLoading] = useState(true);

  const loadMe = useCallback(async () => {
    if (!getToken()) {
      setLoading(false);
      return;
    }
    try {
      setUser(await api.get<User>("/api/auth/me"));
    } catch (err) {
      // Only a rejected token ends the session. A network error or 5xx (say, the
      // backend restarting) keeps it, so a reload signs the user back in.
      if (err instanceof ApiError && err.status === 401) setToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMe();
  }, [loadMe]);

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.post<Token>("/api/auth/login", { email, password });
    setToken(res.access_token);
    setUser(res.user);
  }, []);

  const register = useCallback(
    async (email: string, password: string, displayName: string) => {
      const res = await api.post<Token>("/api/auth/register", {
        email,
        password,
        display_name: displayName,
      });
      setToken(res.access_token);
      setUser(res.user);
    },
    [],
  );

  const setGuest = useCallback((g: StoredGuest | null) => {
    storeGuest(g);
    setGuestState(g);
  }, []);

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
    setGuest(null);
  }, [setGuest]);

  const value = useMemo(
    () => ({
      user,
      guest: user ? null : guest,
      loading,
      login,
      register,
      logout,
      setUser,
      setGuest,
    }),
    [user, guest, loading, login, register, logout, setGuest],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
