/**
 * Pick free loopback ports at runtime so packaged Motiq does not collide with
 * other local software. RoboDK's 20500 is external and is never claimed here.
 */
const net = require('net');

function freePort(host = '127.0.0.1') {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.unref();
    s.on('error', reject);
    s.listen(0, host, () => {
      const { port } = s.address();
      s.close(() => resolve(port));
    });
  });
}

async function allocateServicePorts() {
  const [bridge, controller, vision, teach, chooser] = await Promise.all([
    freePort(),
    freePort(),
    freePort(),
    freePort(),
    freePort(),
  ]);
  return { bridge, controller, vision, teach, chooser };
}

module.exports = { freePort, allocateServicePorts };
