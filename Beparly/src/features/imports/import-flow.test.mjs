import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { test } from 'node:test';

const ts = createRequire(import.meta.url)('typescript');
function load(name) {
  const source = readFileSync(new URL(name, import.meta.url), 'utf8');
  const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
  const exports = {};
  new Function('exports', compiled)(exports);
  return exports;
}
const { importFileError, importProgress } = load('./import-rules.ts');
const { processImportBatches } = load('./process-import.ts');
const session = (status, created, ready = 0) => ({ id: 'stable-session', status, totals: { created, ready, confirmation: 0, role_added: 0, rejected: 2 } });

test('rejects unsupported, empty and oversized files before upload', () => {
  assert.ok(importFileError('products.pdf', 100));
  assert.ok(importFileError('products.csv', 0));
  assert.ok(importFileError('products.xlsx', 5 * 1024 * 1024 + 1));
  assert.equal(importFileError('PRODUCTS.XLSX', 5 * 1024 * 1024), '');
  assert.equal(importFileError('products.csv'), '');
});

test('progress includes rejected rows and role additions without counting pending rows as complete', () => {
  assert.deepEqual(importProgress({ totals: { created: 50, ready: 40, confirmation: 5, role_added: 3, rejected: 2 } }), { total: 100, finished: 55, percent: 55 });
});

test('a paused import saves the latest batch and resumes with identical approvals', async () => {
  const approvals = ['contact-1'];
  const updates = [];
  const paused = await processImportBatches(session('review', 0, 60), approvals, {
    process: async approved => { assert.deepEqual(approved, approvals); return session('importing', 50, 10); },
    onProgress: value => updates.push(value), isActive: () => true, shouldPause: () => true,
  });
  assert.equal(paused.totals.created, 50);
  assert.equal(updates.length, 1);
  const finished = await processImportBatches(paused, approvals, {
    process: async approved => { assert.deepEqual(approved, approvals); return session('completed', 60); },
    onProgress: value => updates.push(value), isActive: () => true, shouldPause: () => false,
  });
  assert.equal(finished.status, 'completed');
  assert.equal(updates.length, 2);
});

test('network failure preserves the last acknowledged progress for retry', async () => {
  const updates = [];
  let calls = 0;
  await assert.rejects(processImportBatches(session('review', 0, 60), [], {
    process: async () => { if (++calls === 2) throw new Error('Connection lost'); return session('importing', 50, 10); },
    onProgress: value => updates.push(value), isActive: () => true, shouldPause: () => false,
  }), /Connection lost/);
  assert.equal(updates.length, 1);
  assert.equal(updates[0].totals.created, 50);
});

test('a business switch or unmount prevents stale results from updating the screen', async () => {
  let active = true;
  const updates = [];
  const result = await processImportBatches(session('review', 0, 1), [], {
    process: async () => { active = false; return session('completed', 1); },
    onProgress: value => updates.push(value), isActive: () => active, shouldPause: () => false,
  });
  assert.equal(result, null);
  assert.equal(updates.length, 0);
});
