import type { ImportSession } from './types';

/** A failed request leaves the durable server session resumable with the same approvals. */
export async function processImportBatches(initial: ImportSession, approvals: string[], options: {
  process: (approvals: string[]) => Promise<ImportSession>;
  onProgress: (session: ImportSession) => void;
  isActive: () => boolean;
  shouldPause: () => boolean;
}): Promise<ImportSession | null> {
  let result = initial;
  while (result.status !== 'completed' && options.isActive()) {
    result = await options.process(approvals);
    if (!options.isActive()) return null;
    options.onProgress(result);
    if (options.shouldPause()) break;
  }
  return options.isActive() ? result : null;
}
