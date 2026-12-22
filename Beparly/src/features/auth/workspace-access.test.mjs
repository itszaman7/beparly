import assert from 'node:assert/strict';
import test from 'node:test';
import { workspaceAccess } from './workspace-access.ts';
import { starterRoles } from './team-permissions.ts';

const employee = (...permissions) => workspaceAccess({
  role: 'employee', uses_legacy_access: false, can_manage_purchases: true, permissions,
});

test('accountants can reach Money and reports without purchase or sales access', () => {
  const access = employee(...starterRoles.find(([name]) => name === 'Accountant')[1]);
  assert.ok(access.money && access.reports);
  assert.ok(!access.sales && !access.checkout && !access.purchases && !access.team);
});

test('each Money permission opens the workspace independently', () => {
  for (const action of ['balances', 'ledger', 'history', 'in', 'out', 'expense', 'transfer',
    'manage_accounts', 'manage_categories', 'reverse']) {
    const access = employee('money.' + action);
    assert.ok(access.money, action);
    assert.equal(access.has('money.balances'), action === 'balances');
    assert.equal(access.has('money.out'), action === 'out');
  }
});

test('supplier, purchase, and payment grants work independently of the broad purchase flag', () => {
  const supplier = employee('purchases.suppliers_view');
  assert.ok(supplier.suppliers);
  assert.ok(!supplier.paySupplier && !supplier.editSupplier && !supplier.draftPurchase && !supplier.purchases);
  const purchaser = employee('purchases.view', 'purchases.draft');
  assert.ok(purchaser.purchases && purchaser.draftPurchase && !purchaser.suppliers);
});

test('individual grants expose their own areas without unrelated actions', () => {
  const viewer = employee('sales.view_own', 'stock.view', 'catalog.view', 'dues.supplier_view', 'media.view');
  assert.ok(viewer.sales && viewer.stock && viewer.products && viewer.reports && viewer.media);
  assert.ok(!viewer.checkout && !viewer.stockAction('movements') && !viewer.createProduct && !viewer.editProduct);
  assert.ok(!viewer.money && !viewer.has('media.upload') && !viewer.has('settings.business'));
  assert.ok(employee('team.assign').team);
  assert.ok(employee('money.expense').money);
  assert.ok(!employee().money && !employee().reports);
});

test('owner and legacy employees retain their respective access', () => {
  const owner = workspaceAccess({ role: 'owner', uses_legacy_access: false });
  assert.ok(owner.money && owner.reports && owner.checkout && owner.stock && owner.team && owner.imports);
  const legacy = workspaceAccess({ role: 'employee', uses_legacy_access: true, can_manage_purchases: true });
  assert.ok(legacy.purchases && legacy.suppliers && legacy.products && legacy.sales);
  assert.ok(!legacy.money && !legacy.has('settings.business'));
});
