export enum FileSystemUploadType {
  BINARY_CONTENT = 0,
  MULTIPART = 1,
}

export async function uploadAsync(
  url: string,
  fileUri: string,
  options: {
    httpMethod?: string;
    uploadType?: FileSystemUploadType;
    fieldName?: string;
    mimeType?: string;
    parameters?: Record<string, string>;
    headers?: Record<string, string>;
  } = {},
): Promise<{ status: number; body: string; headers: Record<string, string> }> {
  const res = await fetch(fileUri);
  const blob = await res.blob();
  const method = options.httpMethod || 'POST';

  if (options.uploadType === FileSystemUploadType.MULTIPART) {
    const form = new FormData();
    form.append(options.fieldName || 'file', blob, 'upload.bin');
    if (options.parameters) {
      for (const [k, v] of Object.entries(options.parameters)) form.append(k, v);
    }
    const r = await fetch(url, { method, body: form, headers: options.headers });
    const body = await r.text();
    const headers: Record<string, string> = {};
    r.headers.forEach((v, k) => {
      headers[k] = v;
    });
    return { status: r.status, body, headers };
  }

  const r = await fetch(url, {
    method,
    body: blob,
    headers: {
      'Content-Type': options.mimeType || blob.type || 'application/octet-stream',
      ...options.headers,
    },
  });
  const body = await r.text();
  const headers: Record<string, string> = {};
  r.headers.forEach((v, k) => {
    headers[k] = v;
  });
  return { status: r.status, body, headers };
}

export async function readAsStringAsync(_uri: string, _opts?: { encoding?: string }) {
  return '';
}
export async function writeAsStringAsync(_uri: string, _data: string) {}
export async function deleteAsync(_uri: string) {}
export async function getInfoAsync(_uri: string) {
  return { exists: false, uri: _uri };
}
