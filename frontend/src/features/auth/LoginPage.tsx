import React, { useState, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Lock, Mail, AlertCircle, ArrowRight, UserPlus, UserCheck, ChevronDown, ChevronUp } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { api, DEPARTMENT_HEAD_DEMO_ACCOUNTS } from '../../services/api';
import { RoleName } from '../../types';

export const LoginPage: React.FC = () => {
  const { login, loginWithDemo, loginWithGoogle, isAuthenticated, role } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(() => {
    const oauthErr = sessionStorage.getItem('oauth_error');
    if (oauthErr) {
      sessionStorage.removeItem('oauth_error');
      return oauthErr;
    }
    return null;
  });
  const [showDemoLogins, setShowDemoLogins] = useState(false);
  const [showDeptHeads, setShowDeptHeads] = useState(false);
  const [demoEnabled, setDemoEnabled] = useState(true);

  useEffect(() => {
    api.get<{ demo_enabled: boolean }>('/auth/demo-config')
      .then((res) => {
        if (typeof res?.demo_enabled === 'boolean') {
          setDemoEnabled(res.demo_enabled);
        }
      })
      .catch(() => {
        // Offline/local fallback keeps demoEnabled as configured
      });
  }, []);

  useEffect(() => {
    if (isAuthenticated && role) {
      if (role === 'system_admin') navigate('/admin/dashboard', { replace: true });
      else if (role === 'department_head' || role === 'department_officer') navigate('/department/dashboard', { replace: true });
      else navigate('/citizen/dashboard', { replace: true });
    }
  }, [isAuthenticated, role, navigate]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const loggedInUser = await login(email, password);
      const userRole = loggedInUser?.roles?.[0]?.role;
      if (userRole === 'system_admin') navigate('/admin/dashboard', { replace: true });
      else if (userRole === 'department_head' || userRole === 'department_officer') navigate('/department/dashboard', { replace: true });
      else navigate('/citizen/dashboard', { replace: true });
    } catch (err: any) {
      setError(err.message || 'Invalid email or password.');
    } finally {
      setLoading(false);
    }
  };

  const handleDemoLogin = async (role: RoleName, emailOverride?: string) => {
    setLoading(true);
    setError(null);
    try {
      await loginWithDemo(role, emailOverride);
      if (role === 'system_admin') navigate('/admin/dashboard', { replace: true });
      else if (role === 'department_head' || role === 'department_officer') navigate('/department/dashboard', { replace: true });
      else navigate('/citizen/dashboard', { replace: true });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-[85vh] flex items-center justify-center px-4 py-10">
      <div className="w-full max-w-md space-y-5">
        {/* Header */}
        <div className="text-center space-y-1.5">
          <div className="w-12 h-12 rounded-2xl bg-govblue-600 text-white font-black text-xl flex items-center justify-center mx-auto shadow-md">
            JS
          </div>
          <h1 className="text-2xl font-extrabold text-navy-800">Sign In to JanSahayak AI</h1>
          <p className="text-xs text-mutedtext">Access your public grievance services or officer workbench</p>
        </div>

        {/* Primary Citizen Action Callout: Create Account */}
        <div className="bg-amber-50 border border-amber-200 rounded-2xl p-4 flex items-center justify-between gap-3 shadow-sm">
          <div className="space-y-0.5">
            <span className="text-xs font-bold text-navy-900 block">New Citizen?</span>
            <p className="text-[11px] text-slate-600">Create an account to lodge & track public grievances</p>
          </div>
          <Link
            to="/register"
            className="flex items-center gap-1.5 bg-saffron-500 hover:bg-saffron-600 text-navy-900 font-bold px-3.5 py-2 rounded-xl text-xs transition-colors shadow-sm flex-shrink-0"
          >
            <UserPlus className="w-3.5 h-3.5" />
            <span>Create Account</span>
          </Link>
        </div>

        {/* Standard Sign In Form */}
        <div className="bg-surface p-6 sm:p-8 rounded-2xl border border-govborder shadow-sm space-y-5">
          <div className="border-b border-govborder pb-3">
            <h2 className="text-sm font-bold text-navy-800">Citizen & Official Login</h2>
            <p className="text-xs text-mutedtext">Enter your registered email and password</p>
          </div>

          {error && (
            <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs flex items-center gap-2">
              <AlertCircle className="w-4 h-4 flex-shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-navy-800">Email Address</label>
              <div className="relative">
                <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
                <input
                  type="email"
                  required
                  placeholder="name@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-govborder focus:outline-none focus:ring-2 focus:ring-govblue-500"
                />
              </div>
            </div>

            <div className="space-y-1">
              <div className="flex items-center justify-between text-xs">
                <label className="font-semibold text-navy-800">Password</label>
                <Link to="/forgot-password" className="text-govblue-600 hover:underline">
                  Forgot password?
                </Link>
              </div>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
                <input
                  type="password"
                  required
                  placeholder="••••••••"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-govborder focus:outline-none focus:ring-2 focus:ring-govblue-500"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full bg-govblue-600 hover:bg-govblue-500 disabled:opacity-50 text-white font-bold py-2.5 rounded-xl text-xs transition-colors shadow-sm flex items-center justify-center gap-2 cursor-pointer"
            >
              <span>{loading ? 'Signing In...' : 'Sign In'}</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </form>

          <div className="relative flex py-1 items-center">
            <div className="flex-grow border-t border-slate-200"></div>
            <span className="flex-shrink mx-3 text-[11px] font-semibold text-slate-400 uppercase">or</span>
            <div className="flex-grow border-t border-slate-200"></div>
          </div>

          <button
            type="button"
            onClick={loginWithGoogle}
            className="w-full bg-white hover:bg-slate-50 border border-slate-300 text-slate-700 font-bold py-2.5 rounded-xl text-xs transition-colors shadow-sm flex items-center justify-center gap-2 cursor-pointer"
          >
            <svg className="w-4 h-4" viewBox="0 0 24 24">
              <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17z" />
              <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24z" />
              <path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14z" />
              <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96z" />
            </svg>
            <span>Continue with Google (Gmail)</span>
          </button>

          <div className="text-center pt-2 border-t border-slate-100 text-xs text-mutedtext">
            Don't have an account?{' '}
            <Link to="/register" className="font-bold text-govblue-600 hover:underline">
              Create an Account
            </Link>
          </div>
        </div>

        {/* Secondary: Evaluator / Demo Role Testing Card (Placed at the bottom, disabled when backend DEMO_MODE=false) */}
        {demoEnabled && (
        <div className="bg-surface p-4 rounded-2xl border border-dashed border-slate-300 shadow-sm space-y-3">
          <button
            type="button"
            onClick={() => setShowDemoLogins(!showDemoLogins)}
            className="w-full flex items-center justify-between text-xs font-bold text-slate-700 hover:text-navy-900 cursor-pointer"
          >
            <div className="flex items-center gap-1.5">
              <UserCheck className="w-4 h-4 text-govblue-600" />
              <span>Hackathon Evaluator / Demo Quick Switch</span>
            </div>
            {showDemoLogins ? <ChevronUp className="w-4 h-4 text-slate-400" /> : <ChevronDown className="w-4 h-4 text-slate-400" />}
          </button>

          {showDemoLogins && (
            <div className="pt-2 border-t border-slate-100 space-y-2">
              <p className="text-[11px] text-mutedtext">Click any role to test instant authenticated workflows:</p>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <button
                  onClick={() => handleDemoLogin('citizen')}
                  className="px-2.5 py-1.5 rounded-lg bg-white border border-slate-200 hover:border-govblue-500 text-slate-700 font-semibold text-left transition-colors flex items-center justify-between cursor-pointer"
                >
                  <span>Citizen (Sample)</span>
                  <span className="text-[10px] text-govblue-600 font-bold">&rarr;</span>
                </button>
                <button
                  onClick={() => handleDemoLogin('department_officer')}
                  className="px-2.5 py-1.5 rounded-lg bg-white border border-slate-200 hover:border-govblue-500 text-slate-700 font-semibold text-left transition-colors flex items-center justify-between cursor-pointer"
                >
                  <span>Field Officer</span>
                  <span className="text-[10px] text-govblue-600 font-bold">&rarr;</span>
                </button>
                <button
                  onClick={() => setShowDeptHeads(!showDeptHeads)}
                  className="px-2.5 py-1.5 rounded-lg bg-white border border-slate-200 hover:border-govblue-500 text-slate-700 font-semibold text-left transition-colors flex items-center justify-between cursor-pointer"
                >
                  <span>Dept Head ({DEPARTMENT_HEAD_DEMO_ACCOUNTS.length})</span>
                  <span className="text-[10px] text-govblue-600 font-bold">{showDeptHeads ? '▲' : '▼'}</span>
                </button>
                <button
                  onClick={() => handleDemoLogin('system_admin')}
                  className="px-2.5 py-1.5 rounded-lg bg-white border border-slate-200 hover:border-govblue-500 text-slate-700 font-semibold text-left transition-colors flex items-center justify-between cursor-pointer"
                >
                  <span>System Admin</span>
                  <span className="text-[10px] text-govblue-600 font-bold">&rarr;</span>
                </button>
              </div>

              {showDeptHeads && (
                <div className="pt-2 border-t border-slate-100 space-y-1.5">
                  <p className="text-[11px] font-semibold text-navy-800">Select Department Head Account:</p>
                  <div className="max-h-56 overflow-y-auto space-y-1.5 pr-1">
                    {DEPARTMENT_HEAD_DEMO_ACCOUNTS.map((head) => (
                      <button
                        key={head.email}
                        type="button"
                        onClick={() => handleDemoLogin('department_head', head.email)}
                        className="w-full px-3 py-2 rounded-lg bg-white border border-slate-200 hover:border-govblue-500 hover:bg-blue-50/40 text-left transition-colors flex items-center justify-between gap-2 cursor-pointer"
                      >
                        <div className="min-w-0">
                          <div className="text-xs font-bold text-navy-800 truncate">{head.department_name}</div>
                          <div className="text-[11px] text-slate-600 truncate">
                            {head.full_name} · <span className="font-mono text-[10px] text-slate-400">{head.email}</span>
                          </div>
                        </div>
                        <span className="text-[10px] font-bold text-govblue-600 flex-shrink-0">Sign In &rarr;</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
        )}
      </div>
    </div>
  );
};
