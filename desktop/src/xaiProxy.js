/**
 * Loopback proxy that adds the xAI key. The renderer never receives the key.
 * It presents the bridge key and the current session token instead.
 */
const http = require('http');
const https = require('https');

const MAX_BODY = 20 * 1024 * 1024;

function voiceFieldsForRenderer({ hasKey, proxyUrl }) {
  const on = Boolean(hasKey && proxyUrl);
  return {
    // Explicit empty string so a later inject overwrites a key that an older build put on the page.
    EXPO_PUBLIC_XAI_API_KEY: '',
    EXPO_PUBLIC_XAI_PROXY: on ? String(proxyUrl) : '',
    MOTIQ_HAS_XAI_KEY: on ? '1' : '',
  };
}

function startXaiProxy({
  getKey,
  getBridgeKey,
  getSession,
  upstream = 'https://api.x.ai',
  host = '127.0.0.1',
}) {
  const base = new URL(upstream);
  const transport = base.protocol === 'https:' ? https : http;
  const server = http.createServer((req, res) => {
    const deny = (code) => {
      if (res.headersSent || res.writableEnded) return;
      const error = code === 401 ? 'unauthorized' : code === 503 ? 'no voice key' : 'rejected';
      res.writeHead(code, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error }));
    };
    if (req.method !== 'POST' || typeof req.url !== 'string' || !req.url.startsWith('/v1/') || req.url.includes('..')) {
      deny(404);
      return;
    }
    let target;
    try {
      target = new URL(req.url, base);
    } catch {
      deny(404);
      return;
    }
    if (target.origin !== base.origin) {
      deny(404);
      return;
    }
    const bridge = String((getBridgeKey && getBridgeKey()) || '');
    const session = String((getSession && getSession()) || '');
    const presentedKey = String(req.headers['x-motiq-key'] || '');
    const presentedSession = String(req.headers['x-motiq-session'] || '');
    if (!bridge || presentedKey !== bridge || (session && presentedSession !== session)) {
      deny(401);
      return;
    }
    let key = '';
    try {
      key = String((getKey && getKey()) || '');
    } catch {
      key = '';
    }
    if (!key) {
      deny(503);
      return;
    }
    const chunks = [];
    let size = 0;
    let tooBig = false;
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > MAX_BODY) {
        tooBig = true;
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('error', () => deny(400));
    req.on('end', () => {
      if (tooBig) {
        deny(413);
        return;
      }
      const body = Buffer.concat(chunks);
      const up = transport.request(
        {
          protocol: base.protocol,
          hostname: base.hostname,
          port: base.port || undefined,
          path: `${target.pathname}${target.search}`,
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${key}`,
            'Content-Length': body.length,
          },
          timeout: 60000,
        },
        (upstreamRes) => {
          const type = upstreamRes.headers['content-type'] || 'application/json';
          res.writeHead(upstreamRes.statusCode || 502, { 'Content-Type': type });
          upstreamRes.pipe(res);
        },
      );
      up.on('timeout', () => up.destroy());
      up.on('error', () => {
        if (!res.headersSent) deny(502);
        else res.end();
      });
      up.end(body);
    });
  });

  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, host, () => {
      const addr = server.address();
      resolve({
        url: `http://${host}:${addr.port}`,
        address: addr.address,
        close: () => new Promise((done) => server.close(() => done())),
      });
    });
  });
}

module.exports = { startXaiProxy, voiceFieldsForRenderer };
