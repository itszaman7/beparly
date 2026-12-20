import assert from 'node:assert/strict';
import { test } from 'node:test';
import { canonicalPayload, isUnresolved } from './checkout-command.ts';
import { checkoutAccounts } from './checkout-accounts.ts';
import { parseServiceAmount, serviceMoney, serviceTotals } from './service-charges.ts';

test('service checkout totals keep exact cents and round percentage discounts like Django', () => {
  const itemized = serviceTotals(['1800.00', '600.00', '0'], '200', 'amount');
  assert.equal(serviceMoney(itemized.total), '2200.00');
  assert.equal(serviceMoney(serviceTotals(['10.03'], '50.00', 'percent').total), '5.01');
  assert.equal(serviceTotals(['10'], '100', 'percent').validDiscount, false);
  assert.equal(parseServiceAmount('12.345'), null);
});

test('checkout shows only the selected shop cash and preserves an explicit wallet choice', () => {
  const accounts = [
    { id: 'main-cash', kind: 'cash', shop_id: 1, is_active: true, is_default: true },
    { id: 'general-cash', kind: 'cash', is_active: true },
    { id: 'branch-cash', kind: 'cash', shop_id: 2, is_active: true },
    { id: 'wallet', kind: 'wallet', is_active: true },
    { id: 'closed-bank', kind: 'bank', is_active: false },
  ];
  const branch = checkoutAccounts(accounts, 2, 'main-cash');
  assert.deepEqual(branch.available.map(({ id }) => id), ['branch-cash', 'wallet']);
  assert.equal(branch.selected.id, 'branch-cash');
  assert.equal(checkoutAccounts(accounts, 2, 'wallet').selected.id, 'wallet');
  assert.equal(checkoutAccounts(accounts, 1, 'branch-cash').selected.id, 'main-cash');
  assert.equal(checkoutAccounts(accounts, 3).selected, undefined);
});

test('checkout fingerprint is stable across key order and changes with financial payload', () => {
  const first = { location_id: 2, lines: [{ product_id: 'p1', quantity: '2', unit_id: 'carton' }], paid: '20.00' };
  const reordered = { paid: '20.00', lines: [{ unit_id: 'carton', quantity: '2', product_id: 'p1' }], location_id: 2 };
  assert.equal(canonicalPayload(first), canonicalPayload(reordered));
  assert.notEqual(canonicalPayload(first), canonicalPayload({ ...first, lines: [{ ...first.lines[0], quantity: '3' }] }));
  assert.notEqual(canonicalPayload(first), canonicalPayload({ ...first, paid: '19.00' }));
  const enteredPrice = { ...first, lines: [{ ...first.lines[0], unit_price: '12.50' }] };
  assert.notEqual(canonicalPayload(first), canonicalPayload(enteredPrice));
  assert.notEqual(canonicalPayload(enteredPrice), canonicalPayload({
    ...enteredPrice, lines: [{ ...enteredPrice.lines[0], unit_price: '13.00' }],
  }));
});

test('only confirmed or rejected checkout permits a new local command', () => {
  for (const state of ['prepared', 'sending', 'awaiting_confirmation', 'needs_review']) {
    assert.equal(isUnresolved({ state }), true);
  }
  for (const state of ['confirmed', 'rejected']) assert.equal(isUnresolved({ state }), false);
});
