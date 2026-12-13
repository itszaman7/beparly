const printerUrl = 'http://127.0.0.1:17341/receipt';

type PrintResult = 'sent' | 'unavailable' | 'unknown';
type ReceiptPaper = '58mm' | '80mm';

export async function printCounterReceipt(documentUrl: (paper: ReceiptPaper) => string, token: string): Promise<PrintResult> {
  let pdf: Blob;
  let paper: ReceiptPaper;
  try {
    const status = await fetch(printerUrl, {
      signal: AbortSignal.timeout(5000),
      redirect: 'error',
      cache: 'no-store',
    });
    if (!status.ok) return 'unavailable';
    const printer = await status.json();
    if (printer.status !== 'ready' || (printer.paper !== '58mm' && printer.paper !== '80mm')) return 'unavailable';
    paper = printer.paper;

    const response = await fetch(documentUrl(paper), {
      headers: { Authorization: `Bearer ${token}` },
      signal: AbortSignal.timeout(15000),
    });
    if (!response.ok) return 'unavailable';
    pdf = await response.blob();
  } catch {
    return 'unavailable';
  }

  try {
    const result = await fetch(`${printerUrl}/${paper}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/pdf' },
      body: pdf,
      signal: AbortSignal.timeout(30000),
      redirect: 'error',
    });
    const { status } = await result.json();
    if (result.ok && status === 'sent') return 'sent';
    if (status === 'unavailable') return 'unavailable';
  } catch {
    // The printer might have received the job before the browser lost the response.
  }
  return 'unknown';
}
