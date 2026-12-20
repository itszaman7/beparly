export type BulkPermissions = { products: boolean; variants: boolean; prices: boolean; costs: boolean; archive: boolean; suppliers: boolean };
export type BulkValues = Record<string, string>;
export type BulkRow = {
  key: string; productId: string; variantId?: string; parent: boolean; title: string;
  version: string; original: BulkValues; values: BulkValues; commandId?: string; error?: string;
};
export type BulkColumn = { key: string; label: string; numeric?: boolean; options?: { value: string; label: string }[] };

export function rowChanged(row: BulkRow) {
  return Object.keys({ ...row.original, ...row.values }).some(key => (row.original[key] ?? '') !== (row.values[key] ?? ''));
}

export function cellEditable(row: BulkRow, key: string, permissions: BulkPermissions) {
  if (key === 'stock_quantity') return false;
  if (!(row.variantId ? permissions.variants : permissions.products)) return false;
  if (key === 'is_active') return permissions.archive;
  if (key === 'supplier_id') return !row.variantId && permissions.suppliers;
  if (['name', 'description', 'category'].includes(key)) return !row.variantId;
  if (key.startsWith('attribute:')) return row.variantId || row.parent ? key in row.original : true;
  if (row.parent) return false;
  if (key === 'purchase_price') return permissions.prices && permissions.costs;
  if (key.endsWith('_price')) return permissions.prices;
  return true;
}

export function rowPatch(row: BulkRow): Record<string, unknown> {
  const patch: Record<string, unknown> = {};
  const attributes = Object.fromEntries(Object.entries(row.values).filter(([key]) => key.startsWith('attribute:'))
    .map(([key, value]) => [key.slice(10), value.trim()]).filter(([, value]) => row.variantId || value));
  let changedAttributes = false;
  for (const [key, value] of Object.entries(row.values)) {
    if ((row.original[key] ?? '') === value) continue;
    if (key.startsWith('attribute:')) { changedAttributes = true; continue; }
    patch[key] = key === 'is_active' ? value === 'true'
      : key.endsWith('_price') || key === 'category' || key === 'supplier_id' ? value.trim() || null : value.trim();
  }
  if (changedAttributes) patch[row.variantId ? 'selections' : 'specifications'] = attributes;
  patch.expected_updated_at = row.version;
  return patch;
}

export function applyPastedCells(row: BulkRow, columns: BulkColumn[], start: number, text: string, permissions: BulkPermissions): BulkRow {
  const cells = text.replace(/\r?\n$/, '').split('\t');
  const values = { ...row.values };
  cells.forEach((value, offset) => {
    const column = columns[start + offset];
    if (!column || !cellEditable(row, column.key, permissions)) return;
    const matches = column.options?.filter(option => option.value === value || option.label.toLocaleLowerCase() === value.toLocaleLowerCase());
    values[column.key] = matches?.length === 1 ? matches[0].value : value;
  });
  return { ...row, values, error: undefined };
}
