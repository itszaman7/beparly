import { Directory, File, Paths } from 'expo-file-system';
import { fetch as nativeFetch } from 'expo/fetch';
import { useEffect, useRef, useState } from 'react';
import { Platform, Pressable, StyleSheet, View } from 'react-native';

import { AppText as Text } from '@/components/app-text';
import { shareLocalFile } from '@/features/documents/share-local-file';
import { api } from '@/services/api';
import type { ReportFormat } from './document-types';

const mimeTypes = {
  pdf: 'application/pdf',
  xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
};
const labels = { pdf: 'PDF', xlsx: 'Excel' };

async function shareReport(bytes: Uint8Array, filename: string, format: ReportFormat) {
  const directory = new Directory(Paths.cache, `report-${Date.now()}`);
  directory.create();
  const file = new File(directory, filename);
  file.write(bytes);
  await shareLocalFile(file.uri, { mimeType: mimeTypes[format], dialogTitle: `Share report ${labels[format]}` });
}

export function ReportDownloads({ businessId, name, query, token, disabled = false }: {
  businessId: number; name: string; query: string; token: string; disabled?: boolean;
}) {
  const [pending, setPending] = useState<ReportFormat | null>(null);
  const [error, setError] = useState('');
  const current = useRef<AbortController | null>(null);
  useEffect(() => () => { current.current?.abort(); }, []);

  async function download(format: ReportFormat) {
    if (current.current || disabled) return;
    const controller = new AbortController();
    current.current = controller;
    setPending(format);
    setError('');
    try {
      const web = Platform.OS === 'web';
      const request = web ? fetch : nativeFetch;
      const url = api.reportExportUrl(businessId, name, new URLSearchParams(query), format);
      const response = await request(url, { headers: { Authorization: `Bearer ${token}` }, signal: controller.signal });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.error?.message ?? `Could not download ${labels[format]}. Try again.`);
      }
      const contentType = response.headers.get('Content-Type')?.split(';')[0];
      if (contentType !== mimeTypes[format]) throw new Error('The server returned an unexpected file type.');
      const filename = /filename="([A-Za-z0-9_-]+\.(?:pdf|xlsx))"/.exec(response.headers.get('Content-Disposition') ?? '')?.[1]
        ?? `${name}.${format}`;
      if (web) {
        const blob = await response.blob();
        if (controller.signal.aborted) return;
        const objectUrl = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = objectUrl;
        link.download = filename;
        document.body.appendChild(link);
        try { link.click(); }
        finally {
          link.remove();
          setTimeout(() => URL.revokeObjectURL(objectUrl), 30_000);
        }
      } else {
        const bytes = new Uint8Array(await response.arrayBuffer());
        if (controller.signal.aborted) return;
        await shareReport(bytes, filename, format);
      }
    } catch (problem) {
      if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : 'Could not download report.');
    } finally {
      current.current = null;
      if (!controller.signal.aborted) setPending(null);
    }
  }

  return <View style={styles.container}>
    <View style={styles.actions}>
      {(['pdf', 'xlsx'] as const).map((format) => (
        <Pressable key={format} accessibilityRole="button" accessibilityState={{ disabled: disabled || !!pending, busy: pending === format }}
          disabled={disabled || !!pending} onPress={() => void download(format)}
          style={({ pressed }) => [styles.button, format === 'pdf' && styles.primary, pressed && styles.pressed,
            (disabled || pending) && styles.disabled]}>
          <Text style={[styles.label, format === 'pdf' && styles.primaryLabel]}>
            {pending === format ? 'Preparing…' : `Download ${labels[format]}`}
          </Text>
        </Pressable>
      ))}
    </View>
    {!!error && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
  </View>;
}

const styles = StyleSheet.create({
  container: { gap: 7 },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  button: { minHeight: 44, justifyContent: 'center', borderColor: '#BCD6D0', borderWidth: 1, backgroundColor: '#FFFFFF', borderRadius: 8, paddingHorizontal: 14 },
  primary: { borderColor: '#006D64', backgroundColor: '#006D64' },
  label: { fontWeight: '800', color: '#006D64', fontSize: 13 },
  primaryLabel: { color: '#FFFFFF' },
  pressed: { opacity: .77 },
  disabled: { opacity: .58 },
  error: { color: '#A62925', fontSize: 13 },
});
