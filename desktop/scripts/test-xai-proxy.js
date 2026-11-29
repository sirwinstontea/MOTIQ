const assert = require('assert');
const http = require('http');
const { startXaiProxy, voiceFieldsForRenderer } = require('../src/xaiProxy');

function listen(server) {
  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => resolve(server.address()));
  });
}

async function post(url, { key, session, body }) {
  const target = new URL(url);
  const payload = Buffer.from(JSON.stringify(body));
  return new Promise((resolve, reject) => {
    const req = http.request(
      {
        hostname: target.hostname,
        port: target.port,
        path: target.pathname,
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Content-Length': payload.length,
          ...(key ? { 'X-Motiq-Key': key } : {}),
          ...(session ? { 'X-Motiq-Session': session } : {}),
        },
      },
      (res) => {
        const chunks = [];
        res.on('data', (c) => chunks.push(c));
        res.on('end', () => {
          resolve({ status: res.statusCode, body: Buffer.concat(chunks).toString('utf8') });
        });
      },
    );
    req.on('error', reject);
    req.end(payload);
  });
}

async function main() {
  const secret = 'xai-live-secret-value';
  let seen = null;
  let calls = 0;
  const upstream = http.createServer((req, res) => {
    calls += 1;
    const chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => {
      seen = {
        authorization: req.headers.authorization,
        path: req.url,
        body: Buffer.concat(chunks).toString('utf8'),
      };
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ value: 'client-secret' }));
    });
  });
  const addr = await listen(upstream);
  const proxy = await startXaiProxy({
    getKey: () => secret,
    getBridgeKey: () => 'bridge-key-12',
    getSession: () => 'session-token',
    upstream: `http://127.0.0.1:${addr.port}`,
  });
  assert.equal(proxy.address, '127.0.0.1');

  const missing = await post(`${proxy.url}/v1/responses`, { body: { input: 'hi' } });
  assert.equal(missing.status, 401);
  assert.equal(calls, 0);

  const noSession = await post(`${proxy.url}/v1/responses`, { key: 'bridge-key-12', body: { input: 'hi' } });
  assert.equal(noSession.status, 401);
  assert.equal(calls, 0);

  const ok = await post(`${proxy.url}/v1/realtime/client_secrets`, {
    key: 'bridge-key-12',
    session: 'session-token',
    body: { expires_after: { seconds: 300 } },
  });
  assert.equal(ok.status, 200);
  assert.equal(JSON.parse(ok.body).value, 'client-secret');
  assert.equal(seen.authorization, `Bearer ${secret}`);
  assert.equal(seen.path, '/v1/realtime/client_secrets');
  assert.equal(JSON.parse(seen.body).expires_after.seconds, 300);
  assert.equal(ok.body.includes(secret), false);

  const fields = voiceFieldsForRenderer({ hasKey: true, proxyUrl: proxy.url });
  const dumped = JSON.stringify({ ...fields, note: 'page config' });
  assert.equal(dumped.includes(secret), false);
  assert.equal(fields.EXPO_PUBLIC_XAI_API_KEY, '');
  assert.equal(fields.EXPO_PUBLIC_XAI_PROXY, proxy.url);
  assert.equal(fields.MOTIQ_HAS_XAI_KEY, '1');
  const cleared = voiceFieldsForRenderer({ hasKey: false, proxyUrl: proxy.url });
  assert.equal(cleared.EXPO_PUBLIC_XAI_PROXY, '');
  assert.equal(cleared.MOTIQ_HAS_XAI_KEY, '');

  await proxy.close();
  const empty = await startXaiProxy({
    getKey: () => '',
    getBridgeKey: () => 'bridge-key-12',
    getSession: () => '',
    upstream: `http://127.0.0.1:${addr.port}`,
  });
  const noKey = await post(`${empty.url}/v1/responses`, { key: 'bridge-key-12', body: { input: 'hi' } });
  assert.equal(noKey.status, 503);
  assert.equal(calls, 1);
  await empty.close();
  await new Promise((resolve) => upstream.close(resolve));
  console.log('xai proxy ok');
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
