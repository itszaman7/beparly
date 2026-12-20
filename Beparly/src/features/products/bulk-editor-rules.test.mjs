import assert from 'node:assert/strict';
import { test } from 'node:test';
import { applyPastedCells, cellEditable, rowChanged, rowPatch } from './bulk-editor-rules.ts';

const permissions = { products: true, variants: true, prices: true, costs: true, archive: true, suppliers: true };
const row = () => ({
  key: 'product', productId: 'product', parent: false, title: 'Example',
  version: '2026-12-20T10:00:00Z',
  original: { name: 'Example', retail_price: '100.10', category: '', 'attribute:Material': 'Cotton' },
  values: { name: 'Example', retail_price: '100.10', category: '', 'attribute:Material': 'Cotton' },
});

test('bulk patches preserve decimal text, clear optional prices and keep a record version', () => {
  const product = row();
  assert.equal(rowChanged(product), false);
  product.values.retail_price = '';
  product.values.wholesale_price = '9007199254.91';
  assert.deepEqual(rowPatch(product), {
    retail_price: null, wholesale_price: '9007199254.91', expected_updated_at: product.version,
  });
});

test('editing one attribute preserves the other values on a variant', () => {
  const variant = { ...row(), variantId: 'variant' };
  variant.values['attribute:Material'] = 'Linen';
  variant.values['attribute:Storage'] = variant.original['attribute:Storage'] = '128 GB';
  assert.deepEqual(rowPatch(variant), {
    selections: { Material: 'Linen', Storage: '128 GB' }, expected_updated_at: variant.version,
  });
  assert.equal(cellEditable(variant, 'attribute:Unknown', permissions), false);
  assert.equal(cellEditable(variant, 'category', permissions), false);
});

test('shared rows and permissions keep unsupported cells read only', () => {
  assert.equal(cellEditable({ ...row(), parent: true }, 'retail_price', permissions), false);
  assert.equal(cellEditable({ ...row(), parent: true }, 'name', permissions), true);
  assert.equal(cellEditable(row(), 'purchase_price', { ...permissions, costs: false }), false);
  assert.equal(cellEditable(row(), 'is_active', { ...permissions, archive: false }), false);
});

test('spreadsheet paste resolves named choices and skips protected cells', () => {
  const columns = [{ key: 'name', label: 'Name' }, { key: 'retail_price', label: 'Selling price' },
    { key: 'category', label: 'Category', options: [{ value: 'category-id', label: 'Electronics' }] }];
  const pasted = applyPastedCells(row(), columns, 0, 'New name\t25.25\tElectronics', { ...permissions, prices: false });
  assert.equal(pasted.values.name, 'New name');
  assert.equal(pasted.values.retail_price, '100.10');
  assert.equal(pasted.values.category, 'category-id');
  assert.equal(row().values.name, 'Example');
});
