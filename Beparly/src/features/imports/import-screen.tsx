import * as Crypto from 'expo-crypto';
import * as DocumentPicker from 'expo-document-picker';
import { router, useLocalSearchParams, type Href } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, type ScrollViewInstance, StyleSheet, TextInput, useWindowDimensions, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppSymbol, type AppSymbolName } from '@/components/app-symbol';
import { AppText as Text } from '@/components/app-text';
import { palette as p, radius, spacing } from '@/constants/design-system';
import { useAuth } from '@/features/auth/auth-context';
import { api } from '@/services/api';
import { downloadImportFile, uploadImport } from './file-transfer';
import { importFileError, importProgress } from './import-rules';
import { processImportBatches } from './process-import';
import type { ImportFormat, ImportItem, ImportKind, ImportSession, ImportStatus, ImportSummary, ImportType } from './types';

const icons: Record<ImportKind, AppSymbolName> = { products: 'products', variants: 'duplicate', packaging: 'package', categories: 'category', customers: 'parties', suppliers: 'purchase', locations: 'stock' };
const statusLabels: Record<ImportStatus, string> = { ready: 'Ready to import', confirmation: 'Needs confirmation', rejected: 'Needs correction', created: 'Created', role_added: 'Role added' };
const destinations: Record<ImportKind, string> = { products: '/products', variants: '/products', packaging: '/products', categories: '/products', customers: '/contacts', suppliers: '/suppliers', locations: '/stock' };

function Action({ label, onPress, secondary = false, disabled = false, icon }: { label: string; onPress: () => void; secondary?: boolean; disabled?: boolean; icon?: AppSymbolName }) {
  return <Pressable accessibilityRole="button" accessibilityState={{ disabled }} disabled={disabled} onPress={onPress}
    style={({ pressed }) => [s.action, secondary && s.secondaryAction, disabled && s.disabled, pressed && s.pressed]}>
    {icon && <AppSymbol name={icon} size={18} color={secondary ? p.primaryDeep : p.surface} />}
    <Text style={[s.actionLabel, secondary && s.secondaryLabel]}>{label}</Text>
  </Pressable>;
}

function approvalId(item: ImportItem) {
  return item.contact?.id ?? item.review?.product?.id;
}

function ReviewItem({ item, wide, approved, locked, onApprove, onChoose, fields }: { item: ImportItem; wide: boolean; approved: boolean; locked: boolean; onApprove: () => void; onChoose: (field: string, value: string) => void; fields: ImportType['fields'] }) {
  const [expanded, setExpanded] = useState(false);
  const first = item.rows[0];
  const title = first.values.name || first.values.label || first.values.sku;
  const problem = item.status === 'rejected';
  const confirmation = item.status === 'confirmation';
  const variantMatch = item.review?.product;
  const matchIssue = item.issues.find(issue => issue.choices?.length);
  return <View style={[s.reviewItem, wide && s.tableRow]}>
    <View style={wide ? s.rowNumber : undefined}><Text style={s.caption}>{item.rows.length > 1 ? `Rows ${first.number}–${item.rows[item.rows.length - 1].number}` : `Row ${first.number}`}</Text></View>
    <View style={s.recordMain}>
      <Text style={s.recordTitle}>{title}</Text>
      {item.rows.length > 1 && <Text style={s.caption}>{item.rows.length} variants</Text>}
      {!!first.values.sku && <Text style={s.caption}>SKU {first.values.sku}</Text>}
      {!!item.review?.new_category && <Text style={s.caption}>New category · {item.review.new_category}</Text>}
      {!!item.review?.new_supplier && <Text style={s.caption}>New supplier · {item.review.new_supplier}</Text>}
      {(item.review?.stock ?? []).slice(0, expanded ? undefined : 2).map((stock, index) =>
        <Text key={index} style={s.caption}>Opening stock · {stock.quantity} at {stock.location}</Text>)}
      {!!item.issues.length && <View style={s.issueBox}>{item.issues.slice(0, expanded ? undefined : 2).map((issue, index) => <Text key={index} style={s.issue}>
        {issue.row !== first.number ? `Row ${issue.row} · ` : ''}{issue.field === 'row' ? '' : `${fields.find(field => field.key === issue.field)?.label ?? issue.field.replaceAll('_', ' ')}: `}{issue.message}
      </Text>)}</View>}
      {matchIssue && !locked && <View style={s.confirmBox}>
        <Text style={s.recordTitle}>Choose the correct match</Text>
        {matchIssue.choices?.map(choice => <Action key={choice.value} label={choice.label} secondary onPress={() => onChoose(matchIssue.field, choice.value)} />)}
      </View>}
      {confirmation && (item.contact || variantMatch) && <View style={s.confirmBox}>
        <Text style={s.recordTitle}>{variantMatch ? variantMatch.name : item.contact?.name}</Text>
        {item.contact && <Text style={s.body}>{item.contact.phone} · {item.contact.is_customer ? 'Customer' : 'Supplier'}</Text>}
        <Text style={s.caption}>{variantMatch ? 'Add the new variants to this existing product.' : `Keep their profile and add the ${item.contact?.is_customer ? 'supplier' : 'customer'} role.`}</Text>
        <Pressable accessibilityRole="checkbox" accessibilityState={{ checked: approved, disabled: locked }} disabled={locked} onPress={onApprove} style={s.checkAction}>
          <View style={[s.checkbox, approved && s.checkboxOn]}>{approved && <AppSymbol name="activate" size={17} color={p.surface} />}</View>
          <Text style={s.checkLabel}>{variantMatch ? 'Add these variants' : 'Approve this role'}</Text>
        </Pressable>
      </View>}
      <Pressable accessibilityRole="button" accessibilityState={{ expanded }} onPress={() => setExpanded(v => !v)} style={s.detailsAction}>
        <Text style={s.link}>{expanded ? 'Hide details' : 'View row details'}</Text><AppSymbol name={expanded ? 'up' : 'down'} size={16} color={p.primaryDeep} />
      </Pressable>
      {expanded && item.rows.map(row => <View key={row.number} style={s.details}>
        {item.rows.length > 1 && <Text style={s.recordTitle}>Row {row.number}</Text>}
        {Object.entries(row.values).filter(([, value]) => value).map(([key, value]) => <View key={key} style={s.detailLine}><Text style={s.detailKey}>{fields.find(field => field.key === key)?.label ?? key.replaceAll('_', ' ')}</Text><Text style={s.detailValue}>{value}</Text></View>)}
      </View>)}
    </View>
    <View style={[s.badge, problem ? s.badgeError : confirmation ? s.badgeWarning : s.badgeSuccess]}><Text style={[s.badgeText, problem && s.issue]}>{statusLabels[item.status]}</Text></View>
  </View>;
}

export function ImportScreen() {
  const { session } = useAuth();
  const params = useLocalSearchParams<{ kind?: string }>();
  return <ImportWizard key={`${session?.user.id}:${session?.account?.business.id}:${params.kind ?? ''}`} />;
}

function ImportWizard() {
  const { session, refreshBusinesses } = useAuth();
  const token = session?.token;
  const businessId = session?.account?.business.id;
  const params = useLocalSearchParams<{ kind?: string }>();
  const { width } = useWindowDimensions();
  const wide = width >= 1000;
  const [types, setTypes] = useState<ImportType[]>([]);
  const [recent, setRecent] = useState<ImportSummary[]>([]);
  const [kind, setKind] = useState<ImportKind | null>(null);
  const [file, setFile] = useState<DocumentPicker.DocumentPickerAsset | null>(null);
  const [current, setCurrent] = useState<ImportSession | null>(null);
  const [approvals, setApprovals] = useState<string[]>([]);
  const [busy, setBusy] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [showFields, setShowFields] = useState(false);
  const [attributeCount, setAttributeCount] = useState('8');
  const [choosingType, setChoosingType] = useState(false);
  const command = useRef('');
  const operation = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const stop = useRef(false);
  const scroller = useRef<ScrollViewInstance>(null);
  const selected = types.find(type => type.kind === kind);

  const load = useCallback(async () => {
    if (!token || !businessId) return;
    const version = ++generation.current;
    try {
      const [available, sessions] = await Promise.all([api.importTypes(token, businessId), api.importSessions(token, businessId)]);
      if (version !== generation.current) return;
      setTypes(available.types); setRecent(sessions.sessions);
      if (params.kind && available.types.some(type => type.kind === params.kind)) setKind(params.kind as ImportKind);
    } catch (cause) { if (version === generation.current) setError(cause instanceof Error ? cause.message : 'Could not load import options.'); }
    finally { if (version === generation.current) setLoading(false); }
  }, [token, businessId, params.kind]);

  useEffect(() => {
    let mounted = true;
    stop.current = true;
    controller.current?.abort();
    void Promise.resolve().then(() => { if (mounted) void load(); });
    return () => { mounted = false; generation.current = -1; stop.current = true; controller.current?.abort(); };
  }, [load]);

  async function run(label: string, action: (signal: AbortSignal, active: () => boolean) => Promise<void>) {
    if (operation.current) return;
    operation.current = true; stop.current = false;
    const version = generation.current;
    const abort = new AbortController();
    controller.current = abort;
    setBusy(label); setError(''); setNotice('');
    try { await action(abort.signal, () => version === generation.current && !abort.signal.aborted); }
    catch (cause) { if (version === generation.current && !abort.signal.aborted) setError(cause instanceof Error ? cause.message : 'Something went wrong. Please try again.'); }
    finally {
      operation.current = false;
      if (version === generation.current) setBusy('');
    }
  }

  function reset() {
    setCurrent(null); setFile(null); setApprovals([]); setError(''); setNotice(''); command.current = '';
    scroller.current?.scrollTo({ y: 0, animated: true });
    if (token && businessId) void api.importSessions(token, businessId).then(result => setRecent(result.sessions)).catch(() => {});
  }

  function download(format: ImportFormat, errors = false) {
    if (!token || !businessId || !kind) return;
    if (!errors && (kind === 'products' || kind === 'packaging') && !/^\d+$/.test(attributeCount)) {
      setError('Enter the number of attributes to include in the template.'); return;
    }
    void run('Preparing download…', async (signal, active) => {
      const suffix = errors ? `${current!.id}/errors/` : `templates/${kind}/${kind === 'products' || kind === 'packaging' ? `?attribute_count=${attributeCount}` : ''}`;
      await downloadImportFile(token, businessId, suffix, format, `${kind}-${errors ? 'errors' : 'template'}`, signal);
      if (active()) setNotice(errors ? 'Error file ready. Correct the rows, remove source_row and error columns, then upload again.' : 'Template ready. Fill the Data sheet and keep the column names unchanged.');
    });
  }

  function pick() {
    void run('Opening files…', async (_signal, active) => {
      const result = await DocumentPicker.getDocumentAsync({ type: ['text/csv', 'text/comma-separated-values', 'application/csv', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'], copyToCacheDirectory: true, multiple: false });
      if (result.canceled || !active()) return;
      const asset = result.assets[0];
      const problem = importFileError(asset.name, asset.size);
      if (problem) throw new Error(problem);
      setFile(asset); command.current = Crypto.randomUUID();
    });
  }

  function upload() {
    if (!token || !businessId || !kind || !file) return;
    void run('Uploading and checking rows…', async (signal, active) => {
      const result = await uploadImport(token, businessId, kind, file, command.current, signal);
      if (!active()) return;
      setKind(result.kind); setCurrent(result); setApprovals(result.approved_contacts);
      scroller.current?.scrollTo({ y: 0, animated: true });
    });
  }

  function open(summary: ImportSummary) {
    if (!token || !businessId) return;
    void run('Opening import…', async (_signal, active) => {
      const result = await api.importSession(token, businessId, summary.id);
      if (!active()) return;
      setKind(result.kind); setCurrent(result); setApprovals(result.approved_contacts); setFile(null);
      scroller.current?.scrollTo({ y: 0, animated: true });
    });
  }

  function process() {
    if (!token || !businessId || !current) return;
    const id = current.id;
    void run('Importing records…', async (_signal, active) => {
      const result = await processImportBatches(current, approvals, {
        process: approved => api.processImport(token, businessId, id, approved),
        onProgress: setCurrent, isActive: active, shouldPause: () => stop.current,
      });
      if (!result) return;
      if (result.status === 'completed') {
        setNotice('Import finished. Your lists will show the new records when opened.');
        void refreshBusinesses().catch(() => {});
      } else setNotice('Import paused. Your completed records are saved; resume whenever you are ready.');
    });
  }

  function page(value: number) {
    if (!token || !businessId || !current) return;
    void run('Loading rows…', async (_signal, active) => {
      const result = await api.importSession(token, businessId, current.id, value);
      if (active()) setCurrent(result);
    });
  }

  function chooseMatch(position: number, field: string, value: string) {
    if (!token || !businessId || !current) return;
    void run('Checking match…', async (_signal, active) => {
      const result = await api.resolveImport(token, businessId, current.id, position, field, value);
      if (active()) {
        setCurrent(result);
        setApprovals(result.approved_contacts);
      }
    });
  }

  const completed = current?.status === 'completed';
  const progress = current ? importProgress(current) : null;
  const step = current ? (completed ? 3 : 2) : selected ? 1 : 0;
  const approvalCount = approvals.length;
  const newCategories = current?.additions?.new_category ?? [];
  const newSuppliers = current?.additions?.new_supplier ?? [];

  return <SafeAreaView style={s.safe}>
    <View style={s.header}><View style={s.headerInner}>
      <Pressable accessibilityRole="button" accessibilityLabel="Go back" onPress={() => { stop.current = true; if (router.canGoBack()) router.back(); else router.replace('/more' as Href); }} style={s.back}><AppSymbol name="back" size={22} color={p.primaryDeep} /></Pressable>
      <View style={s.flex}><Text style={s.title}>Import data</Text><Text style={s.caption}>{session?.account?.business.name}</Text></View>
      <View style={s.online}><View style={s.dot} /><Text style={s.caption}>Online import</Text></View>
    </View></View>
    <ScrollView ref={scroller} contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">
      <View style={s.content}>
        <View style={s.steps}>{['Choose data', 'Template & file', 'Review & import', 'Results'].map((label, index) => <View key={label} style={s.step}>
          <View style={[s.stepNumber, index <= step && s.stepNumberActive]}><Text style={[s.stepDigit, index <= step && s.stepDigitActive]}>{index + 1}</Text></View>
          <Text style={[s.stepLabel, index === step && s.stepLabelActive]}>{label}</Text>
        </View>)}</View>

        {!!error && <View accessibilityRole="alert" style={s.errorBox}><Text style={s.issue}>{error}</Text>{loading === false && !types.length && <Action label="Try again" secondary onPress={() => { setLoading(true); setError(''); void load(); }} />}</View>}
        {!!notice && <View accessibilityLiveRegion="polite" style={s.notice}><Text style={s.body}>{notice}</Text></View>}
        {!!busy && <View accessibilityLiveRegion="polite" style={s.busy}><ActivityIndicator color={p.primaryDeep} /><Text style={s.body}>{busy}</Text>{busy === 'Importing records…' && <Action label="Pause after this batch" secondary onPress={() => { stop.current = true; }} />}</View>}
        {loading ? <ActivityIndicator color={p.primaryDeep} style={{ margin: 30 }} /> : !types.length ? <View style={s.card}><Text style={s.heading}>No import access</Text><Text style={s.body}>Ask your business owner for permission to create the records you want to import.</Text></View> : !current ? <>
          <View style={s.sectionHeading}><Text style={s.heading}>Bring your records into {session?.account?.business.name || 'your business'}</Text><Text style={s.body}>Start with a template. We’ll check your rows before you import anything.</Text></View>
          {selected && !choosingType ? <View style={[s.card, s.selectedSummary]}>
            <View style={s.typeIcon}><AppSymbol name={icons[selected.kind]} size={23} color={p.primaryDeep} /></View>
            <View style={s.flex}><Text style={s.recordTitle}>{selected.label}</Text><Text style={s.caption}>{selected.description}</Text></View>
            <Action label="Change" secondary disabled={!!busy} onPress={() => setChoosingType(true)} />
          </View> : <View style={s.typeGrid}>{types.map(type => <Pressable key={type.kind} accessibilityRole="radio" accessibilityState={{ selected: kind === type.kind, disabled: !!busy }} disabled={!!busy}
            onPress={() => { setKind(type.kind); setFile(null); setError(''); setNotice(''); setShowFields(false); setChoosingType(false); scroller.current?.scrollTo({ y: 0, animated: true }); }}
            style={({ pressed }) => [s.typeCard, wide && s.typeCardWide, kind === type.kind && s.typeSelected, pressed && s.pressed]}>
            <View style={s.typeIcon}><AppSymbol name={icons[type.kind]} size={23} color={p.primaryDeep} /></View>
            <View style={s.flex}><Text style={s.recordTitle}>{type.label}</Text><Text style={s.caption}>{type.description}</Text></View>
            {kind === type.kind && <AppSymbol name="activate" size={20} color={p.primaryDeep} />}
          </Pressable>)}</View>}
          {selected && !choosingType && <View style={s.card}>
            <Text style={s.heading}>{selected.label}</Text><Text style={s.body}>{selected.prerequisites}</Text>
            <Text style={s.caption}>Excel or UTF-8 CSV · Up to 1,000 rows · Maximum 5 MB</Text>
            <View style={s.subsection}><Text style={s.recordTitle}>1. Download and fill your template</Text>
              <Text style={s.body}>Enter your records below the sample row. The importer skips the sample automatically. In Excel, use the Data sheet.</Text>
              {(kind === 'products' || kind === 'packaging') && <View style={s.fieldGuide}>
                <Text style={s.recordTitle}>Attribute columns</Text>
                <TextInput accessibilityLabel="Number of attributes in template" value={attributeCount} onChangeText={setAttributeCount}
                  keyboardType="number-pad" editable={!busy} style={{ minHeight: 48, borderWidth: 1, borderColor: p.border, borderRadius: radius.sm, paddingHorizontal: spacing.md, color: p.ink }} />
                <Text style={s.caption}>Choose how many to include, or add more Attribute / Value column pairs in your file.</Text>
              </View>}
              <View style={s.actions}><Action label="Download Excel template" icon="reports" secondary disabled={!!busy} onPress={() => download('xlsx')} /><Action label="CSV template" secondary disabled={!!busy} onPress={() => download('csv')} /></View>
              <Pressable accessibilityRole="button" accessibilityState={{ expanded: showFields }} onPress={() => setShowFields(v => !v)} style={s.detailsAction}><Text style={s.link}>{showFields ? 'Hide columns' : 'View columns and required fields'}</Text><AppSymbol name={showFields ? 'up' : 'down'} size={16} color={p.primaryDeep} /></Pressable>
              {showFields && <View style={s.details}>{selected.fields.map(field => <View style={s.fieldGuide} key={field.key}><Text style={s.recordTitle}>{field.label}{field.required ? ' *' : ''}</Text>{field.help && <Text style={s.caption}>{field.help}</Text>}</View>)}</View>}
            </View>
            <View style={s.subsection}><Text style={s.recordTitle}>2. Upload your completed file</Text><Text style={s.body}>Valid rows can be imported even if other rows need correction. Existing records stay protected.</Text>
              {file ? <View style={s.fileBox}><AppSymbol name="attachFile" size={24} color={p.primaryDeep} /><View style={s.flex}><Text style={s.recordTitle}>{file.name}</Text><Text style={s.caption}>{file.size ? `${Math.ceil(file.size / 1024)} KB · ` : ''}Ready to check</Text></View><Pressable accessibilityRole="button" accessibilityLabel="Remove selected file" disabled={!!busy} onPress={() => setFile(null)} style={s.back}><AppSymbol name="close" size={20} color={p.secondary} /></Pressable></View> : null}
              <View style={s.actions}><Action label={file ? 'Replace file' : 'Choose completed file'} icon="attachFile" secondary disabled={!!busy} onPress={pick} />{file && <Action label="Upload & review" disabled={!!busy} onPress={upload} />}</View>
            </View>
          </View>}
            {!!recent.length && <View style={s.card}><Text style={s.heading}>Recent imports</Text><Text style={s.body}>Resume an interrupted import or open its results.</Text>{recent.map(item => <Pressable accessibilityRole="button" key={item.id} disabled={!!busy} onPress={() => open(item)} style={s.recentRow}><View style={s.flex}><Text style={s.recordTitle}>{item.filename}</Text><Text style={s.caption}>{types.find(type => type.kind === item.kind)?.label ?? 'Products'} · {new Date(item.created_at).toLocaleDateString()} · {item.status === 'completed' ? 'Completed' : item.status === 'review' ? 'Ready for review' : 'Paused / in progress'}</Text></View><AppSymbol name="chevron" size={20} color={p.primaryDeep} /></Pressable>)}</View>}
        </> : <>
          <View style={s.card}><View style={s.actions}><View style={s.flex}><Text style={s.heading}>{completed ? 'Import results' : current.status === 'importing' ? 'Continue your import' : 'Review your file'}</Text><Text style={s.body}>{current.filename}</Text></View>{!busy && !completed && <Action label="Use another file" secondary onPress={reset} />}</View>
            <View style={s.stats}>{([
              ['Ready', current.totals.ready, p.primarySoft], ['Needs confirmation', current.totals.confirmation, p.amberSoft],
              ['Needs correction', current.totals.rejected, p.orangeSoft], ['Created', current.totals.created, p.primarySoft], ['Roles added', current.totals.role_added, p.blueSoft],
            ] as const).filter(([, count]) => count > 0).map(([label, count, color]) => <View key={label} style={[s.stat, { backgroundColor: color }]}><Text style={s.statNumber}>{count}</Text><Text style={s.caption}>{label}</Text></View>)}</View>
            {current.status !== 'review' && progress && <View accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: progress.total, now: progress.finished }}><View style={s.progressTrack}><View style={[s.progressFill, { width: `${progress.percent}%` }]} /></View><Text style={s.caption}>{progress.finished} of {progress.total} rows processed</Text></View>}
            {!completed && <><Text style={s.body}>Choose or confirm matches where prompted. You can import ready rows and correct the rest later.</Text>
              {current.totals.confirmation > 0 && <Text style={s.caption}>{approvalCount} approved match{approvalCount === 1 ? '' : 'es'}.</Text>}
              {(newCategories.length > 0 || newSuppliers.length > 0) && <View style={s.confirmBox}>
                <Text style={s.recordTitle}>Also created when you import</Text>
                {newCategories.length > 0 && <Text style={s.body}>Categories · {newCategories.slice(0, 3).join(', ')}{newCategories.length > 3 ? ` and ${newCategories.length - 3} more` : ''}</Text>}
                {newSuppliers.length > 0 && <Text style={s.body}>Suppliers · {newSuppliers.slice(0, 3).join(', ')}{newSuppliers.length > 3 ? ` and ${newSuppliers.length - 3} more` : ''}</Text>}
              </View>}
              <Action label={current.status === 'importing' ? 'Resume import' : 'Import valid rows'} disabled={!!busy || (!current.totals.ready && !approvalCount)} onPress={process} />
            </>}
            {completed && <View style={s.actions}><Action label="View records" icon="chevron" onPress={() => router.push(destinations[current.kind] as Href)} /><Action label="Import another file" secondary onPress={reset} /></View>}
            {current.totals.rejected > 0 && <View style={s.subsection}><Text style={s.recordTitle}>Correct the rejected rows</Text><Text style={s.body}>Download the rejected rows, fix the listed fields, and upload the corrected file again.</Text><View style={s.actions}><Action label="Download errors · Excel" secondary disabled={!!busy} onPress={() => download('xlsx', true)} /><Action label="CSV" secondary disabled={!!busy} onPress={() => download('csv', true)} /></View></View>}
          </View>
          <View style={s.review}><Text style={s.heading}>{completed ? 'Row results' : 'Review rows'}</Text><Text style={s.caption}>Corrections first, then confirmations and valid records.</Text>
            {wide && <View style={s.tableHeader}><Text style={[s.caption, s.rowNumber]}>SOURCE</Text><Text style={[s.caption, s.flex]}>RECORD & DETAILS</Text><Text style={[s.caption, { width: 150 }]}>STATUS</Text></View>}
            {current.items.map(item => {
              const id = approvalId(item);
              return <ReviewItem key={item.position} fields={selected?.fields ?? []} item={item} wide={wide}
                approved={!!id && approvals.includes(id)} locked={!!busy || current.status !== 'review'}
                onChoose={(field, value) => chooseMatch(item.position, field, value)}
                onApprove={() => { if (id) setApprovals(previous => previous.includes(id) ? previous.filter(value => value !== id) : [...previous, id]); }} />;
            })}
            {current.pages > 1 && <View style={s.pagination}><Action label="Previous" secondary disabled={!!busy || current.page <= 1} onPress={() => page(current.page - 1)} /><Text style={s.caption}>Page {current.page} / {current.pages}</Text><Action label="Next" secondary disabled={!!busy || current.page >= current.pages} onPress={() => page(current.page + 1)} /></View>}
          </View>
        </>}
      </View>
    </ScrollView>
  </SafeAreaView>;
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: p.background }, flex: { flex: 1, minWidth: 0, gap: 4 },
  header: { backgroundColor: p.surface, borderBottomWidth: 1, borderColor: p.border },
  headerInner: { width: '100%', maxWidth: 1080, alignSelf: 'center', paddingHorizontal: spacing.lg, paddingVertical: spacing.md, flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  back: { width: 44, minHeight: 44, alignItems: 'center', justifyContent: 'center' }, title: { color: p.ink, fontWeight: '700', fontSize: 24 },
  online: { flexDirection: 'row', alignItems: 'center', gap: 6 }, dot: { width: 6, height: 6, borderRadius: 3, backgroundColor: p.primaryDeep },
  scroll: { padding: spacing.lg, paddingBottom: 48 }, content: { width: '100%', maxWidth: 1040, alignSelf: 'center', gap: spacing.xl },
  steps: { flexDirection: 'row', gap: 6, paddingVertical: spacing.sm }, step: { flex: 1, alignItems: 'center', gap: 7 },
  stepNumber: { width: 29, height: 29, borderRadius: 15, backgroundColor: p.border, alignItems: 'center', justifyContent: 'center' }, stepNumberActive: { backgroundColor: p.primaryDeep }, stepDigit: { color: p.secondary, fontWeight: '700', fontSize: 13 }, stepDigitActive: { color: p.surface }, stepLabel: { color: p.muted, fontSize: 11, textAlign: 'center' }, stepLabelActive: { color: p.primaryDeep, fontWeight: '700' },
  sectionHeading: { gap: 6 }, heading: { fontSize: 20, fontWeight: '700', color: p.ink }, body: { fontSize: 14, color: p.secondary, lineHeight: 21 }, caption: { fontSize: 12, color: p.secondary, lineHeight: 18 },
  card: { padding: spacing.xl, borderWidth: 1, borderColor: p.border, backgroundColor: p.surface, borderRadius: radius.md, gap: spacing.md },
  selectedSummary: { flexDirection: 'row', alignItems: 'center', padding: spacing.md, gap: spacing.md },
  typeGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }, typeCard: { width: '100%', flexDirection: 'row', alignItems: 'center', gap: spacing.md, padding: spacing.lg, borderRadius: radius.md, borderWidth: 1, borderColor: p.border, backgroundColor: p.surface }, typeCardWide: { width: '48.9%', flexGrow: 1 }, typeSelected: { borderColor: p.primaryDeep, backgroundColor: p.primarySoft }, typeIcon: { width: 44, height: 44, borderRadius: radius.sm, backgroundColor: p.primarySoft, justifyContent: 'center', alignItems: 'center' },
  recordTitle: { fontSize: 14, fontWeight: '700', color: p.ink, lineHeight: 21 }, subsection: { borderTopWidth: 1, borderColor: p.border, paddingTop: spacing.lg, gap: spacing.md }, actions: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.md },
  action: { minHeight: 46, flexDirection: 'row', gap: 8, alignItems: 'center', justifyContent: 'center', paddingHorizontal: spacing.lg, paddingVertical: spacing.md, borderRadius: radius.sm, borderWidth: 1, borderColor: p.primaryDeep, backgroundColor: p.primaryDeep }, secondaryAction: { backgroundColor: p.surface, borderColor: p.border }, actionLabel: { color: p.surface, fontWeight: '700', fontSize: 13, textAlign: 'center', flexShrink: 1 }, secondaryLabel: { color: p.primaryDeep }, disabled: { opacity: .5 }, pressed: { opacity: .76 },
  fileBox: { flexDirection: 'row', alignItems: 'center', padding: spacing.md, gap: spacing.md, borderRadius: radius.sm, backgroundColor: p.primarySoft }, detailsAction: { minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 6, alignSelf: 'flex-start' }, link: { color: p.primaryDeep, fontWeight: '700', fontSize: 12 }, details: { backgroundColor: p.background, padding: spacing.md, gap: 10, borderRadius: radius.sm }, fieldGuide: { gap: 2 }, detailLine: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 }, detailKey: { color: p.secondary, fontSize: 12, width: 130 }, detailValue: { flex: 1, color: p.ink, fontSize: 12, minWidth: 100 },
  errorBox: { backgroundColor: p.orangeSoft, padding: spacing.lg, borderRadius: radius.sm, gap: spacing.md }, issue: { color: '#A62925', fontSize: 12, lineHeight: 19 }, notice: { backgroundColor: p.primarySoft, padding: spacing.lg, borderRadius: radius.sm }, busy: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md, alignItems: 'center', padding: spacing.md },
  recentRow: { borderTopWidth: 1, borderColor: p.border, flexDirection: 'row', alignItems: 'center', minHeight: 64, paddingVertical: spacing.md, gap: spacing.md },
  stats: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }, stat: { flexGrow: 1, minWidth: 100, borderRadius: radius.sm, padding: spacing.md, gap: 4 }, statNumber: { fontSize: 25, fontWeight: '700', color: p.ink }, progressTrack: { height: 7, backgroundColor: p.border, borderRadius: 4, marginBottom: 8, overflow: 'hidden' }, progressFill: { height: '100%', backgroundColor: p.primaryDeep },
  review: { gap: spacing.sm }, reviewItem: { padding: spacing.lg, backgroundColor: p.surface, borderWidth: 1, borderColor: p.border, borderRadius: radius.sm, gap: spacing.md, marginTop: 4 }, tableRow: { flexDirection: 'row', alignItems: 'flex-start', borderRadius: 0, marginTop: 0 }, rowNumber: { width: 100, paddingRight: 8 }, recordMain: { flex: 1, gap: 4 }, tableHeader: { flexDirection: 'row', padding: spacing.lg, gap: spacing.md }, badge: { paddingHorizontal: 9, paddingVertical: 5, borderRadius: 8, alignSelf: 'flex-start', maxWidth: 150 }, badgeText: { fontSize: 11, fontWeight: '700', color: p.primaryDeep }, badgeError: { backgroundColor: p.orangeSoft }, badgeWarning: { backgroundColor: p.amberSoft }, badgeSuccess: { backgroundColor: p.primarySoft }, issueBox: { gap: 3, marginTop: 6 }, confirmBox: { padding: spacing.md, backgroundColor: p.amberSoft, borderRadius: radius.sm, gap: 6, marginTop: 6 }, checkAction: { flexDirection: 'row', gap: 10, alignItems: 'center', minHeight: 44 }, checkbox: { width: 24, height: 24, borderWidth: 1, borderColor: p.primaryDeep, borderRadius: 6, alignItems: 'center', justifyContent: 'center', backgroundColor: p.surface }, checkboxOn: { backgroundColor: p.primaryDeep }, checkLabel: { fontSize: 13, color: p.ink, flexShrink: 1 }, pagination: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8, paddingTop: spacing.md },
});
