import { env } from '../config/env';

export class ApiError extends Error {
  constructor(public status: number, message: string, public details?: unknown, public requestId?: string) {
    super(message);
    this.name = 'ApiError';
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  if (env.validationError) throw new Error(env.validationError);
  if (!path.startsWith('/') || path.startsWith('//')) throw new Error('API path must be relative to the configured base URL.');
  const csrf = document.cookie.split('; ').find(value => value.startsWith('af_csrf='))?.slice('af_csrf='.length);
  const response = await fetch(`${env.apiBaseUrl}${path}`, {
    ...init,
    headers: { ...(init?.body ? { 'Content-Type': 'application/json' } : {}), ...(csrf ? { 'X-CSRF-Token': decodeURIComponent(csrf) } : {}), ...init?.headers },
    credentials: 'include',
  });
  if (!response.ok) {
    const details: unknown = await response.json().catch(() => null);
    const message = typeof details === 'object' && details !== null && 'message' in details && typeof details.message === 'string'
      ? details.message
      : typeof details === 'object' && details !== null && 'detail' in details && typeof details.detail === 'string'
        ? details.detail : `Request failed (${response.status})`;
    throw new ApiError(response.status, message, details, response.headers.get('x-request-id') ?? undefined);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
