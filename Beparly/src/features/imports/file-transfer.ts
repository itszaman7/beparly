import type { DocumentPickerAsset } from 'expo-document-picker';
import { Directory, File, Paths } from 'expo-file-system';
import { fetch as nativeFetch } from 'expo/fetch';
import { Platform } from 'react-native';

import { shareLocalFile } from '@/features/documents/share-local-file';
import { api, ApiError } from '@/services/api';
import type { ImportFormat, ImportKind, ImportSession } from './types';

export async function uploadImport(token: string, businessId: number, kind: ImportKind, asset: DocumentPickerAsset,
  commandId: string, signal: AbortSignal): Promise<ImportSession> {
  const data = new FormData();
  data.append('kind', kind);
  if (Platform.OS === 'web') {
    data.append('file', asset.file ?? await (await fetch(asset.uri)).blob(), asset.name);
  } else {
    data.append('file', { uri: asset.uri, name: asset.name, type: asset.mimeType ?? 'application/octet-stream' } as unknown as Blob);
  }
  let response: Response;
  try {
    response = await fetch(api.importUrl(businessId), { method: 'POST', body: data, signal,
      headers: { Authorization: `Bearer ${token}`, 'X-Command-ID': commandId } });
  } catch (cause) {
    if (signal.aborted) throw cause;
    throw new ApiError('Upload interrupted. Check your connection and retry; your file will not be imported twice.', 0);
  }
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(result?.error?.message ?? (response.status === 413 ? 'This file exceeds the server upload limit.' : 'Could not validate this file.'), response.status);
  if (!result?.id) throw new ApiError('The server returned an unexpected response. Retry the upload.', response.status);
  return result;
}

export async function downloadImportFile(token: string, businessId: number, suffix: string,
  format: ImportFormat, filename: string, signal: AbortSignal) {
  const request = Platform.OS === 'web' ? fetch : nativeFetch;
  const response = await request(api.importUrl(businessId, `${suffix}${suffix.includes('?') ? '&' : '?'}format=${format}`), {
    headers: { Authorization: `Bearer ${token}` }, signal,
  });
  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw new ApiError(result?.error?.message ?? 'Could not download the file. Check your connection and retry.', response.status);
  }
  const expectedType = format === 'xlsx' ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' : 'text/csv';
  if (response.headers.get('Content-Type')?.split(';')[0] !== expectedType) throw new Error('The server returned an unexpected file type.');
  if (Platform.OS === 'web') {
    const url = URL.createObjectURL(await response.blob());
    if (signal.aborted) { URL.revokeObjectURL(url); return; }
    const link = document.createElement('a');
    link.href = url;
    link.download = `${filename}.${format}`;
    document.body.appendChild(link);
    try { link.click(); } finally { link.remove(); setTimeout(() => URL.revokeObjectURL(url), 30_000); }
  } else {
    const bytes = new Uint8Array(await response.arrayBuffer());
    if (signal.aborted) return;
    const directory = new Directory(Paths.cache, `import-${Date.now()}`);
    directory.create();
    const file = new File(directory, `${filename}.${format}`);
    file.write(bytes);
    await shareLocalFile(file.uri, { mimeType: expectedType, dialogTitle: 'Save or share import file' });
  }
}
