"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { api, AuthOut, Role, TOKEN_KEY, UserOut } from "./api";

/*
 * NOTE: For this take-home the access token and user are kept in localStorage, which is
 * readable by any script on the page (XSS risk). The production approach is a short-lived
 * access token in an httpOnly, Secure, SameSite cookie plus a rotating refresh token.
 */
const USER_KEY = "qc_user";

interface AuthState {
  user: UserOut | null;
  token: string | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<UserOut>;
  register: (b: { email: string; password: string; full_name: string }) => Promise<UserOut>;
  registerVendor: (b: Parameters<typeof api.registerVendor>[0]) => Promise<UserOut>;
  logout: () => void;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserOut | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    try {
      const t = localStorage.getItem(TOKEN_KEY);
      const u = localStorage.getItem(USER_KEY);
      if (t && u) {
        // eslint-disable-next-line react-hooks/set-state-in-effect
        setToken(t);
        setUser(JSON.parse(u) as UserOut);
      }
    } catch {
      /* ignore corrupt storage */
    }
    setReady(true);
  }, []);

  const store = useCallback((r: AuthOut) => {
    localStorage.setItem(TOKEN_KEY, r.access_token);
    localStorage.setItem(USER_KEY, JSON.stringify(r.user));
    setToken(r.access_token);
    setUser(r.user);
    return r.user;
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    setToken(null);
    setUser(null);
  }, []);

  const value = useMemo<AuthState>(
    () => ({
      user,
      token,
      ready,
      login: async (email, password) => store(await api.login({ email, password })),
      register: async (b) => store(await api.register(b)),
      registerVendor: async (b) => store(await api.registerVendor(b)),
      logout,
    }),
    [user, token, ready, store, logout],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth must be used inside AuthProvider");
  return v;
}

/** Redirects to /login when logged out (or to / when the role does not match). */
export function useRequireRole(role: Role) {
  const { user, ready } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (!ready) return;
    if (!user) router.replace("/login");
    else if (user.role !== role) router.replace("/");
  }, [ready, user, role, router]);
  return { user, ready, allowed: ready && !!user && user.role === role };
}
