export type DocumentPickerResult =
  | { canceled: true; assets: null }
  | {
      canceled: false;
      assets: { uri: string; name: string; mimeType?: string; size?: number; file?: File }[];
    };

export async function getDocumentAsync(opts?: {
  type?: string | string[];
  copyToCacheDirectory?: boolean;
  multiple?: boolean;
}): Promise<DocumentPickerResult> {
  return new Promise((resolve) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.style.display = 'none';
    if (opts?.multiple) input.multiple = true;
    if (opts?.type) {
      input.accept = Array.isArray(opts.type) ? opts.type.join(',') : opts.type;
    }
    input.onchange = () => {
      const files = Array.from(input.files || []);
      document.body.removeChild(input);
      if (!files.length) {
        resolve({ canceled: true, assets: null });
        return;
      }
      resolve({
        canceled: false,
        assets: files.map((f) => ({
          uri: URL.createObjectURL(f),
          name: f.name,
          mimeType: f.type || undefined,
          size: f.size,
          file: f,
        })),
      });
    };
    input.oncancel = () => {
      document.body.removeChild(input);
      resolve({ canceled: true, assets: null });
    };
    document.body.appendChild(input);
    input.click();
  });
}
