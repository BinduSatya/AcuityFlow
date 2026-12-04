import { routes } from '@vercel/config/v1';

const apiOrigin = process.env.ACUITY_API_ORIGIN;

if (!apiOrigin) throw new Error('Set ACUITY_API_ORIGIN to your HTTPS backend origin.');
const upstream = new URL(apiOrigin);
if (upstream.protocol !== 'https:' || upstream.origin !== apiOrigin.replace(/\/$/, '')) {
  throw new Error('ACUITY_API_ORIGIN must be an HTTPS origin.');
}

export const config = {
  rewrites: [
    routes.rewrite('/api/v2/:path*', `${upstream.origin}/api/v2/:path*`),
  ],
};
