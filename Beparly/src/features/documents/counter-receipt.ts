const printerUrl = 'http://127.0.0.1:17341/receipt';

type PrintResult = { status: 'sent' | 'unknown' } | { status: 'unavailable'; message: string };
type ReceiptPaper = '58mm' | '80mm';

const printerMessages = new Map([
  ['no_default', 'No physical printer was detected. Install the printer in Windows and set it as your default printer.'],
  ['configured_missing', 'The printer configured in the Windows helper could not be found. Check Windows Printers & scanners.'],
  ['offline', 'Windows reports that the printer needs attention. Check its connection, paper, and print queue.'],
  ['busy', 'The Windows helper is already sending another receipt. Try again shortly.'],
  ['pdf_engine_missing', 'The Windows helper could not find SumatraPDF. Check its configuration.'],
  ['pdf_engine_failed', 'The Windows helper could not start SumatraPDF. Check its configuration.'],
  ['detection_failed', 'The Windows helper could not check printer status. Check the Windows print service.'],
]);

function unavailable(message: string): PrintResult {
  return { status: 'unavailable', message };
}

export async function printCounterReceipt(documentUrl: (paper: ReceiptPaper) => string, token: string): Promise<PrintResult> {
  let pdf: Blob;
  let paper: ReceiptPaper;
  try {
    const status = await fetch(printerUrl, {
      signal: AbortSignal.timeout(5000),
      redirect: 'error',
      cache: 'no-store',
    });
    const printer = await status.json();
    if (!status.ok || printer.status !== 'ready' || (printer.paper !== '58mm' && printer.paper !== '80mm')) {
      return unavailable(printerMessages.get(printer.reason) ?? 'The Windows helper did not report a ready receipt printer. Check the printer and helper settings.');
    }
    paper = printer.paper;
  } catch {
    return unavailable('Could not reach the Windows printer helper. Start it for this site and allow local network access in your browser if prompted.');
  }

  try {
    const response = await fetch(documentUrl(paper), {
      headers: { Authorization: `Bearer ${token}` },
      signal: AbortSignal.timeout(15000),
    });
    if (!response.ok) return unavailable(`Could not download the receipt (HTTP ${response.status}).`);
    pdf = await response.blob();
  } catch {
    return unavailable('Could not download the receipt. Check your connection and try again.');
  }

  try {
    const result = await fetch(`${printerUrl}/${paper}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/pdf' },
      body: pdf,
      signal: AbortSignal.timeout(30000),
      redirect: 'error',
    });
    const { status, reason } = await result.json();
    if (result.ok && status === 'sent') return { status: 'sent' };
    if (status === 'unavailable') return unavailable(printerMessages.get(reason) ?? 'The Windows helper rejected this receipt before submitting it to the printer.');
  } catch {
    // The printer might have received the job before the browser lost the response.
  }
  return { status: 'unknown' };
}
