import React, { createContext, useContext, useEffect, useState } from "react";
import { api } from "@/services/api";
import type { TokenResponse, User } from "@/types/api";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  login: (
    email: string,
    password: string,
    mfa_code?: string,
    captcha_id?: string,
    captcha_answer?: string
  ) => Promise<void>;
  register: (payload: {
    email: string;
    full_name: string;
    password: string;
    organization_name: string;
    captcha_id?: string;
    captcha_answer?: string;
  }) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = async () => {
    const token = localStorage.getItem("bizscope_token");
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const res = await api.get<User>("/auth/me");
      setUser(res.data);
    } catch {
      localStorage.removeItem("bizscope_token");
      setUser(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void refreshUser();
  }, []);

  const login = async (
    email: string,
    password: string,
    mfa_code?: string,
    captcha_id?: string,
    captcha_answer?: string
  ) => {
    const res = await api.post<TokenResponse>("/auth/login", {
      email,
      password,
      ...(mfa_code ? { mfa_code } : {}),
      ...(captcha_id ? { captcha_id, captcha_answer } : {}),
    });
    localStorage.setItem("bizscope_token", res.data.access_token);
    setUser(res.data.user);
  };

  const register = async (payload: {
    email: string;
    full_name: string;
    password: string;
    organization_name: string;
    captcha_id?: string;
    captcha_answer?: string;
  }) => {
    const res = await api.post<TokenResponse>("/auth/register", payload);
    localStorage.setItem("bizscope_token", res.data.access_token);
    setUser(res.data.user);
  };

  const logout = async () => {
    try {
      await api.post("/auth/logout");
    } catch {
      // Ignore network errors on logout
    } finally {
      localStorage.removeItem("bizscope_token");
      setUser(null);
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
