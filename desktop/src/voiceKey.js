/**
 * Tell the running teach server about a new voice key.
 * The arm, vision, and bridge stay up. The key is not written into the window.
 */
const http = require('http');

function pushVoiceKey({ port, session, key, hostname = '127.0.0.1' }) {
  const body = Buffer.from(JSON.stringify({ key: key || '' }));
  return new Promise((resolve) => {
    const req = http.request(
      {
        hostname,
        port,
        path: '/voice_key',
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Content-Length': body.length,
          'X-Motiq-Session': session || '',
        },
        timeout: 3000,
      },
      (res) => {
        const chunks = [];
        res.on('data', (c) => chunks.push(c));
        res.on('end', () => {
          let parsed = {};
          try {
            parsed = JSON.parse(Buffer.concat(chunks).toString('utf8'));
          } catch {
            parsed = {};
          }
          resolve({
            ok: res.statusCode === 200 && parsed.ok === true,
            status: res.statusCode,
            mock: parsed.mock,
          });
        });
      },
    );
    req.on('error', () => resolve({ ok: false, status: 0 }));
    req.on('timeout', () => {
      req.destroy();
      resolve({ ok: false, status: 0 });
    });
    req.end(body);
  });
}

module.exports = { pushVoiceKey };
