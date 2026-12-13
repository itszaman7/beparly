import { useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppSymbol } from '@/components/app-symbol';
import { AppText as Text } from '@/components/app-text';
import { useAuth } from '@/features/auth/auth-context';
import { canReadReport } from '@/features/reports/access';
import { ReportDownloads } from '@/features/reports/document-download';
import { ReportDocumentPreview } from '@/features/reports/document-preview';
import { openSaleDetail } from '@/features/reports/sale-link';
import { goBackFromReport } from '@/features/reports/navigation';
import { api, type ReportSalesResponse } from '@/services/api';

export default function ReportSales() {
  const { session } = useAuth();
  const businessId = session?.account?.business.id;
  const params = useLocalSearchParams<{
    start_date?: string; end_date?: string; as_of?: string; product_id?: string;
    variant_id?: string; customer_id?: string; location_id?: string;
  }>();
  const { start_date, end_date, as_of, product_id, variant_id, customer_id, location_id } = params;
  const [pageState, setPageState] = useState({ filterKey: '', page: 1 });
  const [retry, setRetry] = useState(0);
  const [state, setState] = useState<{ key: string; data: ReportSalesResponse | null; error: string } | null>(null);
  const filterKey = useMemo(() => {
    const query = new URLSearchParams();
    const filters = { start_date, end_date, as_of, product_id, variant_id, customer_id, location_id };
    for (const [name, value] of Object.entries(filters)) if (value) query.set(name, value);
    return query.toString();
  }, [start_date, end_date, as_of, product_id, variant_id, customer_id, location_id]);
  const page = pageState.filterKey === filterKey ? pageState.page : 1;
  const nextPage = (value: number) => setPageState({ filterKey, page: value });
  const key = `${businessId}:${filterKey}:${page}:${retry}`;
  const data = state?.key === key ? state.data : null;
  const error = state?.key === key ? state.error : '';
  useEffect(() => {
    if (!session?.token || !businessId || !canReadReport(session?.account, 'sales')) return;
    const query = new URLSearchParams(filterKey);
    query.set('view', 'document');
    query.set('page', String(page));
    let active = true;
    void api.reportSales(session.token, businessId, query).then((result) => {
      if (active) setState({ key, data: result, error: '' });
    }).catch((problem: Error) => { if (active) setState({ key, data: null, error: problem.message }); });
    return () => { active = false; };
  }, [session?.token, session?.account, businessId, filterKey, page, key]);
  if (!canReadReport(session?.account, 'sales')) return null;
  return <SafeAreaView style={styles.safe}><ScrollView contentContainerStyle={styles.content} refreshControl={<RefreshControl refreshing={retry > 0 && state?.key !== key} onRefresh={() => setRetry((value) => value + 1)} />}>
    <View style={styles.heading}><Pressable onPress={() => goBackFromReport('/reports')} accessibilityRole="button" accessibilityLabel="Back to reports" style={styles.back}><AppSymbol name="back" size={20} color="#15211F" /></Pressable><Text style={styles.title}>Posted Sales Register</Text></View>
    {state?.key !== key ? <View style={styles.state}><ActivityIndicator color="#006D64" /><Text style={styles.muted}>Loading sales…</Text></View> : error || !data?.document ? <View style={styles.state}><Text accessibilityRole="alert" style={styles.error}>{error || 'The report document is unavailable. Try again.'}</Text><Pressable onPress={() => setRetry((value) => value + 1)} style={styles.button}><Text style={styles.buttonText}>Try again</Text></Pressable></View> : <>
      <ReportDocumentPreview document={data.document} downloads={session?.token && businessId ? <ReportDownloads
        key={`${businessId}:${filterKey}`} token={session.token} businessId={businessId} name="sales" query={filterKey} /> : undefined}
        getRowAction={(index) => {
          const sale = data.rows[index];
          return sale ? { label: `Open sale ${sale.sale_number}`, onPress: () => openSaleDetail(sale.sale_id) } : undefined;
        }} />
      {(page > 1 || !!data.next_page) && <View style={styles.pages}><Text style={styles.muted}>Page {page}</Text>
        {page > 1 && <Pressable onPress={() => nextPage(page - 1)} style={styles.button}><Text style={styles.buttonText}>Previous</Text></Pressable>}
        {!!data.next_page && <Pressable onPress={() => nextPage(data.next_page ?? 1)} style={styles.button}><Text style={styles.buttonText}>Next page</Text></Pressable>}
      </View>}
    </>}
  </ScrollView></SafeAreaView>;
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: '#F6F8F7' }, content: { width: '100%', maxWidth: 1180, alignSelf: 'center', padding: 20, paddingBottom: 70, gap: 12 },
  heading: { flexDirection: 'row', alignItems: 'center', gap: 12 }, back: { width: 44, height: 44, borderRadius: 22, backgroundColor: '#FFFFFF', justifyContent: 'center', alignItems: 'center' },
  title: { color: '#15211F', fontSize: 23, fontWeight: '800', flexShrink: 1 }, muted: { color: '#52635E', fontSize: 12 },
  state: { minHeight: 130, alignItems: 'center', justifyContent: 'center', gap: 10 },
  error: { color: '#A62925', fontSize: 13 }, button: { backgroundColor: '#006D64', paddingHorizontal: 15, paddingVertical: 11, borderRadius: 10 }, buttonText: { color: '#FFFFFF', fontWeight: '800' },
  pages: { flexDirection: 'row', alignItems: 'center', gap: 8 },
});
