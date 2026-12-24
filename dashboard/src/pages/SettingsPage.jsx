import React, { useState, useEffect } from 'react';
import {
  Settings,
  Server,
  Activity,
  User,
  Lock,
  CheckCircle2,
  AlertTriangle,
} from 'lucide-react';
import { getCurrentUser, getMe, updateMe, changePassword } from '../api.js';

export default function SettingsPage() {
  const localUser = getCurrentUser();
  const [profile, setProfile] = useState(localUser || null);
  const [displayName, setDisplayName] = useState('');
  const [email, setEmail] = useState('');
  const [profileMsg, setProfileMsg] = useState(null);
  const [profileSaving, setProfileSaving] = useState(false);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [pwMsg, setPwMsg] = useState(null);
  const [pwSaving, setPwSaving] = useState(false);

  useEffect(() => {
    let active = true;
    getMe()
      .then((data) => {
        if (!active) return;
        setProfile(data);
        setDisplayName(data.display_name || '');
        setEmail(data.email || '');
      })
      .catch(() => {
        // Keep local user summary if fetch fails
      });
    return () => {
      active = false;
    };
  }, []);

  const handleProfileSave = async (e) => {
    e.preventDefault();
    setProfileMsg(null);
    setProfileSaving(true);
    try {
      const updated = await updateMe({
        display_name: displayName.trim() || null,
        email: email.trim() || null,
      });
      setProfile(updated);
      setDisplayName(updated.display_name || '');
      setEmail(updated.email || '');
      setProfileMsg({ type: 'success', text: 'Profile updated successfully.' });
    } catch (err) {
      setProfileMsg({ type: 'error', text: err.message || 'Failed to update profile.' });
    } finally {
      setProfileSaving(false);
    }
  };

  const handlePasswordChange = async (e) => {
    e.preventDefault();
    setPwMsg(null);
    if (newPassword.length < 10) {
      setPwMsg({ type: 'error', text: 'New password must be at least 10 characters.' });
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwMsg({ type: 'error', text: 'New password and confirmation do not match.' });
      return;
    }
    setPwSaving(true);
    try {
      await changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPwMsg({ type: 'success', text: 'Password updated successfully.' });
    } catch (err) {
      setPwMsg({ type: 'error', text: err.message || 'Failed to update password.' });
    } finally {
      setPwSaving(false);
    }
  };

  const activeUser = profile || localUser;

  const systemProps = [
    { label: 'System Service', value: 'AEGIS', detail: 'DevGuard + CodeGuard' },
    { label: 'Agent Pipeline Version', value: 'v1.0.0-PROD', detail: 'Multi-agent remediation architecture' },
    { label: 'LLM Reasoning Provider', value: 'Groq openai/gpt-oss-20b / Ollama qwen2.5:3b', detail: 'Structured JSON with offline fallback' },
    { label: 'Embedding Architecture', value: 'Hybrid RAG: nomic-embed-text + BM25Okapi + RRF', detail: 'Full-corpus parallel retrieval (k=60)' },
    { label: 'Database & Concurrency', value: 'PostgreSQL 18 (psycopg 3 + Alembic)', detail: 'QueuePool, strict FK ON DELETE RESTRICT' },
    { label: 'Audit Log Integrity', value: 'SHA-256 Forward Hash Chain', detail: 'H_i = SHA-256(H_{i-1} || payload)' },
    { label: 'Active Tenant Context', value: `${activeUser?.tenant?.toUpperCase() || 'UNKNOWN'} Organization`, detail: 'Strict multi-tenant isolation' },
  ];

  return (
    <div className="space-y-6 animate-fadeIn">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-brand-border/60">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-brand-textPrimary flex items-center gap-2.5">
            <Settings className="w-6 h-6 text-brand-accent" />
            <span>Profile & System Settings</span>
          </h1>
          <p className="text-xs text-brand-textMuted mt-1">
            Manage your account profile, credentials, and runtime configuration telemetry.
          </p>
        </div>
        <div className="flex items-center gap-2 font-mono text-xs text-brand-success bg-brand-success/10 px-3 py-1.5 rounded-lg border border-brand-success/30">
          <Activity className="w-3.5 h-3.5" />
          <span>System Healthy</span>
        </div>
      </div>

      {/* User Profile & Password Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Profile Card */}
        <div className="bg-brand-card border border-brand-border rounded-xl shadow-card overflow-hidden">
          <div className="p-4 border-b border-brand-border bg-brand-sidebar">
            <h2 className="text-xs font-bold uppercase tracking-wider text-brand-textPrimary flex items-center gap-2">
              <User className="w-4 h-4 text-brand-accent" />
              <span>User Profile</span>
            </h2>
          </div>

          <form onSubmit={handleProfileSave} className="p-5 space-y-4">
            <div className="flex flex-wrap gap-2 text-[11px] font-mono">
              <span className="px-2.5 py-1 rounded bg-brand-elevated border border-brand-border text-brand-textPrimary">
                user: {activeUser?.username || '—'}
              </span>
              <span className="px-2.5 py-1 rounded bg-brand-elevated border border-brand-border text-brand-secondary uppercase">
                tenant: {activeUser?.tenant || '—'}
              </span>
              <span className="px-2.5 py-1 rounded bg-brand-accent/15 border border-brand-accent/30 text-brand-accent capitalize">
                role: {activeUser?.role || '—'}
              </span>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-brand-textSecondary block">
                Display Name
              </label>
              <input
                type="text"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="Your display name"
                className="w-full bg-brand-elevated border border-brand-border rounded-lg px-3 py-2 text-xs text-brand-textPrimary placeholder:text-brand-textMuted focus:outline-none focus:border-brand-accent"
              />
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-brand-textSecondary block">
                Email
              </label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                className="w-full bg-brand-elevated border border-brand-border rounded-lg px-3 py-2 text-xs text-brand-textPrimary placeholder:text-brand-textMuted focus:outline-none focus:border-brand-accent font-mono"
              />
            </div>

            {profileMsg && (
              <div
                className={`p-2.5 rounded-lg border text-xs flex items-center gap-2 ${
                  profileMsg.type === 'success'
                    ? 'bg-brand-success/10 border-brand-success/30 text-brand-success'
                    : 'bg-brand-danger/15 border-brand-danger/30 text-brand-danger'
                }`}
              >
                {profileMsg.type === 'success' ? (
                  <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
                ) : (
                  <AlertTriangle className="w-4 h-4 flex-shrink-0" />
                )}
                <span>{profileMsg.text}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={profileSaving}
              className="px-4 py-2 rounded-lg text-xs font-semibold bg-brand-accent hover:bg-brand-accentHover text-white transition disabled:opacity-50"
            >
              {profileSaving ? 'Saving…' : 'Save Profile'}
            </button>
          </form>
        </div>

        {/* Change Password Card */}
        <div className="bg-brand-card border border-brand-border rounded-xl shadow-card overflow-hidden">
          <div className="p-4 border-b border-brand-border bg-brand-sidebar">
            <h2 className="text-xs font-bold uppercase tracking-wider text-brand-textPrimary flex items-center gap-2">
              <Lock className="w-4 h-4 text-brand-warning" />
              <span>Change Password</span>
            </h2>
          </div>

          <form onSubmit={handlePasswordChange} className="p-5 space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-brand-textSecondary block">
                Current Password
              </label>
              <input
                type="password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                required
                autoComplete="current-password"
                className="w-full bg-brand-elevated border border-brand-border rounded-lg px-3 py-2 text-xs text-brand-textPrimary focus:outline-none focus:border-brand-accent font-mono"
              />
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-brand-textSecondary block">
                New Password
              </label>
              <input
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Min 10 characters"
                minLength={10}
                required
                autoComplete="new-password"
                className="w-full bg-brand-elevated border border-brand-border rounded-lg px-3 py-2 text-xs text-brand-textPrimary placeholder:text-brand-textMuted focus:outline-none focus:border-brand-accent font-mono"
              />
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-brand-textSecondary block">
                Confirm New Password
              </label>
              <input
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                minLength={10}
                required
                autoComplete="new-password"
                className="w-full bg-brand-elevated border border-brand-border rounded-lg px-3 py-2 text-xs text-brand-textPrimary focus:outline-none focus:border-brand-accent font-mono"
              />
            </div>

            {pwMsg && (
              <div
                className={`p-2.5 rounded-lg border text-xs flex items-center gap-2 ${
                  pwMsg.type === 'success'
                    ? 'bg-brand-success/10 border-brand-success/30 text-brand-success'
                    : 'bg-brand-danger/15 border-brand-danger/30 text-brand-danger'
                }`}
              >
                {pwMsg.type === 'success' ? (
                  <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
                ) : (
                  <AlertTriangle className="w-4 h-4 flex-shrink-0" />
                )}
                <span>{pwMsg.text}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={pwSaving}
              className="px-4 py-2 rounded-lg text-xs font-semibold bg-brand-accent hover:bg-brand-accentHover text-white transition disabled:opacity-50"
            >
              {pwSaving ? 'Updating…' : 'Update Password'}
            </button>
          </form>
        </div>
      </div>

      {/* Configuration Grid */}
      <div className="bg-brand-card border border-brand-border rounded-xl shadow-card overflow-hidden">
        <div className="p-4 border-b border-brand-border bg-brand-sidebar">
          <h2 className="text-xs font-bold uppercase tracking-wider text-brand-textPrimary flex items-center gap-2">
            <Server className="w-4 h-4 text-brand-secondary" />
            <span>Core System Parameters</span>
          </h2>
        </div>

        <div className="divide-y divide-brand-border font-mono text-xs">
          {systemProps.map((prop) => (
            <div key={prop.label} className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2 hover:bg-brand-elevated/40 transition">
              <div>
                <span className="font-semibold text-brand-textPrimary block">{prop.label}</span>
                <span className="text-[11px] text-brand-textMuted">{prop.detail}</span>
              </div>
              <span className="px-2.5 py-1 rounded bg-brand-elevated border border-brand-border text-brand-secondary font-bold text-xs self-start sm:self-auto">
                {prop.value}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
