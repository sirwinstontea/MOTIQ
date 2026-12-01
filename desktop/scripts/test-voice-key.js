const assert = require('assert');
const http = require('http');
const { pushVoiceKey } = require('../src/voiceKey');

function listen(server) {
  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => resolve(server.address().port));
  });
}

async function main() {
  let seen = null;
  const server = http.createServer((req, res) => {
    const chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => {
      seen = {
        session: req.headers['x-motiq-session'],
        body: Buffer.concat(chunks).toString('utf8'),
      };
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ ok: true, mock: false }));
    });
  });
  const port = await listen(server);
  const secret = 'xai-not-for-the-page';
  const result = await pushVoiceKey({ port, session: 'session-1', key: secret });
  assert.equal(result.ok, true);
  assert.equal(result.mock, false);
  assert.equal(seen.session, 'session-1');
  assert.equal(JSON.parse(seen.body).key, secret);
  assert.equal(JSON.stringify(result).includes(secret), false);

  const down = await pushVoiceKey({ port: 1, session: 'session-1', key: secret });
  assert.equal(down.ok, false);
  await new Promise((resolve) => server.close(resolve));
  console.log('voice key push ok');
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
