import React, { createContext, useContext, useState, useEffect } from 'react';
import { User, RoleName } from '../types';
import { api, getToken, setToken, removeToken, getStoredUser, setStoredUser, DEPARTMENT_HEAD_DEMO_ACCOUNTS } from '../services/api';

interface AuthContextType {
  user: User | null;
  role: RoleName | null;
  token: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<User>;
  loginWithDemo: (role: RoleName, emailOverride?: string) => Promise<void> | void;
  loginWithGoogle: () => void;
  register: (data: any) => Promise<void>;
  updateUser: (updated: User) => void;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(getStoredUser());
  const [token, setTokenState] = useState<string | null>(getToken());
  const [isLoading, setIsLoading] = useState<boolean>(true);

  const role: RoleName | null = user?.roles?.[0]?.role || null;

  useEffect(() => {
    const initAuth = async () => {
      // Surface any OAuth error returned by Supabase in hash or query string
      if (typeof window !== 'undefined') {
        const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ''));
        const searchParams = new URLSearchParams(window.location.search);
        const oauthErrDesc = hashParams.get('error_description') || searchParams.get('error_description');
        if (oauthErrDesc) {
          sessionStorage.setItem('oauth_error', oauthErrDesc);
          window.history.replaceState({}, document.title, window.location.pathname);
        }

        // Handle Supabase Google OAuth redirect hash (#access_token=...)
        if (window.location.hash.includes('access_token=')) {
          const supaToken = hashParams.get('access_token');
          if (supaToken) {
            try {
              const res = await api.post<{ access_token: string; user: User }>('/auth/google', {
                supabase_access_token: supaToken,
              });
              setToken(res.access_token);
              setStoredUser(res.user);
              setTokenState(res.access_token);
              setUser(res.user);
              sessionStorage.removeItem('oauth_error');
              window.history.replaceState({}, document.title, window.location.pathname + window.location.search);
              setIsLoading(false);
              return;
            } catch (oauthErr: any) {
              console.error('Google OAuth callback failed:', oauthErr);
              sessionStorage.setItem('oauth_error', oauthErr?.message || 'Google sign-in failed. Please try again.');
              window.history.replaceState({}, document.title, window.location.pathname + window.location.search);
            }
          }
        }
      }

      const savedToken = getToken();
      if (savedToken) {
        try {
          const userData = await api.get<User>('/auth/me');
          setUser(userData);
          setStoredUser(userData);
        } catch (e) {
          // If token expired or offline, retain stored user for demo responsiveness
          const stored = getStoredUser();
          if (stored) setUser(stored);
        }
      }
      setIsLoading(false);
    };
    initAuth();
  }, []);

  const loginWithGoogle = () => {
    const supaUrl = (import.meta as any).env?.VITE_SUPABASE_URL;
    if (!supaUrl) {
      alert('Google Sign-In requires VITE_SUPABASE_URL to be configured.');
      return;
    }
    const redirectTo = `${window.location.origin}/login`;
    window.location.href = `${supaUrl.replace(/\/$/, '')}/auth/v1/authorize?provider=google&redirect_to=${encodeURIComponent(redirectTo)}`;
  };

  const login = async (email: string, password: string): Promise<User> => {
    try {
      const res = await api.post<{ access_token: string; user: User }>('/auth/login', { email, password });
      setToken(res.access_token);
      setStoredUser(res.user);
      setTokenState(res.access_token);
      setUser(res.user);
      return res.user;
    } catch (err) {
      throw err;
    }
  };

  const loginWithDemo = async (demoRole: RoleName, emailOverride?: string) => {
    const demoCredentials: Record<RoleName, { email: string; pass: string }> = {
      citizen: { email: 'citizen@jansahayak.gov.in', pass: 'CitizenPassword@2026' },
      department_officer: { email: 'officer.water@jansahayak.gov.in', pass: 'StaffPassword@2026' },
      department_head: { email: emailOverride || 'head.water@jansahayak.gov.in', pass: 'StaffPassword@2026' },
      system_admin: { email: 'admin@jansahayak.gov.in', pass: 'AdminPassword@2026' },
    };

    const creds = demoCredentials[demoRole];
    if (creds) {
      try {
        await login(creds.email, creds.pass);
        return;
      } catch (err) {
        console.warn('Backend demo login fallback to offline state:', err);
      }
    }

    const matchedHead = DEPARTMENT_HEAD_DEMO_ACCOUNTS.find((h) => h.email === (emailOverride || 'head.water@jansahayak.gov.in')) || DEPARTMENT_HEAD_DEMO_ACCOUNTS[0];

    const demoAccounts: Record<RoleName, User> = {
      citizen: {
        id: 'demo-citizen-1',
        email: 'citizen@jansahayak.gov.in',
        full_name: 'Ramesh Kumar (Citizen)',
        preferred_language: 'hi',
        phone_number: '+91 98765 43210',
        account_status: 'active',
        roles: [{ role: 'citizen', department_id: null }],
        created_at: new Date().toISOString(),
      },
      department_officer: {
        id: 'demo-officer-1',
        email: 'officer.water@jansahayak.gov.in',
        full_name: 'Amit Verma (Field Officer)',
        preferred_language: 'en',
        account_status: 'active',
        roles: [{ role: 'department_officer', department_id: 'd1' }],
        created_at: new Date().toISOString(),
      },
      department_head: {
        id: `demo-head-${matchedHead.department_id}`,
        email: matchedHead.email,
        full_name: `${matchedHead.full_name} (Dept Head)`,
        preferred_language: 'en',
        account_status: 'active',
        roles: [{ role: 'department_head', department_id: matchedHead.department_id }],
        created_at: new Date().toISOString(),
      },
      system_admin: {
        id: 'demo-admin-1',
        email: 'admin@jansahayak.gov.in',
        full_name: 'Om Namdas (System Admin)',
        preferred_language: 'en',
        account_status: 'active',
        roles: [{ role: 'system_admin', department_id: null }],
        created_at: new Date().toISOString(),
      },
    };

    const targetUser = demoAccounts[demoRole];
    const mockToken = `demo_jwt_token_${demoRole}_${Date.now()}`;
    setToken(mockToken);
    setStoredUser(targetUser);
    setTokenState(mockToken);
    setUser(targetUser);
  };

  const register = async (data: any) => {
    const res = await api.post<{ access_token: string; user: User }>('/auth/register', data);
    setToken(res.access_token);
    setStoredUser(res.user);
    setTokenState(res.access_token);
    setUser(res.user);
  };

  const updateUser = (updated: User) => {
    setStoredUser(updated);
    setUser(updated);
  };

  const logout = () => {
    removeToken();
    setTokenState(null);
    setUser(null);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        role,
        token,
        isAuthenticated: !!user,
        isLoading,
        login,
        loginWithDemo,
        loginWithGoogle,
        register,
        updateUser,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within an AuthProvider');
  return context;
};
