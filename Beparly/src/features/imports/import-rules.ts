import type { ImportSession } from './types';

export function importProgress(session: ImportSession) {
  const total = Object.values(session.totals).reduce((sum, count) => sum + count, 0);
  const finished = session.totals.created + session.totals.role_added + session.totals.rejected;
  return { total, finished, percent: total ? Math.round(finished / total * 100) : 0 };
}

export function importFileError(name: string, size?: number) {
  if (!/\.(xlsx|csv)$/i.test(name)) return 'Choose an Excel (.xlsx) or CSV file.';
  if (size !== undefined && (size === 0 || size > 5 * 1024 * 1024)) return 'Choose a nonempty file no larger than 5 MB.';
  return '';
}
