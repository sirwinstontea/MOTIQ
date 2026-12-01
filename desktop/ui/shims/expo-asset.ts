export class Asset {
  static async fromModule(_mod: unknown) {
    return { downloadAsync: async () => {}, localUri: '', uri: '' };
  }
}
