import { env } from '../config/env.ts';

export class ApiError extends Error {
  readonly status: number;
  readonly details?: unknown;

  constructor(status: number, message: string, details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.details = details;
  }
}

async function request(path: string, init: RequestInit = {}) {
  if (!path.startsWith('/') || path.startsWith('//')) throw new Error('Invalid API path.');
  const headers = new Headers(init.headers);
  const method = init.method || 'GET';
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const csrf = document.cookie.split(';').map(value => value.trim())
      .find(value => value.startsWith('af_native_csrf='))?.slice('af_native_csrf='.length);
    if (csrf) headers.set('X-CSRF-Token', decodeURIComponent(csrf));
  }
  const result = await fetch(`${env.apiBaseUrl}${path}`, { ...init, headers, credentials: 'same-origin' });
  if (!result.ok) {
    const details = await result.json().catch(() => null);
    const validation = Array.isArray(details?.detail) ? details.detail.map(
      (entry: { loc: string[], msg: string }) => `${entry.loc.slice(1).join('.')}: ${entry.msg}`,
    ).join('; ') : details?.detail;
    if (result.status === 401 && !['/me', '/auth/login', '/invitations/accept', '/auth/password-reset'].includes(path)) {
      window.dispatchEvent(new Event('acuity-session-expired'));
    }
    throw new ApiError(result.status, details?.message || validation || `Request failed (${result.status})`, details);
  }
  return result;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init);
  return response.status === 204 ? undefined as T : response.json();
}

export function write<T = unknown>(path: string, method: string, data?: unknown) {
  return api<T>(path, { method, body: data === undefined ? undefined : JSON.stringify(data) });
}

export async function list<T>(path: string, signal?: AbortSignal): Promise<T[]> {
  const records: T[] = [];
  const separator = path.includes('?') ? '&' : '?';
  const limit = 100;
  for (let offset = 0; ; offset += limit) {
    const page = await api<T[]>(`${path}${separator}limit=${limit}&offset=${offset}`, { signal });
    records.push(...page);
    if (page.length < limit) return records;
  }
}

export function downloadFile(id: string, filename: string) {
  return download(`/review-files/${encodeURIComponent(id)}/download`, filename);
}

export async function download(path: string, filename: string) {
  const response = await request(path);
  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = objectUrl;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}
