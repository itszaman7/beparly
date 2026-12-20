import * as Crypto from 'expo-crypto';
import { router, usePreventRemove, type Href } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, FlatList, Modal, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppText as Text } from '@/components/app-text';
import { appFontFamily, palette, radius, spacing } from '@/constants/design-system';
import { useAuth } from '@/features/auth/auth-context';
import { api, ApiError, type Product, type Variant } from '@/services/api';
import { applyPastedCells, cellEditable, rowChanged, rowPatch, type BulkColumn, type BulkPermissions, type BulkRow, type BulkValues } from './bulk-editor-rules';

const columns: BulkColumn[] = [
  { key: 'name', label: 'Product name' }, { key: 'retail_price', label: 'Selling price', numeric: true },
  { key: 'wholesale_price', label: 'Wholesale price', numeric: true }, { key: 'purchase_price', label: 'Buying price', numeric: true },
  { key: 'sku', label: 'SKU' }, { key: 'barcode', label: 'Barcode' }, { key: 'category', label: 'Category' },
  { key: 'supplier_id', label: 'Supplier' }, { key: 'description', label: 'Description' }, { key: 'base_unit', label: 'Base unit' },
  { key: 'minimum_stock', label: 'Low-stock threshold', numeric: true },
  { key: 'stock_quantity', label: 'Stock · use Details' },
  { key: 'tracking_mode', label: 'Tracking', options: [{ value: 'simple', label: 'Simple' }, { value: 'batch', label: 'Batch' }, { value: 'expiry', label: 'Expiry' }] },
  { key: 'is_active', label: 'Status', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] },
];
const defaultColumns = ['name', 'retail_price', 'wholesale_price', 'purchase_price', 'sku', 'category'];
const noPermissions: BulkPermissions = { products: false, variants: false, prices: false, costs: false, archive: false, suppliers: false };
type Options = { categories: { id: string; name: string; parent_id: string | null }[]; suppliers: { id: string; name: string }[] };

function valuesFor(product: Product, variant?: Variant): BulkValues {
  const source = variant ?? product;
  const values: BulkValues = {
    name: product.name, category: product.category ?? '', supplier_id: product.supplier_id ?? '', description: product.description,
    sku: source.sku, barcode: source.barcode, base_unit: source.base_unit, retail_price: source.retail_price ?? '',
    wholesale_price: source.wholesale_price ?? '', purchase_price: source.purchase_price ?? '',
    minimum_stock: source.minimum_stock, tracking_mode: source.tracking_mode, is_active: String(source.is_active),
    stock_quantity: source.stock_quantity ?? '',
  };
  for (const [name, value] of Object.entries(variant?.selections ?? product.specifications ?? {})) values['attribute:' + name] = value;
  return values;
}

function rowsFor(products: Product[]): BulkRow[] {
  return products.flatMap(product => {
    const original = valuesFor(product);
    const row: BulkRow = { key: product.id, productId: product.id, parent: product.product_type === 'variant',
      title: product.name, version: product.updated_at, original, values: { ...original } };
    return [row, ...(product.variants ?? []).map(variant => {
      const original = valuesFor(product, variant);
      return { key: variant.id, productId: product.id, variantId: variant.id, parent: false,
        title: variant.label, version: variant.updated_at!, original, values: { ...original } };
    })];
  });
}

function Button({ label, onPress, disabled = false, primary = false }: {
  label: string; onPress: () => void; disabled?: boolean; primary?: boolean;
}) {
  return <Pressable accessibilityRole="button" disabled={disabled} accessibilityState={{ disabled }}
    onPress={onPress} style={[s.button, primary && s.primary, disabled && s.disabled]}>
    <Text style={[s.buttonText, primary && s.primaryText]}>{label}</Text>
  </Pressable>;
}

export function BulkEditorScreen() {
  const { session } = useAuth();
  return <Editor key={`${session?.user.id}:${session?.account?.business.id}`} />;
}

function Editor() {
  const { session } = useAuth();
  const token = session?.token;
  const businessId = session?.account?.business.id;
  const [rows, setRows] = useState<BulkRow[]>([]);
  const [permissions, setPermissions] = useState(noPermissions);
  const [options, setOptions] = useState<Options>({ categories: [], suppliers: [] });
  const [page, setPage] = useState(1);
  const [nextPage, setNextPage] = useState<number | null>(null);
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [progress, setProgress] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [shown, setShown] = useState(defaultColumns);
  const [showColumns, setShowColumns] = useState(false);
  const [attributeName, setAttributeName] = useState('');
  const [customAttributes, setCustomAttributes] = useState<string[]>([]);
  const [picker, setPicker] = useState<{ row: string; column: BulkColumn } | null>(null);
  const [pickerSearch, setPickerSearch] = useState('');
  const [discard, setDiscard] = useState<null | (() => void)>(null);
  const [allowLeave, setAllowLeave] = useState(false);
  const version = useRef(0);
  const alive = useRef(true);
  const writing = useRef(false);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; version.current += 1; };
  }, []);

  const load = useCallback(async (targetPage: number, targetQuery: string, keepDrafts = false) => {
    if (!token || !businessId) return;
    const requestVersion = ++version.current;
    setLoading(true); setError('');
    try {
      const result = await api.bulkEditor(token, businessId, targetPage, targetQuery);
      if (!alive.current || requestVersion !== version.current) return;
      const fresh = rowsFor(result.products);
      setRows(old => keepDrafts ? fresh.map(row => old.find(previous => previous.key === row.key && rowChanged(previous)) ?? row) : fresh);
      setPermissions(result.permissions); setOptions(result); setPage(result.page); setNextPage(result.next_page);
      setQuery(targetQuery);
    } catch (cause) {
      if (alive.current && requestVersion === version.current) setError(cause instanceof Error ? cause.message : 'Could not load products.');
    } finally { if (alive.current && requestVersion === version.current) setLoading(false); }
  }, [token, businessId]);
  useEffect(() => { void load(1, ''); }, [load]);

  const dirty = rows.filter(rowChanged);
  usePreventRemove(!allowLeave && (saving || dirty.length > 0), ({ repeat }) => {
    if (writing.current) return;
    setDiscard(() => () => { setAllowLeave(true); repeat(); });
  });
  const attributes = [...new Set([...customAttributes, ...rows.flatMap(row =>
    Object.keys(row.values).filter(key => key.startsWith('attribute:')).map(key => key.slice(10)))])];
  const availableColumns: BulkColumn[] = [...columns, ...attributes.map(name => ({ key: 'attribute:' + name, label: name }))]
    .filter(column => column.key !== 'purchase_price' || permissions.costs)
    .filter(column => column.key !== 'supplier_id' || permissions.suppliers);
  const activeColumns = availableColumns.filter(column => shown.includes(column.key));

  function navigate(action: () => void) {
    if (dirty.length) setDiscard(() => action); else action();
  }

  function editCell(rowKey: string, column: BulkColumn, text: string) {
    setRows(current => {
      const start = current.findIndex(row => row.key === rowKey);
      if (start < 0) return current;
      const pasted = text.includes('\t') || (column.key !== 'description' && /[\r\n]/.test(text));
      if (!pasted) return current.map(row => row.key === rowKey
        ? { ...row, values: { ...row.values, [column.key]: text }, commandId: Crypto.randomUUID(), error: undefined } : row);
      const lines = text.replace(/\r/g, '').replace(/\n$/, '').split('\n');
      const pasteColumns = activeColumns.map(cell => cell.key === 'category' || cell.key === 'supplier_id'
        ? { ...cell, options: choices(cell) } : cell);
      return current.map((row, index) => index < start || index >= start + lines.length ? row : {
        ...applyPastedCells(row, pasteColumns, activeColumns.findIndex(cell => cell.key === column.key), lines[index - start], permissions),
        commandId: Crypto.randomUUID(),
      });
    });
    setNotice('');
  }

  function choices(column: BulkColumn) {
    if (column.key === 'category') {
      const byId = new Map(options.categories.map(category => [category.id, category]));
      return [{ value: '', label: 'No category' }, ...options.categories.map(category => {
        const names = [category.name]; const seen = new Set([category.id]); let parent = category.parent_id;
        while (parent && byId.has(parent) && !seen.has(parent)) {
          const next = byId.get(parent)!; names.unshift(next.name); seen.add(parent); parent = next.parent_id;
        }
        return { value: category.id, label: names.join(' / ') };
      })];
    }
    if (column.key === 'supplier_id') return [{ value: '', label: 'No supplier' }, ...options.suppliers.map(supplier => ({ value: supplier.id, label: supplier.name }))];
    return column.options ?? [];
  }

  async function save() {
    if (!token || !businessId || writing.current || !dirty.length) return;
    writing.current = true; setSaving(true); setError(''); setNotice('');
    let saved = 0;
    for (let index = 0; index < dirty.length; index += 1) {
      if (!alive.current) break;
      const row = dirty[index];
      setProgress(`Saving ${index + 1} of ${dirty.length}`);
      try {
        await api.updateCatalogRow(token, businessId, row.productId, row.variantId, rowPatch(row), row.commandId);
        saved += 1;
        if (!alive.current) break;
        setRows(current => current.map(value => value.key === row.key
          ? { ...value, original: { ...value.values }, commandId: undefined, error: undefined } : value));
      } catch (cause) {
        if (!alive.current) break;
        const details = cause instanceof ApiError && cause.fields
          ? Object.entries(cause.fields).map(([field, issue]) => `${field.replaceAll('_', ' ')} · ${Array.isArray(issue) ? issue.join(', ') : String(issue)}`).join('\n') : '';
        setRows(current => current.map(value => value.key === row.key
          ? { ...value, error: details || (cause instanceof Error ? cause.message : 'Could not save this row.') } : value));
        if (cause instanceof ApiError && (cause.status === 0 || cause.status === 401)) break;
      }
    }
    if (alive.current) {
      await load(page, query, true);
      setNotice(`${saved} row${saved === 1 ? '' : 's'} saved.${dirty.length > saved ? ' Correct or reload the remaining rows, then save again.' : ''}`);
      setSaving(false); setProgress('');
    }
    writing.current = false;
  }

  function addAttributeColumn() {
    const name = attributeName.trim();
    if (!name || attributes.some(existing => existing.toLocaleLowerCase() === name.toLocaleLowerCase())) return;
    setCustomAttributes(current => [...current, name]);
    setShown(current => [...current, 'attribute:' + name]); setAttributeName('');
  }

  return <SafeAreaView style={s.safe}>
    <View style={s.header}><Button label="Back" disabled={saving} onPress={() => router.back()} />
      <Text style={[s.title, { flex: 1 }]}>Bulk editor</Text><Button label="Columns" disabled={saving} onPress={() => setShowColumns(true)} /></View>
    <View style={s.toolbar}><TextInput accessibilityLabel="Search products in bulk editor" style={[s.search, { flex: 1 }]}
      value={search} onChangeText={setSearch} placeholder="Product name or SKU" editable={!saving} />
      <Button label="Search" disabled={saving || loading} onPress={() => navigate(() => void load(1, search.trim()))} />
      <Button label="Reload" disabled={saving || loading} onPress={() => navigate(() => void load(page, query))} /></View>
    <Text style={s.guidance}>Edit cells or paste rows from a spreadsheet. Shared product details and variants have separate rows. Use Details for stock and photos.</Text>
    {!!error && <Text accessibilityRole="alert" style={s.error}>{error}</Text>}
    {!!notice && <Text accessibilityLiveRegion="polite" style={s.guidance}>{notice}</Text>}
    {loading ? <View style={s.center}><ActivityIndicator color={palette.primary} /><Text>Loading products…</Text></View> :
      <ScrollView horizontal style={s.tableViewport} contentContainerStyle={{ flexGrow: 1 }} keyboardShouldPersistTaps="handled">
        <View style={{ width: 200 + activeColumns.length * 166, flex: 1, minHeight: 0 }}>
          <FlatList data={rows} keyExtractor={row => row.key} style={s.tableViewport}
            keyboardShouldPersistTaps="handled" stickyHeaderIndices={[0]}
            ListHeaderComponent={<View style={[s.tableRow, s.tableHeader]}><Text style={[s.cell, s.labelCell, { width: 200 }]}>Record</Text>
              {activeColumns.map(column => <Text key={column.key} style={[s.cell, s.labelCell]}>{column.label}</Text>)}</View>}
            ListEmptyComponent={<Text style={s.guidance}>No products found.</Text>}
            renderItem={({ item: row }) => <View style={[s.tableRow, row.parent && s.parent, rowChanged(row) && s.changed, !!row.error && s.invalid]}>
              <View style={[s.cell, s.recordCell]}><Text style={s.recordName} numberOfLines={2}>{row.title}</Text>
                <Text style={s.muted}>{row.variantId ? 'Variant' : row.parent ? 'Shared product details' : 'Product'}</Text>
                {rowChanged(row) && <Text style={s.muted}>Unsaved</Text>}
                {!!row.error && <><Text accessibilityRole="alert" style={s.rowError}>{row.error}</Text>
                  <Button label="Reload row" disabled={saving} onPress={() => {
                    setRows(current => current.filter(value => value.key !== row.key));
                    void load(page, query, true);
                  }} /></>}
                <Button label="Details" disabled={saving || dirty.length > 0} onPress={() => router.push(
                  (row.variantId ? `/products/${row.productId}/variants/${row.variantId}` : `/products/${row.productId}`) as Href)} />
              </View>
              {activeColumns.map(column => {
                const editable = cellEditable(row, column.key, permissions) && !saving;
                const reference = column.key === 'category' || column.key === 'supplier_id' || !!column.options;
                const value = row.values[column.key] ?? '';
                return <View key={column.key} style={[s.cell, !editable && s.readonly]}>
                  {reference ? <Pressable accessibilityRole="button" disabled={!editable}
                    accessibilityLabel={`${column.label} for ${row.title}`} style={s.select}
                    onPress={() => { setPicker({ row: row.key, column }); setPickerSearch(''); }}>
                    <Text style={s.cellText}>{choices(column).find(option => option.value === value)?.label ?? value}</Text>
                  </Pressable> : <TextInput accessibilityLabel={`${column.label} for ${row.title}`}
                    value={value} editable={editable} onChangeText={text => editCell(row.key, column, text)}
                    multiline={!column.numeric} keyboardType={column.numeric ? 'decimal-pad' : 'default'}
                    style={s.cellInput} placeholder={column.key.endsWith('_price') && !row.parent ? 'Price at checkout' : ''} />}
                </View>;
              })}
            </View>} />
        </View>
      </ScrollView>}
    <View style={s.footer}>
      <Button label="Previous" disabled={saving || loading || page <= 1} onPress={() => navigate(() => void load(page - 1, query))} />
      <Text style={s.muted}>Page {page}</Text>
      <Button label="Next" disabled={saving || loading || !nextPage} onPress={() => navigate(() => void load(nextPage!, query))} />
      <Button primary label={saving ? progress || 'Saving…' : `Save changes (${dirty.length})`} disabled={saving || loading || !dirty.length} onPress={() => void save()} />
    </View>
    <Modal transparent visible={showColumns} animationType="slide" onRequestClose={() => setShowColumns(false)}>
      <View style={s.backdrop}><View style={s.modal}><Text style={s.title}>Columns</Text>
        <ScrollView style={{ minHeight: 0, flexShrink: 1 }}>
          {availableColumns.map(column => <Pressable key={column.key} accessibilityRole="checkbox"
            accessibilityState={{ checked: shown.includes(column.key) }} style={s.choice}
            onPress={() => setShown(current => current.includes(column.key) ? current.filter(key => key !== column.key) : [...current, column.key])}>
            <Text>{shown.includes(column.key) ? '✓ ' : '□ '}{column.label}</Text>
          </Pressable>)}
          <TextInput accessibilityLabel="New attribute column name" style={s.search} value={attributeName} onChangeText={setAttributeName} placeholder="New product attribute" />
          <Button label="Add attribute column" onPress={addAttributeColumn} />
          <Text style={s.muted}>New columns add product details. Existing variant options can be edited in their own columns.</Text>
        </ScrollView><Button primary label="Done" onPress={() => setShowColumns(false)} />
      </View></View>
    </Modal>
    <Modal transparent visible={!!picker} animationType="slide" onRequestClose={() => setPicker(null)}>
      <View style={s.backdrop}><View style={s.modal}><Text style={s.title}>{picker?.column.label}</Text>
        <TextInput accessibilityLabel="Search choices" style={s.search} value={pickerSearch} onChangeText={setPickerSearch} placeholder="Search" />
        <ScrollView style={{ minHeight: 0, flexShrink: 1 }}>{picker && choices(picker.column)
          .filter(option => option.label.toLocaleLowerCase().includes(pickerSearch.toLocaleLowerCase())).map(option =>
            <Pressable key={option.value} accessibilityRole="button" style={s.choice}
              onPress={() => { editCell(picker.row, picker.column, option.value); setPicker(null); }}>
              <Text>{option.label}</Text>
            </Pressable>)}</ScrollView><Button label="Cancel" onPress={() => setPicker(null)} />
      </View></View>
    </Modal>
    <Modal transparent visible={!!discard} animationType="fade" onRequestClose={() => setDiscard(null)}>
      <View style={s.backdrop}><View style={s.modal}><Text style={s.title}>Unsaved changes</Text>
        <Text>Save your changes first, or discard them to continue.</Text>
        <Button primary label="Keep editing" onPress={() => setDiscard(null)} />
        <Button label="Discard changes" onPress={() => { const action = discard; setDiscard(null); action?.(); }} />
      </View></View>
    </Modal>
  </SafeAreaView>;
}

const s = StyleSheet.create({
  safe: { flex: 1, minHeight: 0, overflow: 'hidden', backgroundColor: palette.background },
  header: { flexShrink: 0, flexDirection: 'row', alignItems: 'center', gap: spacing.sm, padding: spacing.md },
  title: { fontSize: 20, fontWeight: '700', color: palette.ink },
  toolbar: { flexDirection: 'row', gap: spacing.sm, paddingHorizontal: spacing.md, flexShrink: 0 },
  search: { minHeight: 46, minWidth: 0, paddingHorizontal: spacing.md, borderWidth: 1, borderColor: palette.border, borderRadius: radius.sm, color: palette.ink, backgroundColor: palette.surface },
  guidance: { fontSize: 13, color: palette.secondary, padding: spacing.md },
  tableViewport: { flex: 1, minHeight: 0, overflow: 'hidden' },
  tableRow: { flexDirection: 'row', borderBottomWidth: 1, borderColor: palette.border, backgroundColor: palette.surface },
  tableHeader: { backgroundColor: palette.primarySoft },
  cell: { width: 166, borderRightWidth: 1, borderColor: palette.border, justifyContent: 'center' },
  labelCell: { padding: spacing.md, fontWeight: '700', color: palette.ink, minHeight: 50 },
  recordCell: { width: 200, padding: spacing.sm, gap: spacing.xs },
  recordName: { fontWeight: '700', color: palette.ink, fontSize: 13 },
  muted: { fontSize: 12, color: palette.secondary },
  cellInput: { flex: 1, minHeight: 52, maxHeight: 120, color: palette.ink, padding: spacing.sm, fontSize: 14, fontFamily: appFontFamily },
  cellText: { fontSize: 14, color: palette.ink },
  select: { flex: 1, minHeight: 52, padding: spacing.sm, justifyContent: 'center' },
  readonly: { backgroundColor: '#F1F3F3' }, parent: { backgroundColor: palette.primarySoft },
  changed: { borderLeftWidth: 3, borderLeftColor: palette.primary },
  invalid: { borderLeftWidth: 3, borderLeftColor: palette.rose },
  footer: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.sm, padding: spacing.md, borderTopWidth: 1, borderColor: palette.border, flexShrink: 0 },
  button: { minHeight: 44, paddingHorizontal: spacing.md, paddingVertical: spacing.sm, borderWidth: 1, borderColor: palette.border, borderRadius: radius.sm, justifyContent: 'center', alignItems: 'center', backgroundColor: palette.surface },
  buttonText: { color: palette.primaryDeep, fontWeight: '700', fontSize: 13 },
  primary: { backgroundColor: palette.primary, borderColor: palette.primary }, primaryText: { color: palette.surface },
  disabled: { opacity: 0.45 }, error: { color: palette.rose, padding: spacing.md },
  rowError: { color: palette.rose, fontSize: 12 },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: spacing.md },
  backdrop: { flex: 1, padding: spacing.lg, alignItems: 'center', justifyContent: 'center', backgroundColor: '#00000066' },
  modal: { width: '100%', maxWidth: 520, maxHeight: '85%', padding: spacing.lg, gap: spacing.md, backgroundColor: palette.surface, borderRadius: radius.md },
  choice: { minHeight: 48, paddingVertical: spacing.md, borderBottomWidth: 1, borderColor: palette.border },
});
