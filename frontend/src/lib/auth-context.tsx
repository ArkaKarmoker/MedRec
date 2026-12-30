"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { authApi, setCsrfToken } from "./api";
import type { LanguagePref, ThemePref, User } from "./types";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  theme: ThemePref;
  language: LanguagePref;
  setTheme: (t: ThemePref, sync?: boolean) => Promise<void>;
  setLanguage: (l: LanguagePref, sync?: boolean) => Promise<void>;
  refreshUser: () => Promise<User | null>;
  setAuthenticatedUser: (user: User, csrf: string) => void;
  logout: () => Promise<void>;
  logoutAll: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue>({
  user: null,
  loading: true,
  theme: "system",
  language: "auto",
  setTheme: async () => {},
  setLanguage: async () => {},
  refreshUser: async () => null,
  setAuthenticatedUser: () => {},
  logout: async () => {},
  logoutAll: async () => {},
});

function applyThemeToDom(theme: ThemePref) {
  if (typeof window === "undefined") return;
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  const isDark = theme === "dark" || (theme === "system" && prefersDark);
  document.documentElement.classList.toggle("dark", isDark);
  localStorage.setItem("medrec_theme", theme);
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [theme, setThemeState] = useState<ThemePref>("system");
  const [language, setLanguageState] = useState<LanguagePref>("auto");

  const setAuthenticatedUser = useCallback((u: User, csrf: string) => {
    setCsrfToken(csrf);
    setUser(u);
    setThemeState(u.theme_preference);
    setLanguageState(u.language_preference);
    applyThemeToDom(u.theme_preference);
  }, []);

  const refreshUser = useCallback(async (): Promise<User | null> => {
    try {
      const res = await authApi.me();
      setAuthenticatedUser(res.user, res.csrf_token);
      return res.user;
    } catch {
      setUser(null);
      return null;
    } finally {
      setLoading(false);
    }
  }, [setAuthenticatedUser]);

  useEffect(() => {
    const saved = (localStorage.getItem("medrec_theme") as ThemePref | null) || "system";
    setThemeState(saved);
    applyThemeToDom(saved);
    refreshUser();
  }, [refreshUser]);

  useEffect(() => {
    if (theme !== "system") return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const listener = () => applyThemeToDom("system");
    mq.addEventListener("change", listener);
    return () => mq.removeEventListener("change", listener);
  }, [theme]);

  const setTheme = useCallback(
    async (t: ThemePref, sync = true) => {
      setThemeState(t);
      applyThemeToDom(t);
      if (sync && user) {
        try {
          const updated = await authApi.updatePreferences({ theme_preference: t });
          setUser(updated);
        } catch {
          // ignore network error; local theme still updated
        }
      }
    },
    [user]
  );

  const setLanguage = useCallback(
    async (l: LanguagePref, sync = true) => {
      setLanguageState(l);
      if (sync && user) {
        try {
          const updated = await authApi.updatePreferences({ language_preference: l });
          setUser(updated);
        } catch {
          // ignore
        }
      }
    },
    [user]
  );

  const logout = useCallback(async () => {
    try {
      await authApi.logout();
    } finally {
      setUser(null);
      setCsrfToken(null);
    }
  }, []);

  const logoutAll = useCallback(async () => {
    try {
      await authApi.logoutAll();
    } finally {
      setUser(null);
      setCsrfToken(null);
    }
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        theme,
        language,
        setTheme,
        setLanguage,
        refreshUser,
        setAuthenticatedUser,
        logout,
        logoutAll,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
