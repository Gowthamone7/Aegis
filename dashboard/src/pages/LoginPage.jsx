import React, { useState, useEffect, useRef } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Cpu, ArrowRight, Lock, User, Building2, Mail, UserPlus, CheckCircle2, AlertTriangle } from 'lucide-react';
import { login, signup, previewInvite, getOAuthProviders, completeOAuthLogin } from '../api.js';

export default function LoginPage() {
  const [searchParams] = useSearchParams();
  const inviteToken = (searchParams.get('invite') || '').trim();

  const [mode, setMode] = useState(inviteToken ? 'signup' : 'signin'); // 'signin' | 'signup'
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [tenant, setTenant] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [email, setEmail] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const [inviteInfo, setInviteInfo] = useState(null);
  const [inviteError, setInviteError] = useState('');
  const [inviteLoading, setInviteLoading] = useState(false);

  const [oauthProviders, setOauthProviders] = useState({ github: false, google: false });
  const [oauthProcessing, setOauthProcessing] = useState(false);
  const oauthHandledRef = useRef(false);

  const navigate = useNavigate();

  useEffect(() => {
    let active = true;
    getOAuthProviders().then((data) => {
      if (active && data) {
        setOauthProviders({
          github: Boolean(data.github),
          google: Boolean(data.google),
        });
      }
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const oauthErr = (searchParams.get('oauth_error') || '').trim();
    if (oauthErr) {
      setError(`OAuth sign-in failed: ${oauthErr}`);
    }

    if (oauthHandledRef.current) return;
    const rawHash = window.location.hash ? window.location.hash.slice(1) : '';
    const hashParams = new URLSearchParams(rawHash);
    const oauthToken = (hashParams.get('oauth_token') || '').trim();
    if (!oauthToken) return;

    oauthHandledRef.current = true;
    setOauthProcessing(true);
    setError('');
    window.history.replaceState(null, '', window.location.pathname);
    completeOAuthLogin(oauthToken)
      .then(() => {
        navigate('/', { replace: true });
      })
      .catch((err) => {
        setError(err.message || 'OAuth authentication failed');
        setOauthProcessing(false);
      });
  }, [navigate, searchParams]);

  useEffect(() => {
    if (!inviteToken) return;
    let active = true;
    setMode('signup');
    setInviteLoading(true);
    setInviteError('');
    previewInvite(inviteToken)
      .then((info) => {
        if (!active) return;
        setInviteInfo(info);
        setTenant(info.tenant || '');
        if (info.email) setEmail(info.email);
      })
      .catch((err) => {
        if (!active) return;
        setInviteInfo(null);
        setInviteError(err.message || 'Invite link is invalid or expired.');
      })
      .finally(() => {
        if (active) setInviteLoading(false);
      });
    return () => {
      active = false;
    };
  }, [inviteToken]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    if (mode === 'signup' && inviteToken && !inviteInfo) {
      setError(inviteError || 'This invite link is no longer valid.');
      return;
    }
    setLoading(true);
    try {
      if (mode === 'signup') {
        await signup({
          username,
          password,
          tenant: inviteInfo ? inviteInfo.tenant : tenant,
          display_name: displayName,
          email,
          invite_token: inviteToken && inviteInfo ? inviteToken : undefined,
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

  const inviteBlocked = mode === 'signup' && Boolean(inviteToken) && (inviteLoading || Boolean(inviteError));
  const hasOAuth = oauthProviders.github || oauthProviders.google;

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

          {/* Invite Banner */}
          {mode === 'signup' && inviteToken && inviteLoading && (
            <div className="p-3 rounded-lg bg-brand-elevated border border-brand-border text-xs text-brand-textMuted font-mono">
              Validating invite link…
            </div>
          )}
          {mode === 'signup' && inviteInfo && (
            <div className="p-3 rounded-lg bg-brand-success/10 border border-brand-success/30 text-xs text-brand-success flex items-start gap-2">
              <CheckCircle2 className="w-4 h-4 flex-shrink-0 mt-0.5" />
              <span>
                You&apos;ve been invited to join <strong className="font-mono">{inviteInfo.tenant}</strong> as{' '}
                <strong className="font-mono">{inviteInfo.role}</strong>.
              </span>
            </div>
          )}
          {mode === 'signup' && inviteError && (
            <div className="p-3 rounded-lg bg-brand-danger/15 border border-brand-danger/30 text-xs text-brand-danger flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
              <span>{inviteError}</span>
            </div>
          )}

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
                      readOnly={Boolean(inviteInfo)}
                      disabled={Boolean(inviteInfo)}
                      className="w-full bg-brand-elevated border border-brand-border rounded-lg pl-9 pr-3 py-2 text-xs text-brand-textPrimary placeholder:text-brand-textMuted focus:outline-none focus:border-brand-accent font-mono disabled:opacity-70"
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

            {mode === 'signup' && !inviteInfo && !inviteError && (
              <p className="text-[11px] text-brand-textMuted">
                New accounts are created with the <span className="font-mono text-brand-secondary">developer</span> role. Manager privileges must be granted via invite link or by a tenant manager/admin.
              </p>
            )}

            {error && (
              <div className="p-3 rounded-lg bg-brand-danger/15 border border-brand-danger/30 text-xs font-semibold text-brand-danger">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading || inviteBlocked || oauthProcessing}
              className="w-full flex items-center justify-center gap-2 py-2.5 rounded-lg text-xs font-semibold bg-brand-accent hover:bg-brand-accentHover text-white transition shadow-glow disabled:opacity-50"
            >
              {oauthProcessing ? (
                <span>Completing SSO sign-in…</span>
              ) : loading ? (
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

          {hasOAuth && !inviteToken && (
            <div className="space-y-3 pt-1">
              <div className="relative flex items-center">
                <div className="flex-grow border-t border-brand-border"></div>
                <span className="px-3 text-[10px] font-mono uppercase tracking-wider text-brand-textMuted">
                  or continue with
                </span>
                <div className="flex-grow border-t border-brand-border"></div>
              </div>

              <div className="space-y-2">
                {oauthProviders.github && (
                  <a
                    href="/api/auth/oauth/github/login"
                    className="w-full flex items-center justify-center gap-2.5 py-2.5 px-3 rounded-lg text-xs font-semibold bg-brand-elevated hover:bg-brand-card border border-brand-border hover:border-brand-accent/60 text-brand-textPrimary transition"
                  >
                    <svg className="w-4 h-4 fill-current" viewBox="0 0 24 24" aria-hidden="true">
                      <path d="M12 .5C5.65.5.5 5.65.5 12c0 5.08 3.29 9.39 7.86 10.91.58.11.79-.25.79-.55 0-.27-.01-1.17-.02-2.12-3.2.69-3.87-1.36-3.87-1.36-.52-1.33-1.28-1.68-1.28-1.68-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.76 2.7 1.25 3.36.96.1-.75.4-1.25.73-1.54-2.55-.29-5.24-1.28-5.24-5.68 0-1.26.45-2.28 1.19-3.09-.12-.29-.52-1.46.11-3.04 0 0 .97-.31 3.18 1.18a11.04 11.04 0 0 1 5.79 0c2.2-1.49 3.17-1.18 3.17-1.18.63 1.58.23 2.75.11 3.04.74.81 1.19 1.83 1.19 3.09 0 4.41-2.69 5.38-5.25 5.67.41.35.78 1.05.78 2.12 0 1.53-.01 2.76-.01 3.14 0 .31.21.67.8.55A11.51 11.51 0 0 0 23.5 12C23.5 5.65 18.35.5 12 .5Z" />
                    </svg>
                    <span>Continue with GitHub</span>
                  </a>
                )}

                {oauthProviders.google && (
                  <a
                    href="/api/auth/oauth/google/login"
                    className="w-full flex items-center justify-center gap-2.5 py-2.5 px-3 rounded-lg text-xs font-semibold bg-brand-elevated hover:bg-brand-card border border-brand-border hover:border-brand-accent/60 text-brand-textPrimary transition"
                  >
                    <svg className="w-4 h-4" viewBox="0 0 24 24" aria-hidden="true">
                      <path fill="#EA4335" d="M12 10.2v3.9h5.45c-.24 1.26-.96 2.33-2.04 3.05l3.3 2.56c1.92-1.77 3.03-4.38 3.03-7.48 0-.72-.06-1.41-.19-2.03H12Z" />
                      <path fill="#34A853" d="M12 22c2.75 0 5.06-.91 6.74-2.46l-3.3-2.56c-.91.61-2.08.97-3.44.97-2.64 0-4.88-1.78-5.68-4.18H2.9v2.63A10 10 0 0 0 12 22Z" />
                      <path fill="#4A90E2" d="M6.32 13.77A6.01 6.01 0 0 1 6 12c0-.61.11-1.2.32-1.77V7.6H2.9A10 10 0 0 0 2 12c0 1.61.39 3.13 1.07 4.4l3.25-2.63Z" />
                      <path fill="#FBBC05" d="M12 6.05c1.5 0 2.84.52 3.9 1.53l2.92-2.92C17.05 2.99 14.74 2 12 2A10 10 0 0 0 2.9 7.6l3.42 2.63C7.12 7.83 9.36 6.05 12 6.05Z" />
                    </svg>
                    <span>Continue with Google</span>
                  </a>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
