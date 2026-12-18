import { router, useFocusEffect, useLocalSearchParams, type Href } from 'expo-router';
import * as Print from 'expo-print';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Platform, Pressable, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { AppText as Text } from '@/components/app-text';
import { AppSymbol } from '@/components/app-symbol';
import { RefreshableScrollView } from '@/components/refreshable-scroll-view';
import { useAuth } from '@/features/auth/auth-context';
import { printCounterReceipt } from '@/features/documents/counter-receipt';
import { getAuthorizedPdf } from '@/features/documents/authorized-pdf';
import { api, SaleRecord } from '@/services/api';
import { displayDocumentNumber } from '@/utils/document-number';

export default function SaleCompleted() {
  const { session } = useAuth(); const { id } = useLocalSearchParams<{ id: string }>(); const businessId = session?.account?.business.id;
  const [sale, setSale] = useState<SaleRecord | null>(null); const [error, setError] = useState('');
  const load = useCallback(async () => { if (!session || !businessId || !id) return; try { const result = await api.sale(session.token, businessId, id); setSale(result.sale); setError(''); } catch (problem) { setError(problem instanceof Error ? problem.message : 'Could not load sale.'); } }, [session, businessId, id]);
  useEffect(() => { const timeout = setTimeout(() => { void load(); }, 0); return () => clearTimeout(timeout); }, [load]);
  if (!session?.account) return null;
  return <SafeAreaView style={styles.safe}><RefreshableScrollView onRefresh={load} contentContainerStyle={styles.content}><View style={styles.header}><Pressable onPress={() => router.replace('/sales-hub' as Href)} style={styles.back}><AppSymbol name="back" size={20} color="#15211F" /></Pressable><View><Text style={styles.eyebrow}>SALES</Text><Text style={styles.title}>{sale?.service_title ? 'Service completed!' : 'Sale completed!'}</Text></View></View>{!sale ? <Text style={styles.muted}>{error || 'Loading sale…'}</Text> : <><View style={styles.success}><View style={styles.check}><AppSymbol name="activate" size={25} color="white" /></View><Text style={styles.successTitle}>{sale.service_title || 'Your sale was recorded'}</Text><Text style={styles.muted}>{displayDocumentNumber(sale.invoice_number)} · {sale.invoice_date}</Text></View><View style={styles.summary}><Summary label="Total" value={`৳${sale.total}`} strong /><Summary label="Payment status" value={sale.payment_status === 'paid' ? 'Paid' : `বাকি ৳${sale.due}`} /><Summary label="Customer" value={sale.customer_name} /><Summary label={sale.service_title ? 'Charges' : 'Items'} value={String(sale.service_charges?.length ?? sale.lines?.length ?? 0)} /><Summary label="Payment account" value={sale.payment_account_names?.join(', ') || 'Credit / unpaid'} /></View><Pressable style={styles.primary} onPress={() => router.push(`/sales/${sale.id}/document?kind=invoice` as Href)}><AppSymbol name="receipt" size={18} color="white" /><Text style={styles.primaryText}>Print Invoice</Text></Pressable>{!sale.service_title && <Pressable style={styles.secondary} onPress={() => router.push(`/sales/${sale.id}/document?kind=challan` as Href)}><AppSymbol name="receipt" size={18} color="#006D64" /><Text style={styles.secondaryText}>Print Delivery Challan</Text></Pressable>}<ReceiptButton key={`${businessId}:${sale.id}`} saleId={sale.id} />{!sale.service_title && <Pressable style={styles.secondary} onPress={() => router.push(`/sales/${sale.id}/document?kind=label` as Href)}><AppSymbol name="barcode" size={18} color="#006D64" /><Text style={styles.secondaryText}>Print Label</Text></Pressable>}<View style={styles.actions}><Pressable onPress={() => router.replace('/sales-hub' as Href)} style={styles.action}><Text style={styles.actionText}>Sales list</Text></Pressable><Pressable onPress={() => router.push(`/sales/${sale.id}/details` as Href)} style={styles.action}><Text style={styles.actionText}>View Sale Details</Text></Pressable></View></>}</RefreshableScrollView></SafeAreaView>;
}

function ReceiptButton({ saleId }: { saleId: string }) {
  const { session } = useAuth();
  const account = session?.account;
  const [status, setStatus] = useState<'idle' | 'sending' | 'sent' | 'unknown'>('idle');
  const [message, setMessage] = useState('');
  const canPrint = !!account && (account.role === 'owner' || account.uses_legacy_access !== false
    || account.permissions?.includes('sales.print'));
  const windows = Platform.OS === 'web' && /Windows/i.test(navigator.userAgent);
  const sending = useRef(false);
  const focus = useRef<symbol | null>(null);
  useFocusEffect(useCallback(() => {
    focus.current = Symbol();
    return () => { focus.current = null; };
  }, []));

  async function printReceipt() {
    if (sending.current || !session || !account) return;
    if (!canPrint || status !== 'idle') return;

    const activeFocus = focus.current;
    sending.current = true;
    setStatus('sending');
    setMessage('');
    try {
      const documentUrl = (paper: '58mm' | '80mm') => api.documentUrl(account.business.id, saleId, 'receipt', paper, 'print');
      if (windows) {
        const result = await printCounterReceipt(documentUrl, session.token);
        if (!activeFocus || focus.current !== activeFocus) return;
        if (result.status === 'unavailable') setMessage(result.message);
        if (result.status === 'sent') {
          setMessage('Receipt sent to the Windows print queue.');
          setStatus('sent');
        }
        if (result.status === 'unknown') {
          setMessage('The Windows helper did not confirm the job. Check the print queue before printing again.');
          setStatus('unknown');
        }
      } else {
        const { business } = await api.businessProfile(session.token, account.business.id);
        const { uri } = await getAuthorizedPdf(documentUrl(business.receipt_paper ?? '80mm'), session.token);
        if (!activeFocus || focus.current !== activeFocus) return;
        await Print.printAsync({ uri });
      }
    } catch (problem) {
      if (focus.current === activeFocus) {
        const detail = problem instanceof Error ? problem.message : 'Could not open the system print dialog.';
        setMessage(detail);
      }
    } finally {
      sending.current = false;
      setStatus((current) => current === 'sending' ? 'idle' : current);
    }
  }

  return <>
    {canPrint && (windows || Platform.OS !== 'web') && (status === 'idle' || status === 'sending') &&
      <Pressable style={styles.secondary} accessibilityRole="button" disabled={status === 'sending'} onPress={() => void printReceipt()}>
        <AppSymbol name="receipt" size={18} color="#006D64" />
        <Text style={styles.secondaryText}>{status === 'sending' ? 'Preparing receipt…' : 'Print Receipt'}</Text>
      </Pressable>}
    {message ? <Text accessibilityLiveRegion="polite" style={styles.muted}>{message}</Text> : null}
    <Pressable style={styles.secondary} accessibilityRole="button" disabled={status === 'sending'}
      onPress={() => router.push(`/sales/${saleId}/document?kind=receipt` as Href)}>
      <Text style={styles.secondaryText}>{canPrint && Platform.OS === 'web' ? 'View Receipt PDF / System Print' : 'View Receipt PDF'}</Text>
    </Pressable>
    {canPrint && Platform.OS === 'android' ? <Text style={styles.muted}>Select a printer in Android’s print dialog. Bluetooth and USB require a compatible print service.</Text> : null}
  </>;
}
function Summary({ label, value, strong = false }: { label: string; value: string; strong?: boolean }) { return <View style={styles.summaryRow}><Text style={styles.label}>{label}</Text><Text style={[styles.value, strong && styles.strong]}>{value}</Text></View>; }
const styles = StyleSheet.create({ safe: { flex: 1, backgroundColor: '#F6F8F7' }, content: { width: '100%', maxWidth: 560, alignSelf: 'center', padding: 20, gap: 12 }, header: { flexDirection: 'row', alignItems: 'center', gap: 12, marginBottom: 10 }, back: { width: 42, height: 42, borderRadius: 21, backgroundColor: 'white', alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: '#E5ECE9' }, eyebrow: { color: '#006D64', fontSize: 10, fontWeight: '800', letterSpacing: 1 }, title: { color: '#15211F', fontSize: 24, fontWeight: '800' }, success: { alignItems: 'center', gap: 5, backgroundColor: '#E9F8F3', borderRadius: 18, padding: 24 }, check: { width: 52, height: 52, borderRadius: 26, backgroundColor: '#006D64', alignItems: 'center', justifyContent: 'center', marginBottom: 4 }, successTitle: { color: '#006D64', fontSize: 18, fontWeight: '800' }, muted: { color: '#52635E', fontSize: 13 }, summary: { backgroundColor: 'white', borderRadius: 16, padding: 16, borderWidth: 1, borderColor: '#E5ECE9', gap: 13 }, summaryRow: { flexDirection: 'row', justifyContent: 'space-between', gap: 12 }, label: { color: '#52635E', fontSize: 13 }, value: { flex: 1, textAlign: 'right', color: '#15211F', fontSize: 13, fontWeight: '700' }, strong: { color: '#006D64', fontSize: 21 }, primary: { minHeight: 52, flexDirection: 'row', gap: 8, borderRadius: 15, backgroundColor: '#006D64', alignItems: 'center', justifyContent: 'center' }, primaryText: { color: 'white', fontWeight: '800', fontSize: 15 }, secondary: { minHeight: 52, flexDirection: 'row', gap: 8, borderRadius: 15, backgroundColor: '#DDF3EF', alignItems: 'center', justifyContent: 'center' }, secondaryText: { color: '#006D64', fontWeight: '800', fontSize: 15 }, actions: { flexDirection: 'row', gap: 10 }, action: { flex: 1, minHeight: 48, backgroundColor: 'white', borderRadius: 13, borderWidth: 1, borderColor: '#E5ECE9', alignItems: 'center', justifyContent: 'center', paddingHorizontal: 8 }, actionText: { color: '#15211F', fontWeight: '700', fontSize: 12 } });
