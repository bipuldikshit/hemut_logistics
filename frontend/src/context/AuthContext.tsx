'use client';

/**
 * Authentication context — manages user state and JWT token.
 */

import React, { createContext, useContext, useState, useEffect, useCallback, ReactNode } from 'react';
import { User, AuthResponse } from '@/lib/types';
import { api, XHRError } from '@/lib/xhr';

interface AuthContextType {
  user: User | null;
  token: string | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  login: (username: string, password: string) => Promise<void>;
  register: (username: string, email: string, password: string, displayName?: string) => Promise<void>;
  logout: () => void;
  error: string | null;
  clearError: () => void;
}

const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Check for existing token on mount
  useEffect(() => {
    const savedToken = localStorage.getItem('hemut_token');
    const savedUser = localStorage.getItem('hemut_user');

    if (savedToken && savedUser) {
      setToken(savedToken);
      setUser(JSON.parse(savedUser));

      // Verify token is still valid
      api.get<User>('/api/auth/me')
        .then((res) => {
          setUser(res.data);
          localStorage.setItem('hemut_user', JSON.stringify(res.data));
        })
        .catch(() => {
          // Token expired or invalid
          localStorage.removeItem('hemut_token');
          localStorage.removeItem('hemut_user');
          setToken(null);
          setUser(null);
        })
        .finally(() => setIsLoading(false));
    } else {
      setIsLoading(false);
    }
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    setError(null);
    setIsLoading(true);
    try {
      const res = await api.post<AuthResponse>('/api/auth/login', { username, password });
      const { token: newToken, user: newUser } = res.data;

      setToken(newToken);
      setUser(newUser);
      localStorage.setItem('hemut_token', newToken);
      localStorage.setItem('hemut_user', JSON.stringify(newUser));
    } catch (err) {
      const message = err instanceof XHRError ? err.message : 'Login failed';
      setError(message);
      throw err;
    } finally {
      setIsLoading(false);
    }
  }, []);

  const register = useCallback(async (username: string, email: string, password: string, displayName?: string) => {
    setError(null);
    setIsLoading(true);
    try {
      const res = await api.post<AuthResponse>('/api/auth/register', {
        username,
        email,
        password,
        display_name: displayName || username,
      });
      const { token: newToken, user: newUser } = res.data;

      setToken(newToken);
      setUser(newUser);
      localStorage.setItem('hemut_token', newToken);
      localStorage.setItem('hemut_user', JSON.stringify(newUser));
    } catch (err) {
      const message = err instanceof XHRError ? err.message : 'Registration failed';
      setError(message);
      throw err;
    } finally {
      setIsLoading(false);
    }
  }, []);

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
    localStorage.removeItem('hemut_token');
    localStorage.removeItem('hemut_user');
  }, []);

  const clearError = useCallback(() => setError(null), []);

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isLoading,
        isAuthenticated: !!token && !!user,
        login,
        register,
        logout,
        error,
        clearError,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
