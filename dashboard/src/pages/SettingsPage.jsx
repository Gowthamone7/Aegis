import React, { useState, useEffect } from 'react';
import {
  Settings,
  Server,
  Activity,
  User,
  Users,
  Lock,
  Link2,
  Copy,
  Check,
  Trash2,
  CheckCircle2,
  AlertTriangle,
} from 'lucide-react';
import {
  getCurrentUser,
  getMe,
  updateMe,
  changePassword,
  listUsers,
  updateUserRole,
  createInvite,
  listInvites,
  revokeInvite,
} from '../api.js';
import AegisLoader from '../components/AegisLoader.jsx';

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

  const [teamUsers, setTeamUsers] = useState([]);
  const [pendingRoles, setPendingRoles] = useState({});
  const [teamLoading, setTeamLoading] = useState(false);
  const [teamSavingId, setTeamSavingId] = useState(null);
  const [teamMsg, setTeamMsg] = useState(null);

  const [invites, setInvites] = useState([]);
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState('developer');
  const [inviteHours, setInviteHours] = useState(48);
  const [inviteCreating, setInviteCreating] = useState(false);
  const [generatedInvite, setGeneratedInvite] = useState(null);
  const [copiedInvite, setCopiedInvite] = useState(false);
  const [inviteMsg, setInviteMsg] = useState(null);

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
  const canManageTeam = activeUser?.role === 'manager' || activeUser?.role === 'admin';
  const roleOptions = activeUser?.role === 'admin'
    ? ['viewer', 'developer', 'manager', 'admin']
    : ['viewer', 'developer', 'manager'];

  useEffect(() => {
    if (!canManageTeam) return;
    let active = true;
    setTeamLoading(true);
    Promise.all([listUsers(), listInvites()])
      .then(([rows, invRows]) => {
        if (!active) return;
        setTeamUsers(rows || []);
        setInvites(invRows || []);
        const initRoles = {};
        (rows || []).forEach((u) => {
          initRoles[u.id] = u.role;
        });
        setPendingRoles(initRoles);
      })
      .catch((err) => {
        if (active) setTeamMsg({ type: 'error', text: err.message || 'Failed to load team members.' });
      })
      .finally(() => {
        if (active) setTeamLoading(false);
      });
    return () => {
      active = false;
    };
  }, [canManageTeam]);

  const handleCreateInvite = async (e) => {
    e.preventDefault();
    setInviteMsg(null);
    setGeneratedInvite(null);
    setCopiedInvite(false);
    setInviteCreating(true);
    try {
      const created = await createInvite({
        email: inviteEmail.trim() || undefined,
        role: inviteRole,
        expires_hours: Number(inviteHours),
      });
      setGeneratedInvite(created);
      setInviteEmail('');
      const refreshed = await listInvites();
      setInvites(refreshed || []);
      setInviteMsg({ type: 'success', text: `One-time ${created.role} invite created.` });
    } catch (err) {
      setInviteMsg({ type: 'error', text: err.message || 'Failed to generate invite link.' });
    } finally {
      setInviteCreating(false);
    }
  };

  const handleCopyInvite = async () => {
    if (!generatedInvite?.invite_url) return;
    try {
      await navigator.clipboard.writeText(generatedInvite.invite_url);
      setCopiedInvite(true);
      setTimeout(() => setCopiedInvite(false), 2000);
    } catch {
      setInviteMsg({ type: 'error', text: 'Clipboard copy failed — copy the link manually.' });
    }
  };

  const handleRevokeInvite = async (inviteId) => {
    setInviteMsg(null);
    try {
      await revokeInvite(inviteId);
      setInvites((prev) => prev.filter((i) => i.id !== inviteId));
      setInviteMsg({ type: 'success', text: `Invite #${inviteId} revoked.` });
    } catch (err) {
      setInviteMsg({ type: 'error', text: err.message || 'Failed to revoke invite.' });
    }
  };

  const handleSaveRole = async (targetUser) => {
    const newRole = pendingRoles[targetUser.id];
    if (!newRole || newRole === targetUser.role) return;
    setTeamMsg(null);
    setTeamSavingId(targetUser.id);
    try {
      const updated = await updateUserRole(targetUser.id, newRole);
      setTeamUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      setPendingRoles((prev) => ({ ...prev, [updated.id]: updated.role }));
      setTeamMsg({
        type: 'success',
        text: `Updated ${updated.username} role to ${updated.role}.`,
      });
    } catch (err) {
      setTeamMsg({ type: 'error', text: err.message || 'Failed to update role.' });
    } finally {
      setTeamSavingId(null);
    }
  };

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

      {/* Team & Role Management (Managers & Admins only) */}
      {canManageTeam && (
        <div className="bg-brand-card border border-brand-border rounded-xl shadow-card overflow-hidden">
          <div className="p-4 border-b border-brand-border bg-brand-sidebar flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <h2 className="text-xs font-bold uppercase tracking-wider text-brand-textPrimary flex items-center gap-2">
              <Users className="w-4 h-4 text-brand-accent" />
              <span>Team & Role Management</span>
            </h2>
            <span className="text-[11px] font-mono text-brand-textMuted">
              {activeUser?.role === 'admin' ? 'Scope: All Tenants' : `Scope: ${activeUser?.tenant?.toUpperCase()} Tenant`}
            </span>
          </div>

          {teamMsg && (
            <div
              className={`mx-5 mt-4 p-2.5 rounded-lg border text-xs flex items-center gap-2 ${
                teamMsg.type === 'success'
                  ? 'bg-brand-success/10 border-brand-success/30 text-brand-success'
                  : 'bg-brand-danger/15 border-brand-danger/30 text-brand-danger'
              }`}
            >
              {teamMsg.type === 'success' ? (
                <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
              ) : (
                <AlertTriangle className="w-4 h-4 flex-shrink-0" />
              )}
              <span>{teamMsg.text}</span>
            </div>
          )}

          <div className="overflow-x-auto p-5">
            {teamLoading ? (
              <div className="py-10 flex items-center justify-center">
                <AegisLoader size="sm" label="Loading team members…" />
              </div>
            ) : teamUsers.length === 0 ? (
              <p className="text-xs text-brand-textMuted">No users found.</p>
            ) : (
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-brand-border text-[10px] font-bold uppercase tracking-wider text-brand-textMuted">
                    <th className="py-2 pr-4">User</th>
                    <th className="py-2 pr-4">Email</th>
                    {activeUser?.role === 'admin' && <th className="py-2 pr-4">Tenant</th>}
                    <th className="py-2 pr-4">Current Role</th>
                    <th className="py-2 pr-4">Created</th>
                    <th className="py-2 text-right">Update Role</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-brand-border/60 font-mono">
                  {teamUsers.map((u) => {
                    const isSelf = u.username === activeUser?.username;
                    const isProtectedAdmin = activeUser?.role !== 'admin' && u.role === 'admin';
                    const isDisabled = isSelf || isProtectedAdmin || teamSavingId === u.id;
                    const selectedRole = pendingRoles[u.id] ?? u.role;
                    const hasChange = selectedRole !== u.role;
                    return (
                      <tr key={u.id} className="hover:bg-brand-elevated/30 transition">
                        <td className="py-3 pr-4">
                          <div className="font-semibold text-brand-textPrimary font-sans">
                            {u.display_name || u.username}
                            {isSelf && (
                              <span className="ml-1.5 text-[10px] font-mono text-brand-textMuted">(you)</span>
                            )}
                          </div>
                          <div className="text-[11px] text-brand-textMuted">{u.username}</div>
                        </td>
                        <td className="py-3 pr-4 text-brand-textSecondary">{u.email || '—'}</td>
                        {activeUser?.role === 'admin' && (
                          <td className="py-3 pr-4 text-brand-secondary uppercase">{u.tenant}</td>
                        )}
                        <td className="py-3 pr-4">
                          <span className="px-2 py-0.5 rounded bg-brand-elevated border border-brand-border text-brand-accent capitalize">
                            {u.role}
                          </span>
                        </td>
                        <td className="py-3 pr-4 text-brand-textMuted text-[11px]">
                          {u.created_at ? new Date(u.created_at).toLocaleDateString() : '—'}
                        </td>
                        <td className="py-3 text-right">
                          <div className="inline-flex items-center gap-2 justify-end">
                            <select
                              value={selectedRole}
                              disabled={isDisabled}
                              onChange={(e) =>
                                setPendingRoles((prev) => ({ ...prev, [u.id]: e.target.value }))
                              }
                              title={isSelf ? 'You cannot change your own role' : isProtectedAdmin ? 'Only admins can modify admin accounts' : 'Select role'}
                              className="bg-brand-elevated border border-brand-border rounded px-2 py-1 text-xs text-brand-textPrimary focus:outline-none focus:border-brand-accent disabled:opacity-50"
                            >
                              {roleOptions.map((r) => (
                                <option key={r} value={r}>
                                  {r}
                                </option>
                              ))}
                            </select>
                            <button
                              type="button"
                              disabled={isDisabled || !hasChange}
                              onClick={() => handleSaveRole(u)}
                              className="px-3 py-1 rounded text-xs font-sans font-semibold bg-brand-accent hover:bg-brand-accentHover text-white transition disabled:opacity-40"
                            >
                              {teamSavingId === u.id ? 'Saving…' : 'Save'}
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>

          {/* One-Time Invite Links */}
          <div className="border-t border-brand-border p-5 space-y-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-brand-textPrimary flex items-center gap-2">
              <Link2 className="w-4 h-4 text-brand-secondary" />
              <span>Invite Member (One-Time Link)</span>
            </h3>

            <form onSubmit={handleCreateInvite} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
              <div className="sm:col-span-2 space-y-1">
                <label className="text-[11px] font-semibold text-brand-textSecondary block">
                  Email <span className="text-brand-textMuted font-normal">(optional)</span>
                </label>
                <input
                  type="email"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="teammate@company.com"
                  className="w-full bg-brand-elevated border border-brand-border rounded-lg px-3 py-2 text-xs text-brand-textPrimary placeholder:text-brand-textMuted focus:outline-none focus:border-brand-accent font-mono"
                />
              </div>
              <div className="space-y-1">
                <label className="text-[11px] font-semibold text-brand-textSecondary block">Role</label>
                <select
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value)}
                  className="w-full bg-brand-elevated border border-brand-border rounded-lg px-2.5 py-2 text-xs text-brand-textPrimary focus:outline-none focus:border-brand-accent font-mono"
                >
                  {roleOptions.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <label className="text-[11px] font-semibold text-brand-textSecondary block">Expires In</label>
                <select
                  value={inviteHours}
                  onChange={(e) => setInviteHours(Number(e.target.value))}
                  className="w-full bg-brand-elevated border border-brand-border rounded-lg px-2.5 py-2 text-xs text-brand-textPrimary focus:outline-none focus:border-brand-accent font-mono"
                >
                  <option value={24}>24 hours</option>
                  <option value={48}>48 hours</option>
                  <option value={168}>7 days</option>
                </select>
              </div>
              <div className="sm:col-span-4">
                <button
                  type="submit"
                  disabled={inviteCreating}
                  className="px-4 py-2 rounded-lg text-xs font-semibold bg-brand-accent hover:bg-brand-accentHover text-white transition disabled:opacity-50"
                >
                  {inviteCreating ? 'Generating…' : 'Generate Invite Link'}
                </button>
              </div>
            </form>

            {generatedInvite && (
              <div className="p-3.5 rounded-lg bg-brand-warning/10 border border-brand-warning/30 space-y-2">
                <p className="text-[11px] font-semibold text-brand-warning">
                  Shown only once — copy and share this link securely now (only its SHA-256 hash is stored).
                </p>
                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    type="text"
                    readOnly
                    value={generatedInvite.invite_url}
                    className="flex-1 bg-brand-bg border border-brand-border rounded px-2.5 py-1.5 text-[11px] font-mono text-brand-textPrimary"
                  />
                  <button
                    type="button"
                    onClick={handleCopyInvite}
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded text-xs font-semibold bg-brand-elevated hover:bg-brand-card border border-brand-border text-brand-textPrimary transition"
                  >
                    {copiedInvite ? <Check className="w-3.5 h-3.5 text-brand-success" /> : <Copy className="w-3.5 h-3.5" />}
                    <span>{copiedInvite ? 'Copied' : 'Copy Link'}</span>
                  </button>
                </div>
              </div>
            )}

            {inviteMsg && (
              <div
                className={`p-2.5 rounded-lg border text-xs flex items-center gap-2 ${
                  inviteMsg.type === 'success'
                    ? 'bg-brand-success/10 border-brand-success/30 text-brand-success'
                    : 'bg-brand-danger/15 border-brand-danger/30 text-brand-danger'
                }`}
              >
                {inviteMsg.type === 'success' ? (
                  <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
                ) : (
                  <AlertTriangle className="w-4 h-4 flex-shrink-0" />
                )}
                <span>{inviteMsg.text}</span>
              </div>
            )}

            {invites.length > 0 && (
              <div className="overflow-x-auto pt-1">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-brand-border text-[10px] font-bold uppercase tracking-wider text-brand-textMuted">
                      <th className="py-2 pr-4">Email</th>
                      <th className="py-2 pr-4">Role</th>
                      <th className="py-2 pr-4">Status</th>
                      <th className="py-2 pr-4">Expires</th>
                      <th className="py-2 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-brand-border/60 font-mono">
                    {invites.map((inv) => (
                      <tr key={inv.id} className="hover:bg-brand-elevated/30 transition">
                        <td className="py-2.5 pr-4 text-brand-textSecondary">{inv.email || 'Any email'}</td>
                        <td className="py-2.5 pr-4 text-brand-accent capitalize">{inv.role}</td>
                        <td className="py-2.5 pr-4">
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] uppercase border ${
                              inv.status === 'pending'
                                ? 'bg-brand-warning/10 text-brand-warning border-brand-warning/30'
                                : inv.status === 'used'
                                ? 'bg-brand-success/10 text-brand-success border-brand-success/30'
                                : 'bg-brand-elevated text-brand-textMuted border-brand-border'
                            }`}
                          >
                            {inv.status}
                          </span>
                        </td>
                        <td className="py-2.5 pr-4 text-[11px] text-brand-textMuted">
                          {inv.expires_at ? new Date(inv.expires_at).toLocaleString() : '—'}
                        </td>
                        <td className="py-2.5 text-right">
                          {inv.status === 'pending' ? (
                            <button
                              type="button"
                              onClick={() => handleRevokeInvite(inv.id)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-[11px] font-sans font-semibold text-brand-danger hover:bg-brand-danger/15 border border-brand-danger/30 transition"
                            >
                              <Trash2 className="w-3 h-3" />
                              <span>Revoke</span>
                            </button>
                          ) : (
                            <span className="text-[11px] text-brand-textMuted">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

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
