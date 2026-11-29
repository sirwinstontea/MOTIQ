import { createElement, useEffect, useRef, useState, type ReactNode, type Ref } from 'react';

type Perm = { granted: boolean; canAskAgain: boolean; status: string };

async function askCamera(): Promise<Perm> {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ video: true });
    stream.getTracks().forEach((t) => t.stop());
    return { granted: true, canAskAgain: true, status: 'granted' };
  } catch {
    return { granted: false, canAskAgain: true, status: 'denied' };
  }
}

async function askMic(): Promise<Perm> {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    stream.getTracks().forEach((t) => t.stop());
    return { granted: true, canAskAgain: true, status: 'granted' };
  } catch {
    return { granted: false, canAskAgain: true, status: 'denied' };
  }
}

export function useCameraPermissions(): [Perm | null, () => Promise<Perm>] {
  const [perm, setPerm] = useState<Perm | null>(null);
  const request = async () => {
    const p = await askCamera();
    setPerm(p);
    return p;
  };
  return [perm, request];
}

export function useMicrophonePermissions(): [Perm | null, () => Promise<Perm>] {
  const [perm, setPerm] = useState<Perm | null>(null);
  const request = async () => {
    const p = await askMic();
    setPerm(p);
    return p;
  };
  return [perm, request];
}

type CameraViewProps = {
  style?: object;
  facing?: 'front' | 'back';
  mode?: string;
  mute?: boolean;
  children?: ReactNode;
  ref?: Ref<unknown>;
};

export function CameraView({ style, facing = 'front', children }: CameraViewProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    let stream: MediaStream | null = null;
    let cancelled = false;
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: facing === 'front' ? 'user' : 'environment' },
          audio: false,
        });
        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play().catch(() => {});
        }
      } catch {
        // permission denied — leave blank
      }
    })();
    return () => {
      cancelled = true;
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [facing]);

  return createElement(
    'div',
    { style: { position: 'relative', overflow: 'hidden', background: '#000', ...(style as object) } },
    createElement('video', {
      ref: videoRef,
      autoPlay: true,
      playsInline: true,
      muted: true,
      style: { width: '100%', height: '100%', objectFit: 'cover' },
    }),
    children,
  );
}
