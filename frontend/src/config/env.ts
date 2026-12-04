const rawBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim() || 'http://localhost:8000/api/v1';
const validationError = !/^https?:\/\/[^/]+\/api\/v1\/?$/.test(rawBaseUrl)
  ? 'VITE_API_BASE_URL must point to the backend /api/v1 endpoint.'
  : null;

export const env = {
  apiBaseUrl: rawBaseUrl.replace(/\/$/, ''),
  validationError,
} as const;
