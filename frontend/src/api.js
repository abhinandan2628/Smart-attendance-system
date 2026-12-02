/**
 * api.js - Clean fetch() wrapper functions for the Smart Attendance System backend.
 *
 * Uses standard browser fetch() + localStorage token storage so 1st-year students
 * can easily trace every API call without Redux or complex query wrappers.
 */

const API_BASE =
  import.meta.env.VITE_API_BASE_URL ||
  (typeof window !== 'undefined' && window.location.port === '5173'
    ? `${window.location.protocol}//${window.location.hostname}:8000`
    : '');

const TOKEN_KEY = 'smart_attendance_token';
const USER_KEY = 'smart_attendance_user';

export function createIdempotencyKey() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function getLocalTodayIso() {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

export function formatLocalDateTime(isoString) {
  if (!isoString) return '-';
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return String(isoString);
  return dt.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function getSavedUser() {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function saveAuth(token, user) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

function buildQuery(params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      search.append(key, String(value));
    }
  });
  const queryStr = search.toString();
  return queryStr ? `?${queryStr}` : '';
}

async function request(path, options = {}) {
  const token = getToken();
  const headers = {
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers || {}),
  };

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });
  } catch {
    const offlineErr = new Error(
      'Cannot reach the Python backend server. Make sure FastAPI is running on port 8000.'
    );
    offlineErr.isOffline = true;
    throw offlineErr;
  }

  if (response.status === 401 && path !== '/api/auth/login') {
    clearAuth();
    window.dispatchEvent(new Event('auth-expired'));
  }

  const contentType = response.headers.get('content-type') || '';
  const data = contentType.includes('application/json')
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    const detail =
      typeof data === 'object' && data !== null && data.detail
        ? Array.isArray(data.detail)
          ? data.detail.map((item) => item.msg || JSON.stringify(item)).join(', ')
          : String(data.detail)
        : `Request failed (${response.status})`;
    const err = new Error(detail);
    err.status = response.status;
    throw err;
  }

  return data;
}

// Health & Auth
export const checkHealth = () => request('/api/health');

export const loginTeacher = (email, password) =>
  request('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });

export const getSettings = () => request('/api/settings');

export const updateSettings = (payload) =>
  request('/api/settings', {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });

// Students & Biometrics
export const getStudents = (filters = {}) =>
  request(`/api/students${buildQuery(filters)}`);

export const createStudent = (payload, idempotencyKey) =>
  request('/api/students', {
    method: 'POST',
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {},
    body: JSON.stringify(payload),
  });

export const updateStudent = (id, payload) =>
  request(`/api/students/${id}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });

export const deleteStudent = (id, idempotencyKey) =>
  request(`/api/students/${id}`, {
    method: 'DELETE',
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {},
  });

export const getStudentAttendance = (id) =>
  request(`/api/students/${id}/attendance`);

export const enrollStudentFace = (id, payload, idempotencyKey) =>
  request(`/api/students/${id}/enroll-face`, {
    method: 'POST',
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {},
    body: JSON.stringify(payload),
  });

export const deleteStudentBiometrics = (id) =>
  request(`/api/students/${id}/biometrics`, { method: 'DELETE' });

// Sessions & Live Recognition
export const getSessions = (filters = {}) =>
  request(`/api/sessions${buildQuery(filters)}`);

export const createSession = (payload, idempotencyKey) =>
  request('/api/sessions', {
    method: 'POST',
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {},
    body: JSON.stringify(payload),
  });

export const startSession = (id, idempotencyKey) =>
  request(`/api/sessions/${id}/start`, {
    method: 'PATCH',
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {},
  });

export const closeSession = (id, idempotencyKey) =>
  request(`/api/sessions/${id}/close`, {
    method: 'PATCH',
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {},
  });

export const recognizeSessionFrame = (id, payload) =>
  request(`/api/sessions/${id}/recognize-frame`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });

// Attendance & Reports
export const confirmSessionAttendance = (id, payload, idempotencyKey) =>
  request(`/api/sessions/${id}/confirm-attendance`, {
    method: 'POST',
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {},
    body: JSON.stringify(payload),
  });

export const getAttendanceRecords = (filters = {}) =>
  request(`/api/attendance${buildQuery(filters)}`);

export const updateAttendanceRecord = (id, payload, idempotencyKey) =>
  request(`/api/attendance/${id}`, {
    method: 'PATCH',
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {},
    body: JSON.stringify(payload),
  });

export const getReportsSummary = (filters = {}) =>
  request(`/api/reports/summary${buildQuery(filters)}`);

export async function downloadReportFile(type, filters = {}) {
  const token = getToken();
  const endpoint = type === 'pdf' ? '/api/reports/export/pdf' : '/api/reports/export/csv';
  const url = `${API_BASE}${endpoint}${buildQuery(filters)}`;

  let response;
  try {
    response = await fetch(url, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
  } catch {
    throw new Error(
      'Cannot reach the Python backend server. Make sure FastAPI is running on port 8000.'
    );
  }
  if (!response.ok) {
    throw new Error(`Failed to export ${type.toUpperCase()} report.`);
  }

  const blob = await response.blob();
  const disposition = response.headers.get('content-disposition') || '';
  const match = disposition.match(/filename="([^"]+)"/);
  const filename = match ? match[1] : `attendance_report.${type}`;

  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = objectUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(objectUrl);
}
