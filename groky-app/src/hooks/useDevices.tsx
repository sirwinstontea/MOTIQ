import { createContext, ReactNode, useContext, useEffect, useState } from 'react';
import { devices, DeviceId, Health, ping } from '../devices';

export type DeviceStatus = Health & { checkedAt?: number; lastOnline?: number };

const ids = Object.keys(devices) as DeviceId[];
const initial = Object.fromEntries(ids.map((id) => [id, { state: 'offline' }])) as Record<DeviceId, DeviceStatus>;

const Ctx = createContext<{ status: Record<DeviceId, DeviceStatus>; ready: boolean }>({
  status: initial,
  ready: false,
});

export function DevicesProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState(initial);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let alive = true;
    let armMissedCheck = false;
    let timer: ReturnType<typeof setTimeout>;
    const check = async () => {
      const results = await Promise.all(ids.map(async (id) => [id, await ping(id)] as const));
      if (!alive) return;
      const now = Date.now();
      const missedArm = results.some(([id, result]) => id === 'arm' && result.state === 'offline');
      const firstArmMiss = missedArm && !armMissedCheck;
      armMissedCheck = missedArm;
      setStatus(
        (prev) =>
          Object.fromEntries(
            results.map(([id, result]) => {
              // A single missed poll should not flip a connected arm offline.
              if (id === 'arm' && firstArmMiss && prev[id].state === 'online') return [id, prev[id]];
              return [id, { ...result, checkedAt: now, lastOnline: result.state === 'offline' ? prev[id].lastOnline : now }];
            }),
          ) as Record<DeviceId, DeviceStatus>,
      );
      setReady(true);
      timer = setTimeout(check, 4000);
    };
    check();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, []);

  return <Ctx.Provider value={{ status, ready }}>{children}</Ctx.Provider>;
}

export const useDevices = () => useContext(Ctx);
