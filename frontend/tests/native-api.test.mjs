import assert from 'node:assert/strict';
import { test } from 'node:test';
import { ApiError, api, list, write } from '../src/api/client.ts';

test('native session requests and writes use the same-origin v2 route and CSRF token', async context => {
  const previous = globalThis.document;
  globalThis.document = { cookie: 'af_csrf=legacy; af_native_csrf=native%2Btoken' };
  context.after(() => { globalThis.document = previous; });

  const requests = [];
  context.mock.method(globalThis, 'fetch', async (url, options) => {
    requests.push([url, options]);
    return Response.json({ id: 'native' });
  });

  assert.deepEqual(await api('/me'), { id: 'native' });
  assert.deepEqual(await write('/work-items/native', 'PATCH', { version: 2, status: 'done' }), { id: 'native' });
  assert.equal(requests[0][0], '/api/v2/me');
  assert.equal(requests[0][1].credentials, 'same-origin');
  assert.equal(requests[0][1].headers.has('X-CSRF-Token'), false);
  assert.equal(requests[1][0], '/api/v2/work-items/native');
  assert.equal(requests[1][1].headers.get('X-CSRF-Token'), 'native+token');
  assert.equal(requests[1][1].headers.get('Content-Type'), 'application/json');
  assert.deepEqual(JSON.parse(requests[1][1].body), { version: 2, status: 'done' });
  await assert.rejects(() => api('//another-host/path'), /Invalid API path/);
});

test('lists retain route filters and read subsequent offset pages', async context => {
  const requested = [];
  context.mock.method(globalThis, 'fetch', async path => {
    requested.push(path);
    return Response.json(requested.length === 1 ? Array.from({ length: 100 }, (_, i) => i) : [100]);
  });
  const records = await list('/evidence?project_id=project');
  assert.equal(records.length, 101);
  assert.deepEqual(requested, [
    '/api/v2/evidence?project_id=project&limit=100&offset=0',
    '/api/v2/evidence?project_id=project&limit=100&offset=100',
  ]);
});

test('native API preserves FastAPI domain failures', async context => {
  context.mock.method(globalThis, 'fetch', async () => Response.json({ code: 'HTTP_409', message: 'Work item version changed' }, { status: 409 }));
  await assert.rejects(() => api('/work-items/native'), error => error instanceof ApiError && error.status === 409 && error.message === 'Work item version changed');
});

test('Vercel config forwards only native API paths to the configured HTTPS backend', async context => {
  const previous = process.env.ACUITY_API_ORIGIN;
  process.env.ACUITY_API_ORIGIN = 'https://backend.example.test';
  context.after(() => {
    if (previous === undefined) delete process.env.ACUITY_API_ORIGIN;
    else process.env.ACUITY_API_ORIGIN = previous;
  });
  const { config } = await import('../vercel.mjs');
  assert.deepEqual(config.rewrites, [
    { source: '/api/v2/:path*', destination: 'https://backend.example.test/api/v2/:path*' },
  ]);
});
