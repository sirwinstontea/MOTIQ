/** Desktop uses webMic + player.web; these stubs satisfy native-only imports. */
export async function requestRecordingPermissionsAsync() {
  return { granted: true, status: 'granted' as const };
}

export async function setAudioModeAsync(_mode: Record<string, unknown>) {}

export function useAudioStream(_opts: {
  sampleRate?: number;
  channels?: number;
  encoding?: string;
  onBuffer?: (b: { data: ArrayBuffer; sampleRate: number }) => void;
}) {
  return {
    stream: {
      start: async () => {
        throw new Error('native audio stream unavailable on desktop — use web mic path');
      },
      stop: () => {},
    },
  };
}

export function useAudioRecorder(_preset?: unknown) {
  return {
    prepareToRecordAsync: async () => {},
    record: () => {},
    stop: async () => {},
    uri: null as string | null,
  };
}

export const RecordingPresets = {
  HIGH_QUALITY: {},
  LOW_QUALITY: {},
};

export const AudioModule = {
  setAudioModeAsync,
  requestRecordingPermissionsAsync,
};

export function createAudioPlayer(_source: unknown) {
  return {
    play: () => {},
    pause: () => {},
    remove: () => {},
    seekTo: async (_t: number) => {},
    volume: 1,
  };
}

export type AudioPlayer = ReturnType<typeof createAudioPlayer>;
