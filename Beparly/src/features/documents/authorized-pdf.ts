import { File, Paths } from 'expo-file-system';
import { fetch } from 'expo/fetch';

type DocumentScope = { user: number; business: number; revision: string; key: string };

export async function getAuthorizedPdf(url: string, token: string, scope?: DocumentScope) {
  const cacheable = scope && /^[0-9:]+$/.test(scope.revision) && /^[a-z0-9-]{1,100}$/i.test(scope.key);
  const filename = cacheable
    ? `permission-pdf-${scope.user}-${scope.business}-${scope.revision.replaceAll(':', '-')}-${scope.key}.pdf`
    : `permission-pdf-${Date.now()}.pdf`;
  const file = new File(Paths.cache, filename);
  let response;
  try {
    response = await fetch(url, { headers: { Authorization: `Bearer ${token}` } });
  } catch (cause) {
    if (cacheable && file.exists && file.size > 0) return { uri: file.uri, offline: true };
    throw cause;
  }
  if (!response.ok) {
    if (cacheable && file.exists && [401, 403, 404].includes(response.status)) file.delete();
    const result = await response.json().catch(() => null);
    throw new Error(result?.error?.message ?? 'Could not load document.');
  }
  const bytes = await response.bytes();
  file.write(bytes);
  return { uri: file.uri, offline: false };
}
