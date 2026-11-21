import { useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';
import type { EvidenceSource } from '../types';

export default function PdfCitationViewer({ source, question = '', claim = '' }: { source: EvidenceSource; question?: string; claim?: string }) {
  const [result, setResult] = useState<{ key: string; url: string; page: number; top: number; notice: string | null } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const key = JSON.stringify([source.document_id, source.chunk_id, source.text, source.page_start, question, claim]);
  const rawUrl = `http://localhost:8000/api/v1/documents/${encodeURIComponent(source.document_id)}/file`;

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl: string | undefined;
    const load = async () => {
      try {
        const endpoint = `http://localhost:8000/api/v1/documents/${encodeURIComponent(source.document_id)}/highlight`;
        let response = await fetch(endpoint, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ chunk_id: source.chunk_id, text: source.text,
            page_start: source.page_start, page_end: source.page_end, question, claim }),
          signal: controller.signal,
        });
        if (response.status === 405) {
          response = await fetch(`${endpoint}?${new URLSearchParams({ chunk_id: source.chunk_id })}`, { signal: controller.signal });
        }
        if (!response.ok) {
          const error = await response.json().catch(() => null);
          const detail = typeof error?.detail === 'string' ? error.detail : `Highlight request failed (${response.status})`;
          throw new Error(detail);
        }
        if (!response.headers.get('content-type')?.includes('application/pdf')) {
          throw new Error('Highlight server did not return a PDF');
        }
        const blob = await response.blob();
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        const matched = Number(response.headers.get('X-Highlight-Matches')) > 0;
        setResult({
          key, url: objectUrl,
          page: Number(response.headers.get('X-Highlight-Page')) || source.page_start || 1,
          top: Number(response.headers.get('X-Highlight-Top')) || 0,
          notice: matched ? null : 'The cited passage could not be matched to selectable PDF text. Showing the original page.',
        });
      } catch (error) {
        if (!controller.signal.aborted) {
          setResult({ key, url: rawUrl, page: source.page_start || 1, top: 0,
            notice: `${error instanceof Error ? error.message : 'Could not connect to the highlight server'}. Showing the original PDF.` });
        }
      }
    };
    void load();
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [key, rawUrl, source.document_id, source.chunk_id, source.text, source.page_start, source.page_end, question, claim, attempt]);

  if (!result || result.key !== key) {
    return <div className="h-full flex items-center justify-center gap-2 text-sm text-slate-500">
      <Loader2 size={20} className="animate-spin" /> Highlighting cited passage...
    </div>;
  }

  return <div className="h-full flex flex-col">
    {result.notice && <div role="status" className="shrink-0 px-4 py-2 text-xs bg-amber-50 text-amber-800">
      {result.notice}
      <button type="button" className="ml-2 underline font-medium" onClick={() => { setResult(null); setAttempt(value => value + 1); }}>Retry highlights</button>
    </div>}
    <iframe
      key={`${key}:${result.url}`}
      src={`${result.url}#page=${result.page}&view=FitH,${result.top}&toolbar=0&navpanes=0`}
      title={`${source.document_name || 'PDF'} — ${source.source_id} highlighted passage`}
      className="block w-full flex-1 min-h-0 border-0 bg-white"
      style={{ colorScheme: 'light' }}
    />
  </div>;
}
