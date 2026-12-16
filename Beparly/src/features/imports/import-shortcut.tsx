import { router, type Href } from 'expo-router';
import { Pressable, StyleSheet } from 'react-native';
import { AppSymbol } from '@/components/app-symbol';
import { AppText as Text } from '@/components/app-text';
import { palette } from '@/constants/design-system';
import { useAuth } from '@/features/auth/auth-context';
import type { ImportKind } from './types';

const grants: Partial<Record<ImportKind, string>> = { products: 'catalog.create', suppliers: 'contacts.supplier_create', customers: 'contacts.customer_create', locations: 'stock.locations' };
const labels: Partial<Record<ImportKind, string>> = { products: 'Import products', suppliers: 'Import suppliers', customers: 'Import customers', locations: 'Import locations' };
export function ImportShortcut({ kind }: { kind: ImportKind }) {
  const { session } = useAuth();
  const account = session?.account;
  if (!account || (account.role !== 'owner' && !account.permissions?.includes(grants[kind] ?? ''))) return null;
  return <Pressable accessibilityRole="button" onPress={() => router.push(`/imports?kind=${kind}` as Href)} style={styles.button}>
    <AppSymbol name="attachFile" size={17} color={palette.primaryDeep} />
    <Text style={styles.label}>{labels[kind] ?? 'Import from file'}</Text>
  </Pressable>;
}
const styles = StyleSheet.create({ button: { minHeight: 44, paddingHorizontal: 12, flexDirection: 'row', alignItems: 'center', gap: 7, alignSelf: 'flex-start' }, label: { fontSize: 13, color: palette.primaryDeep, fontWeight: '700' } });
