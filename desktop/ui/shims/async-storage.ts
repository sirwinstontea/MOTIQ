const PREFIX = 'motiq:';

const AsyncStorage = {
  async getItem(key: string): Promise<string | null> {
    try {
      return localStorage.getItem(PREFIX + key);
    } catch {
      return null;
    }
  },
  async setItem(key: string, value: string): Promise<void> {
    localStorage.setItem(PREFIX + key, value);
  },
  async removeItem(key: string): Promise<void> {
    localStorage.removeItem(PREFIX + key);
  },
  async clear(): Promise<void> {
    const keys: string[] = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k?.startsWith(PREFIX)) keys.push(k);
    }
    keys.forEach((k) => localStorage.removeItem(k));
  },
  async getAllKeys(): Promise<string[]> {
    const out: string[] = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k?.startsWith(PREFIX)) out.push(k.slice(PREFIX.length));
    }
    return out;
  },
  async multiGet(keys: string[]): Promise<[string, string | null][]> {
    return Promise.all(keys.map(async (k) => [k, await AsyncStorage.getItem(k)]));
  },
  async multiSet(pairs: [string, string][]): Promise<void> {
    await Promise.all(pairs.map(([k, v]) => AsyncStorage.setItem(k, v)));
  },
};

export default AsyncStorage;
