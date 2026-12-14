import { useEffect, useRef, useState } from 'react';
import type { CSSProperties } from 'react';
import type { PDFDocumentProxy } from 'pdfjs-dist';

const control: CSSProperties = {
  minHeight: 40, padding: '0 12px', border: 0, borderRadius: 8,
  backgroundColor: '#DDF3EF', color: '#006D64', fontWeight: 700,
};

export default function PdfPreview({ source }: { source: string }) {
  const scrolling = useRef<HTMLDivElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [page, setPage] = useState(1);
  const [width, setWidth] = useState(0);
  const [zoomed, setZoomed] = useState(false);
  const [error, setError] = useState(false);
  const previewWidth = width * (zoomed ? 1.5 : 1);

  useEffect(() => {
    const container = viewport.current;
    if (!container) return;
    const resize = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    resize.observe(container);
    return () => resize.disconnect();
  }, []);

  useEffect(() => {
    let active = true;
    let destroy: (() => void) | undefined;
    void (async () => {
      try {
        const renderer = await import('pdfjs-dist');
        // The bundled PDF.js worker registers a same-origin fallback for Metro's web bundle.
        await import('pdfjs-dist/build/pdf.worker.min.mjs');
        if (!active) return;
        const task = renderer.getDocument({ url: source });
        destroy = () => { void task.destroy().catch(() => {}); };
        const document = await task.promise;
        if (active) setPdf(document);
      } catch {
        if (active) setError(true);
      }
    })();
    return () => { active = false; destroy?.(); };
  }, [source]);

  useEffect(() => {
    const element = canvas.current;
    if (!pdf || !element || !previewWidth) return;
    let active = true;
    let cancel: (() => void) | undefined;
    const pixels = Math.min(window.devicePixelRatio || 1, 2);
    void (async () => {
      try {
        const sheet = await pdf.getPage(page);
        if (!active) return;
        const cssScale = previewWidth / sheet.getViewport({ scale: 1 }).width;
        const view = sheet.getViewport({ scale: cssScale * pixels });
        const buffer = document.createElement('canvas');
        buffer.width = Math.ceil(view.width);
        buffer.height = Math.ceil(view.height);
        const rendering = sheet.render({ canvas: buffer, viewport: view });
        cancel = () => rendering.cancel();
        await rendering.promise;
        if (!active) return;
        element.width = buffer.width;
        element.height = buffer.height;
        element.getContext('2d')?.drawImage(buffer, 0, 0);
      } catch {
        if (active) setError(true);
      }
    })();
    return () => { active = false; cancel?.(); };
  }, [pdf, page, previewWidth]);

  function changePage(next: number) {
    scrolling.current?.scrollTo(0, 0);
    setPage(next);
  }

  return <div style={{ display: 'flex', flexDirection: 'column', width: '100%', minWidth: 0, height: '100%', minHeight: 0, backgroundColor: '#E5ECE9' }}>
    {pdf && !error ? <div style={{ display: 'flex', justifyContent: 'center', gap: 8, flexWrap: 'wrap', alignItems: 'center', padding: 8 }}>
      {pdf.numPages > 1 ? <>
        <button type="button" style={{ ...control, opacity: page === 1 ? 0.5 : 1 }} disabled={page === 1} onClick={() => changePage(page - 1)}>Previous</button>
        <span aria-live="polite">Page {page} of {pdf.numPages}</span>
        <button type="button" style={{ ...control, opacity: page === pdf.numPages ? 0.5 : 1 }} disabled={page === pdf.numPages} onClick={() => changePage(page + 1)}>Next</button>
      </> : null}
      <button type="button" style={control} onClick={() => setZoomed(!zoomed)}>{zoomed ? 'Fit width' : 'Zoom in'}</button>
    </div> : null}
    <div ref={scrolling} style={{ flex: 1, overflow: 'auto', minHeight: 0, minWidth: 0, contain: 'inline-size' }}>
      <div ref={viewport} style={{ width: '100%', maxWidth: 780, margin: '0 auto' }}>
        {error ? <p role="alert" style={{ padding: 12 }}>The preview could not load. Open the PDF in a new tab.</p>
          : !pdf ? <p style={{ padding: 12 }}>Loading preview…</p> : null}
        <canvas ref={canvas} role="img" aria-label={`PDF page ${page}`} style={{
          display: pdf && !error ? 'block' : 'none', width: zoomed ? previewWidth : '100%', height: 'auto', backgroundColor: 'white',
        }} />
      </div>
    </div>
  </div>;
}
