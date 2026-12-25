const BASE = '/api';

function getToken() {
  return localStorage.getItem('aegis_token');
}

function getUser() {
  const raw = localStorage.getItem('aegis_user');
  try {
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

async function request(method, path, body) {
  const token = getToken();
  const headers = { 'Content-Type': 'application/json' };
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const res = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (res.status === 401) {
    localStorage.removeItem('aegis_token');
    localStorage.removeItem('aegis_user');
    window.location.href = '/login';
    throw new Error('Unauthorized');
  }

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }

  if (res.status === 204) return null;
  return res.json();
}

export async function login(username, password) {
  const res = await fetch(`${BASE}/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Login failed' }));
    let msg = 'Login failed';
    if (typeof err.detail === 'string') {
      msg = err.detail;
    } else if (Array.isArray(err.detail) && err.detail.length > 0) {
      msg = err.detail[0]?.msg || JSON.stringify(err.detail);
    } else if (typeof err.detail === 'object') {
      msg = JSON.stringify(err.detail);
    }
    throw new Error(msg);
  }

  const data = await res.json();
  localStorage.setItem('aegis_token', data.access_token);
  localStorage.setItem('aegis_user', JSON.stringify({
    username: data.username,
    tenant: data.tenant,
    role: data.role,
  }));
  return data;
}

export async function signup({ username, password, tenant, display_name, email, invite_token }) {
  const res = await fetch(`${BASE}/auth/signup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      username,
      password,
      tenant: tenant || undefined,
      display_name: display_name || undefined,
      email: email || undefined,
      invite_token: invite_token || undefined,
    }),
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Sign up failed' }));
    let msg = 'Sign up failed';
    if (typeof err.detail === 'string') {
      msg = err.detail;
    } else if (Array.isArray(err.detail) && err.detail.length > 0) {
      msg = err.detail[0]?.msg || JSON.stringify(err.detail);
    }
    throw new Error(msg);
  }

  const data = await res.json();
  localStorage.setItem('aegis_token', data.access_token);
  localStorage.setItem('aegis_user', JSON.stringify(data.user));
  return data;
}

export function logout() {
  localStorage.removeItem('aegis_token');
  localStorage.removeItem('aegis_user');
  window.location.href = '/login';
}

export async function getOAuthProviders() {
  try {
    const res = await fetch(`${BASE}/auth/oauth/providers`);
    if (!res.ok) return { github: false, google: false };
    return await res.json();
  } catch {
    return { github: false, google: false };
  }
}

export async function completeOAuthLogin(token) {
  localStorage.setItem('aegis_token', token);
  try {
    const res = await fetch(`${BASE}/users/me`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) {
      throw new Error('Could not complete OAuth session');
    }
    const user = await res.json();
    localStorage.setItem('aegis_user', JSON.stringify(user));
    return user;
  } catch (err) {
    localStorage.removeItem('aegis_token');
    localStorage.removeItem('aegis_user');
    throw err;
  }
}

export function getCurrentUser() {
  return getUser();
}

export function isAuthenticated() {
  return !!getToken();
}

export const get = (path) => request('GET', path);
export const post = (path, body) => request('POST', path, body);
export const patch = (path, body) => request('PATCH', path, body);
export const del = (path) => request('DELETE', path);

// Users & Profile
export const listUsers = () => get('/users');
export const getMe = () => get('/users/me');
export const updateMe = ({ display_name, email }) => patch('/users/me', { display_name, email });
export const changePassword = ({ current_password, new_password }) =>
  post('/users/me/password', { current_password, new_password });
export const updateUserRole = (userId, role) => patch(`/users/${userId}/role`, { role });

// One-Time Invites
export const createInvite = (payload) => post('/invites', payload);
export const listInvites = () => get('/invites');
export const revokeInvite = (id) => del(`/invites/${id}`);
export async function previewInvite(token) {
  const res = await fetch(`${BASE}/invites/preview/${encodeURIComponent(token)}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Invite link is invalid or expired' }));
    throw new Error(typeof err.detail === 'string' ? err.detail : 'Invite link is invalid or expired');
  }
  return res.json();
}

// Incidents
export const getIncidents = () => get('/incidents');
export const getIncident = (id) => get(`/incidents/${id}`);
export const mergeIncidentPR = (incidentId, payload = {}) => post(`/incidents/${incidentId}/pr/merge`, payload);
export const rejectIncidentPR = (incidentId, payload = {}) => post(`/incidents/${incidentId}/pr/reject`, payload);

/**
 * Stream the 5-agent trace via fetch + ReadableStream so JWT stays in Authorization header.
 */
export async function streamIncidentTrace(incidentId, { onStep, onComplete, onError, rerun = false, signal } = {}) {
  const token = getToken();
  const headers = { Accept: 'text/event-stream' };
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const qs = rerun ? '?rerun=true' : '';
  try {
    const res = await fetch(`${BASE}/incidents/${incidentId}/stream${qs}`, {
      method: 'GET',
      headers,
      signal,
    });

    if (res.status === 401) {
      localStorage.removeItem('aegis_token');
      localStorage.removeItem('aegis_user');
      window.location.href = '/login';
      throw new Error('Unauthorized');
    }

    if (!res.ok || !res.body) {
      const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
      throw new Error(err.detail || `Stream failed (HTTP ${res.status})`);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let completed = false;

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const chunks = buffer.split('\n\n');
      buffer = chunks.pop() || '';

      for (const chunk of chunks) {
        if (!chunk.trim()) continue;
        let eventName = 'message';
        const dataLines = [];
        for (const line of chunk.split('\n')) {
          if (line.startsWith('event:')) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith('data:')) {
            dataLines.push(line.slice(5).trim());
          }
        }
        if (dataLines.length === 0) continue;
        try {
          const payload = JSON.parse(dataLines.join('\n'));
          if (eventName === 'agent_step' && onStep) {
            onStep(payload);
          } else if (eventName === 'complete') {
            completed = true;
            if (onComplete) onComplete(payload);
          }
        } catch (parseErr) {
          if (onError) onError(parseErr);
        }
      }
    }

    if (!completed && onError) {
      onError(new Error('Stream closed before completion'));
    }
  } catch (err) {
    if (err?.name === 'AbortError') return;
    if (onError) onError(err);
  }
}

// Approvals
export const getApprovals = () => get('/approvals');
export const approve = (id) => post(`/approvals/${id}/approve`, {});
export const reject = (id) => post(`/approvals/${id}/reject`, {});

// Simulate
export const getScenarios = () => get('/scenarios');
export const simulate = (scenarioId) => post('/simulate', { scenario_id: scenarioId });

// Audit
export const getAudit = () => get('/audit');
export const verifyAudit = () => get('/audit/verify');

// Metrics
export const getMetrics = () => get('/metrics');

// Knowledge Base
export const getKnowledge = () => get('/knowledge');

