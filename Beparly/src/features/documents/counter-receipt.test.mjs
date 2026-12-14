import assert from 'node:assert/strict';
import test from 'node:test';
import { printCounterReceipt } from './counter-receipt.ts';

const printerUrl = 'http://127.0.0.1:17341/receipt';
const documentUrl = (paper) => `https://api.example.test/receipt?paper=${paper}&output=print`;

test('prints the PDF at the configured width without passing API credentials to the printer', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async (url, options) => {
    if (url === printerUrl) return Response.json({ status: 'ready', paper: '58mm' });
    if (url === documentUrl('58mm')) {
      assert.equal(options.headers.Authorization, 'Bearer shop-token');
      return new Response('%PDF-example', { headers: { 'Content-Type': 'application/pdf' } });
    }
    assert.equal(url, `${printerUrl}/58mm`);
    assert.equal(options.method, 'POST');
    assert.deepEqual(options.headers, { 'Content-Type': 'application/pdf' });
    assert.equal(await options.body.text(), '%PDF-example');
    return Response.json({ status: 'sent' });
  });
  assert.deepEqual(await printCounterReceipt(documentUrl, 'shop-token'), { status: 'sent' });
  assert.equal(fetch.mock.callCount(), 3);
});

test('an unavailable printer selects the PDF fallback before submitting a job', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => { throw new TypeError('Offline'); });
  const result = await printCounterReceipt(documentUrl, 'shop-token');
  assert.equal(result.status, 'unavailable');
  assert.match(result.message, /Windows printer helper/);
  assert.equal(fetch.mock.callCount(), 1);
});

test('a rejected receipt download cannot reach the printer', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async (url) => url === printerUrl
    ? Response.json({ status: 'ready', paper: '80mm' })
    : new Response(null, { status: 403 }));
  const result = await printCounterReceipt(documentUrl, 'shop-token');
  assert.equal(result.status, 'unavailable');
  assert.match(result.message, /HTTP 403/);
  assert.equal(fetch.mock.callCount(), 2);
});

test('a lost acknowledgement is reported as unknown and the job is sent only once', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async (url) => {
    if (url === printerUrl) return Response.json({ status: 'ready', paper: '80mm' });
    if (url === documentUrl('80mm')) return new Response('%PDF-example');
    throw new TypeError('Response lost');
  });
  assert.deepEqual(await printCounterReceipt(documentUrl, 'shop-token'), { status: 'unknown' });
  assert.equal(fetch.mock.callCount(), 3);
});

test('shows why Windows did not detect a ready printer before downloading the receipt', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ status: 'unavailable', reason: 'no_default' }, { status: 503 }));
  const result = await printCounterReceipt(documentUrl, 'shop-token');
  assert.equal(result.status, 'unavailable');
  assert.match(result.message, /set it as your default printer/);
  assert.equal(fetch.mock.callCount(), 1);
});
