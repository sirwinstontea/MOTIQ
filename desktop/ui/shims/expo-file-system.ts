export class File {
  uri: string;
  constructor(paths: { cache?: string } | string, name?: string) {
    if (typeof paths === 'string') this.uri = paths;
    else this.uri = `${paths.cache || '/tmp'}/${name || 'file'}`;
  }
  async write(_data: Uint8Array | string) {}
  async delete() {}
}

export const Paths = {
  cache: '/tmp',
  document: '/tmp',
};
