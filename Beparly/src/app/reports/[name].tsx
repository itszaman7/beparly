import { router, useLocalSearchParams, type Href } from 'expo-router';
import { useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Pressable, RefreshControl, ScrollView, StyleSheet, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppSymbol } from '@/components/app-symbol';
import { AppText as Text } from '@/components/app-text';
import { DateField } from '@/components/date-field';
import { useAuth } from '@/features/auth/auth-context';
import { canReadReport } from '@/features/reports/access';
import { ReportAccountPicker } from '@/features/reports/account-picker';
import { ReportDownloads } from '@/features/reports/document-download';
import { ReportDocumentPreview } from '@/features/reports/document-preview';
import type { ReportDocument } from '@/features/reports/document-types';
import { reportItems } from '@/features/reports/catalog';
import { businessToday, periodStart } from '@/features/reports/dates';
import { openSaleDetail } from '@/features/reports/sale-link';
import { goBackFromReport } from '@/features/reports/navigation';
import { releaseWebFocus } from '@/features/reports/web-focus';
import { api, type ReportResponse, type StockLocation } from '@/services/api';

function iso(date: Date) { return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`; }
function value(row: Record<string, unknown>, key: string) { return String(row[key] ?? ''); }
function dateValid(text: string) { if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return false; const date = new Date(`${text}T12:00:00`); return !Number.isNaN(date.getTime()) && iso(date) === text; }
function commandId() { return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (char) => { const n = Math.floor(Math.random() * 16); return (char === 'x' ? n : (n & 3) | 8).toString(16); }); }
const balanceNames = ['current-stock', 'stock-valuation', 'expiry', 'customer-dues', 'supplier-dues', 'balance-sheet', 'trial-balance'];
const datePresets = [['today', 'Today'], ['month', 'This Month'], ['year', 'This Year'], ['custom', 'Custom']] as const;

export default function ReportDetail() {
  const params = useLocalSearchParams<{ name: string; account_code?: string; start_date?: string; end_date?: string; as_of?: string }>();
  const { session } = useAuth();
  return <ReportDetailScreen key={JSON.stringify([session?.account?.business.id, params.name, params.account_code,
    params.start_date, params.end_date, params.as_of])} {...params} />;
}

function ReportDetailScreen({ name, account_code: initialAccount, start_date: initialStart,
  end_date: initialEnd, as_of: initialCutoff }: {
  name: string; account_code?: string; start_date?: string; end_date?: string; as_of?: string;
}) {
  const { session } = useAuth();
  const canReschedule = (kind: 'sale' | 'purchase') => session?.account?.role === 'owner'
    || !!session?.account?.permissions?.includes(kind === 'sale' ? 'dues.customer_reschedule' : 'dues.supplier_reschedule');
  const item = reportItems.find((row) => row.name === name);
  const businessId = session?.account?.business.id;
  const today = businessToday(session?.account?.business.timezone);
  const fixedEnd = initialCutoff || initialEnd;
  const balance = balanceNames.includes(name);
  const [preset, setPreset] = useState<'today' | 'month' | 'year' | 'custom'>(fixedEnd ? 'custom' : balance ? 'today' : 'month');
  const [customStart, setCustomStart] = useState(initialStart || periodStart(fixedEnd || today, 'month'));
  const [customEnd, setCustomEnd] = useState(fixedEnd || today);
  const [accountCode, setAccountCode] = useState(initialAccount ?? '');
  const [locationId, setLocationId] = useState<number | null>(null);
  const [locations, setLocations] = useState<StockLocation[]>([]);
  const [page, setPage] = useState(1);
  const [retry, setRetry] = useState(0);
  const [revision, setRevision] = useState<{ id: string; kind: 'sale' | 'purchase'; date: string; reason: string; command: string } | null>(null);
  const [revisionError, setRevisionError] = useState('');
  const [savingRevision, setSavingRevision] = useState(false);
  const [state, setState] = useState<{ key: string; data: (ReportResponse & { document?: ReportDocument }) | null; error: string } | null>(null);
  const start = preset === 'custom' ? customStart : preset === 'today' ? today : periodStart(today, preset === 'year' ? 'year' : 'month');
  const end = preset === 'custom' ? customEnd : today;
  const invalid = !dateValid(end) || (!balance && (!dateValid(start) || start > end));
  const filters = useMemo(() => {
    const query = new URLSearchParams();
    if (balance) query.set('as_of', end);
    else {
      query.set('start_date', start);
      query.set(name === 'general-ledger' ? 'as_of' : 'end_date', end);
    }
    if (name === 'general-ledger') query.set('account_code', accountCode);
    if (locationId && item?.group === 'Inventory') query.set('location_id', String(locationId));
    return query.toString();
  }, [balance, end, start, name, accountCode, locationId, item?.group]);
  const key = `${name}:${businessId}:${start}:${end}:${accountCode}:${locationId}:${page}:${retry}`;
  const loading = state?.key !== key;
  const data = state?.key === key ? state.data : null;
  const error = state?.key === key ? state.error : '';
  useEffect(() => {
    if (!session?.token || !businessId || !item || !name || invalid || !canReadReport(session?.account, name ?? '') || (name === 'general-ledger' && !accountCode)) return;
    const query = new URLSearchParams(filters);
    query.set('view', 'document');
    query.set('page', String(page));
    let active = true;
    void api.report(session.token, businessId, name, query).then((result) => {
      if (active) setState({ key, data: result, error: '' });
    }).catch((problem: Error) => { if (active) setState({ key, data: null, error: problem.message }); });
    return () => { active = false; };
  }, [session?.token, session?.account, businessId, item, name, invalid, filters, accountCode, page, key]);
  useEffect(() => {
    if (!session?.token || !businessId || item?.group !== 'Inventory') return;
    let active = true;
    void api.locations(session.token, businessId).then((result) => { if (active) setLocations(result.locations); }).catch(() => {});
    return () => { active = false; };
  }, [session?.token, businessId, item?.group]);
  function selectPreset(next: typeof preset) {
    if (next === 'custom' && preset !== 'custom') { setCustomStart(start); setCustomEnd(end); }
    setPreset(next); setPage(1);
  }
  function openRow(row: Record<string, unknown>) {
    releaseWebFocus();
    const source = value(row, 'source_type');
    const sourceId = value(row, 'source_id') || value(row, 'id');
    if (typeof row.sale_id === 'string') openSaleDetail(row.sale_id);
    else if (name === 'trial-balance' || name === 'balance-sheet' || name === 'profit-loss') {
      const code = value(row, 'id');
      if (code) router.push({ pathname: '/reports/[name]', params: { name: 'general-ledger',
        account_code: code, as_of: end, ...(name === 'profit-loss' ? { start_date: start } : {}) } });
    } else if (name === 'daily-sales' && row.date) router.push({ pathname: '/reports/[name]', params: { name: 'sales-summary', start_date: value(row, 'date'), end_date: value(row, 'date') } });
    else if (name === 'best-sellers' && row.product_id) router.push({ pathname: '/reports/sales', params: { start_date: start, end_date: end, product_id: value(row, 'product_id'), ...(row.variant_id ? { variant_id: value(row, 'variant_id') } : {}) } });
    else if (source === 'sale' && sourceId) openSaleDetail(sourceId);
    else if ((source === 'purchase' || row.document_type === 'purchase') && sourceId) router.push(`/purchases/${sourceId}` as Href);
    else if (row.product_id) router.push(`/products/${row.product_id}` as Href);
  }
  async function saveRevision() {
    if (!revision || !session?.token || !businessId) return;
    if (!dateValid(revision.date) || !revision.reason.trim()) { setRevisionError('Enter a valid due date and reason.'); return; }
    setSavingRevision(true); setRevisionError('');
    try {
      await api.rescheduleDue(session.token, businessId, revision.kind, revision.id, revision.date, revision.reason.trim(), revision.command);
      setRevision(null); setRetry((n) => n + 1);
    } catch (problem) { setRevisionError(problem instanceof Error ? problem.message : 'Could not update due date.'); }
    finally { setSavingRevision(false); }
  }
  if (!canReadReport(session?.account, name ?? '') || !item) return null;
  const rows = data?.rows ?? [];
  const dueKind = name === 'customer-dues' ? 'sale' : name === 'supplier-dues' ? 'purchase' : undefined;
  const rowAction = (index: number) => {
    const row = rows[index];
    if (!row || !(row.sale_id || row.product_id || row.document_type === 'purchase'
      || ['sale', 'purchase'].includes(value(row, 'source_type'))
      || ['daily-sales', 'trial-balance', 'balance-sheet', 'profit-loss'].includes(name))) return undefined;
    const label = value(row, 'sale_number') || value(row, 'number') || value(row, 'name') || value(row, 'date') || 'record';
    return { label: `Open ${label}`, onPress: () => openRow(row) };
  };
  const rescheduleAction = dueKind && canReschedule(dueKind) ? (index: number) => {
    const row = rows[index];
    if (!row || row.document_type === 'opening') return undefined;
    return { label: `Reschedule ${value(row, 'number')}`, onPress: () => {
      setRevision({ id: value(row, 'id'), kind: dueKind, date: value(row, 'due_date'), reason: '', command: commandId() });
      setRevisionError('');
    } };
  } : undefined;
  return <SafeAreaView style={styles.safe}><ScrollView style={{ flex: 1 }} keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" contentContainerStyle={styles.content} refreshControl={<RefreshControl refreshing={retry > 0 && loading && !invalid} onRefresh={() => setRetry((value) => value + 1)} />}>
    <View style={styles.heading}><Pressable onPress={() => goBackFromReport('/reports')} accessibilityRole="button" accessibilityLabel="Back to reports" style={styles.back}><AppSymbol name="back" size={20} color="#15211F" /></Pressable><View style={{ flex: 1 }}><Text style={styles.eyebrow}>{item.group.toUpperCase()}</Text><Text style={styles.title}>{item.title}</Text></View></View>
    <Text style={styles.muted}>{item.subtitle}</Text>
    <View style={styles.controls}><Text style={styles.label}>{balance ? 'AS OF DATE' : 'DATE RANGE'}</Text><View style={styles.choices}>
      {datePresets.filter(([id]) => !balance || id === 'today' || id === 'custom').map(([id, label]) => <Pressable
        key={id} onPress={() => selectPreset(id)} accessibilityRole="button" accessibilityState={{ selected: preset === id }}
        style={[styles.choice, preset === id && styles.chosen]}><Text style={[styles.choiceText, preset === id && styles.chosenText]}>{label}</Text>
      </Pressable>)}
    </View>
      {preset === 'custom' && <View style={{ gap: 8 }}>
        {!balance && <DateField label="Start date" value={customStart} onChange={(date) => { setCustomStart(date); setPage(1); }} />}
        <DateField label={balance ? 'As of date' : 'End date'} value={customEnd} onChange={(date) => { setCustomEnd(date); setPage(1); }} />
      </View>}
      <Text style={styles.muted}>{balance ? `As of ${end}` : `${start} to ${end} · inclusive`}</Text>
      {name === 'general-ledger' && session?.token && businessId && <ReportAccountPicker token={session.token}
        businessId={businessId} code={accountCode} displayCode={data?.account?.display_code} accountName={data?.account?.name}
        onSelect={(code) => { setAccountCode(code); setPage(1); }} />}
      {item.group === 'Inventory' && <ScrollView horizontal contentContainerStyle={styles.locations}><Pressable onPress={() => { setLocationId(null); setPage(1); }} style={[styles.choice, !locationId && styles.chosen]}><Text style={styles.choiceText}>All locations</Text></Pressable>{locations.map((location) => <Pressable key={location.id} onPress={() => { setLocationId(location.id); setPage(1); }} style={[styles.choice, locationId === location.id && styles.chosen]}><Text style={styles.choiceText}>{location.name}</Text></Pressable>)}</ScrollView>}
    </View>
    {invalid ? <Text style={styles.error}>Choose a valid date range.</Text> : name === 'general-ledger' && !accountCode
      ? <Text style={styles.muted}>Choose an account, or open one from Trial Balance.</Text>
      : loading ? <View style={styles.state}><ActivityIndicator color="#006D64" /><Text style={styles.muted}>Loading report…</Text></View>
      : error || !data?.document ? <View style={styles.state}>
        <Text accessibilityRole="alert" style={styles.error}>{error || 'The report document is unavailable. Try again.'}</Text>
        <Pressable onPress={() => setRetry((n) => n + 1)} style={styles.retry}><Text style={styles.retryText}>Try again</Text></Pressable>
      </View> : <>
      <ReportDocumentPreview document={data.document} getRowAction={rowAction} getSecondaryAction={rescheduleAction}
        unavailable={data.available === false} downloads={session?.token && businessId ? <ReportDownloads
          key={`${businessId}:${name}:${filters}`} businessId={businessId} name={name} query={filters} token={session.token}
          disabled={data.available === false} /> : undefined} />
      {data.available !== false && canReadReport(session?.account, 'sales') && <Pressable accessibilityRole="link" onPress={() => {
        releaseWebFocus();
        router.push({ pathname: '/reports/sales', params: {
          ...(balance ? { as_of: end } : { start_date: start, end_date: end }),
          ...(locationId && item.group === 'Inventory' ? { location_id: String(locationId) } : {}),
        } });
      }} style={styles.browseSales}><Text style={styles.browseTitle}>Browse sales for these dates →</Text></Pressable>}
      {revision && <View style={styles.controls}><Text style={styles.section}>Reschedule due date</Text><DateField label="New due date" value={revision.date} onChange={(date) => setRevision({ ...revision, date })} /><TextInput value={revision.reason} onChangeText={(reason) => setRevision({ ...revision, reason })} style={styles.input} placeholder="Reason for change" accessibilityLabel="Reason for rescheduling" />{!!revisionError && <Text style={styles.error}>{revisionError}</Text>}<View style={styles.pages}><Pressable onPress={() => setRevision(null)} style={styles.choice}><Text style={styles.choiceText}>Cancel</Text></Pressable><Pressable onPress={() => void saveRevision()} disabled={savingRevision} style={styles.retry}><Text style={styles.retryText}>{savingRevision ? 'Saving…' : 'Save date'}</Text></Pressable></View></View>}
      {(page > 1 || !!data.next_page) && <View style={styles.pages}><Text style={styles.muted}>Page {page}</Text>
        {page > 1 && <Pressable onPress={() => setPage((n) => n - 1)} style={styles.retry}><Text style={styles.retryText}>Previous</Text></Pressable>}
        {!!data.next_page && <Pressable onPress={() => setPage(data.next_page ?? 1)} style={styles.retry}><Text style={styles.retryText}>Next page</Text></Pressable>}
      </View>}
    </>}
  </ScrollView></SafeAreaView>;
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: '#F6F8F7' }, content: { width: '100%', maxWidth: 1180, alignSelf: 'center', padding: 20, paddingBottom: 70, gap: 12 },
  heading: { flexDirection: 'row', alignItems: 'center', gap: 12 }, back: { width: 44, height: 44, borderRadius: 22, backgroundColor: '#FFFFFF', justifyContent: 'center', alignItems: 'center' },
  eyebrow: { color: '#006D64', fontSize: 10, fontWeight: '800' }, title: { color: '#15211F', fontSize: 23, fontWeight: '800' }, muted: { color: '#52635E', fontSize: 12 },
  controls: { backgroundColor: '#FFFFFF', borderRadius: 15, padding: 14, gap: 10 }, label: { color: '#52635E', fontSize: 11, fontWeight: '800' }, choices: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  choice: { minHeight: 38, paddingHorizontal: 11, justifyContent: 'center', borderWidth: 1, borderColor: '#DCE6E2', borderRadius: 9 }, chosen: { backgroundColor: '#DDF3EF', borderColor: '#006D64' }, choiceText: { color: '#52635E', fontSize: 12, fontWeight: '700' }, chosenText: { color: '#006D64' },
  input: { minHeight: 44, paddingHorizontal: 10, borderWidth: 1, borderColor: '#DCE6E2', borderRadius: 9, color: '#15211F' }, locations: { gap: 6 },
  state: { minHeight: 130, alignItems: 'center', justifyContent: 'center', gap: 10 }, error: { color: '#A62925', fontSize: 13 }, retry: { backgroundColor: '#006D64', paddingHorizontal: 15, paddingVertical: 11, borderRadius: 10 }, retryText: { color: '#FFFFFF', fontWeight: '800' },
  section: { color: '#15211F', fontSize: 16, fontWeight: '800' }, pages: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  browseSales: { alignSelf: 'flex-start', paddingVertical: 10 }, browseTitle: { color: '#006D64', fontSize: 13, fontWeight: '800', textDecorationLine: 'underline' },
});
