import React, { createContext, useContext, useEffect, useState } from "react";
import { api } from "../services/api";
import type { AuthUser } from "../types";

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<AuthUser>;
  register: (payload: {
    email: string;
    password: string;
    full_name: string;
    home_locality?: string;
    preferred_language: "en" | "ta";
    consent_accepted: boolean;
  }) => Promise<AuthUser>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<AuthUser | null>(() => {
    const token = localStorage.getItem("cq_access_token");
    const raw = localStorage.getItem("cq_user");
    if (!token || !raw) {
      localStorage.removeItem("cq_user");
      return null;
    }
    try {
      return JSON.parse(raw) as AuthUser;
    } catch {
      localStorage.removeItem("cq_user");
      return null;
    }
  });
  const [loading, setLoading] = useState(false);

  const persistAuth = (data: { access_token: string; refresh_token: string; user: AuthUser }) => {
    localStorage.setItem("cq_access_token", data.access_token);
    localStorage.setItem("cq_refresh_token", data.refresh_token);
    localStorage.setItem("cq_user", JSON.stringify(data.user));
    setUser(data.user);
  };

  const refreshUser = async () => {
    if (!localStorage.getItem("cq_access_token")) {
      localStorage.removeItem("cq_user");
      setUser(null);
      return;
    }
    try {
      setLoading(true);
      const { data } = await api.get("/auth/me");
      localStorage.setItem("cq_user", JSON.stringify(data));
      setUser(data);
    } catch {
      localStorage.removeItem("cq_access_token");
      localStorage.removeItem("cq_refresh_token");
      localStorage.removeItem("cq_user");
      setUser(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void refreshUser();
    const handleAuthExpired = () => {
      localStorage.removeItem("cq_access_token");
      localStorage.removeItem("cq_refresh_token");
      localStorage.removeItem("cq_user");
      setUser(null);
    };
    window.addEventListener("cq:auth-expired", handleAuthExpired);
    return () => window.removeEventListener("cq:auth-expired", handleAuthExpired);
  }, []);

  const login = async (email: string, password: string) => {
    const { data } = await api.post("/auth/login", { email, password });
    persistAuth(data);
    return data.user as AuthUser;
  };

  const register = async (payload: {
    email: string;
    password: string;
    full_name: string;
    home_locality?: string;
    preferred_language: "en" | "ta";
    consent_accepted: boolean;
  }) => {
    const { data } = await api.post("/auth/register", payload);
    persistAuth(data);
    return data.user as AuthUser;
  };

  const logout = async () => {
    const refresh = localStorage.getItem("cq_refresh_token");
    try {
      await api.post("/auth/logout", null, { params: refresh ? { refresh_token: refresh } : undefined });
    } catch {
      // ignore network error during logout
    }
    localStorage.removeItem("cq_access_token");
    localStorage.removeItem("cq_refresh_token");
    localStorage.removeItem("cq_user");
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
