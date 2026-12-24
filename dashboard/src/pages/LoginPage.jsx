import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Cpu, ArrowRight, Lock, User, Building2, Mail, UserPlus } from 'lucide-react';
import { login, signup } from '../api.js';

export default function LoginPage() {
  const [mode, setMode] = useState('signin'); // 'signin' | 'signup'
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [tenant, setTenant] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [email, setEmail] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      if (mode === 'signup') {
        await signup({
          username,
          password,
          tenant,
          display_name: displayName,
          email,
        });
      } else {
        await login(username, password);
      }
      navigate('/');
    } catch (err) {
      setError(err.message || (mode === 'signup' ? 'Registration failed' : 'Authentication failed'));
    } finally {
      setLoading(false);
    }
  };

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setError('');
  };

  return (
    <div className="min-h-screen bg-brand-bg flex items-center justify-center p-4 selection:bg-brand-accent selection:text-white">
      <div className="absolute inset-0 overflow-hidden pointer-events-none opacity-40">
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[500px] h-[500px] bg-brand-elevated/50 rounded-full blur-3xl"></div>
      </div>

      <div className="relative w-full max-w-md space-y-6">
        {/* Brand Header */}
        <div className="text-center space-y-2">
          <div className="inline-flex items-center justify-center w-12 h-12 rounded-xl bg-brand-accent shadow-sm mb-2">
            <Cpu className="w-6 h-6 text-white" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-brand-textPrimary">
            AEGIS
          </h1>
          <p className="text-xs text-brand-textMuted">
            Trustworthy Multi-Agent Operations · DevGuard + CodeGuard
          </p>
        </div>

        {/* Auth Card */}
        <div className="bg-brand-card border border-brand-border rounded-2xl shadow-card p-6 sm:p-8 space-y-5">
          {/* Mode Toggle */}
          <div className="grid grid-cols-2 gap-1 p-1 rounded-lg bg-brand-elevated border border-brand-border">
            <button
              type="button"
              onClick={() => switchMode('signin')}
              className={`py-1.5 rounded-md text-xs font-semibold transition ${
                mode === 'signin'
                  ? 'bg-brand-accent text-white shadow-sm'
                  : 'text-brand-textMuted hover:text-brand-textPrimary'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => switchMode('signup')}
              className={`py-1.5 rounded-md text-xs font-semibold transition ${
                mode === 'signup'
                  ? 'bg-brand-accent text-white shadow-sm'
                  : 'text-brand-textMuted hover:text-brand-textPrimary'
              }`}
            >
              Sign Up
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-brand-textSecondary block">
                Username
              </label>
              <div className="relative">
                <User className="w-4 h-4 text-brand-textMuted absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="you@org"
                  required
                  autoComplete="username"
                  className="w-full bg-brand-elevated border border-brand-border rounded-lg pl-9 pr-3 py-2 text-xs text-brand-textPrimary placeholder:text-brand-textMuted focus:outline-none focus:border-brand-accent font-mono"
                />
              </div>
            </div>

            {mode === 'signup' && (
              <>
                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-brand-textSecondary block">
                    Tenant Organization
                  </label>
                  <div className="relative">
                    <Building2 className="w-4 h-4 text-brand-textMuted absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      value={tenant}
                      onChange={(e) => setTenant(e.target.value)}
                      placeholder="acme"
                      required
                      className="w-full bg-brand-elevated border border-brand-border rounded-lg pl-9 pr-3 py-2 text-xs text-brand-textPrimary placeholder:text-brand-textMuted focus:outline-none focus:border-brand-accent font-mono"
                    />
                  </div>
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-brand-textSecondary block">
                    Display Name <span className="text-brand-textMuted font-normal">(optional)</span>
                  </label>
                  <input
                    type="text"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="Alex Rivera"
                    className="w-full bg-brand-elevated border border-brand-border rounded-lg px-3 py-2 text-xs text-brand-textPrimary placeholder:text-brand-textMuted focus:outline-none focus:border-brand-accent"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-brand-textSecondary block">
                    Email <span className="text-brand-textMuted font-normal">(optional)</span>
                  </label>
                  <div className="relative">
                    <Mail className="w-4 h-4 text-brand-textMuted absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="alex@company.com"
                      className="w-full bg-brand-elevated border border-brand-border rounded-lg pl-9 pr-3 py-2 text-xs text-brand-textPrimary placeholder:text-brand-textMuted focus:outline-none focus:border-brand-accent font-mono"
                    />
                  </div>
                </div>
              </>
            )}

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-brand-textSecondary block">
                Password
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-brand-textMuted absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={mode === 'signup' ? 'Min 10 characters' : '••••••••'}
                  minLength={mode === 'signup' ? 10 : undefined}
                  required
                  autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
                  className="w-full bg-brand-elevated border border-brand-border rounded-lg pl-9 pr-3 py-2 text-xs text-brand-textPrimary placeholder:text-brand-textMuted focus:outline-none focus:border-brand-accent font-mono"
                />
              </div>
            </div>

            {mode === 'signup' && (
              <p className="text-[11px] text-brand-textMuted">
                New accounts are created with the <span className="font-mono text-brand-secondary">developer</span> role. Manager privileges must be granted by a tenant manager or admin.
              </p>
            )}

            {error && (
              <div className="p-3 rounded-lg bg-brand-danger/15 border border-brand-danger/30 text-xs font-semibold text-brand-danger">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full flex items-center justify-center gap-2 py-2.5 rounded-lg text-xs font-semibold bg-brand-accent hover:bg-brand-accentHover text-white transition shadow-glow disabled:opacity-50"
            >
              {loading ? (
                <span>{mode === 'signup' ? 'Creating account…' : 'Authenticating…'}</span>
              ) : mode === 'signup' ? (
                <>
                  <UserPlus className="w-3.5 h-3.5" />
                  <span>Create Account</span>
                </>
              ) : (
                <>
                  <span>Sign In to Workspace</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </>
              )}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
