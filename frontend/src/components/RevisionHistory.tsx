import { useEffect, useState } from 'react';
import { Download, GitCompareArrows, Loader2, X } from 'lucide-react';
import type { DocumentRevision } from '../types';

export default function RevisionHistory({ documentId, onClose }: { documentId: string; onClose: () => void }) {
  const [history, setHistory] = useState<DocumentRevision[]>([]);
  const [diff, setDiff] = useState<{ diff: string[]; added_chunks: number; removed_chunks: number } | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    fetch(`http://localhost:8000/api/v1/documents/${documentId}/revisions`, { signal: controller.signal })
      .then(async response => { if (!response.ok) throw new Error('Could not load revision history'); return response.json(); })
      .then(data => setHistory(data.revisions)).catch(cause => { if (!controller.signal.aborted) setError(cause.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [documentId]);
  const compare = async (previousId: string) => {
    setLoading(true); setError('');
    try {
      const response = await fetch(`http://localhost:8000/api/v1/documents/${documentId}/diff?other_document_id=${encodeURIComponent(previousId)}`);
      if (!response.ok) throw new Error('Could not compare these versions');
      setDiff(await response.json());
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Comparison failed'); }
    finally { setLoading(false); }
  };
  return <div className="fixed inset-0 z-[70] bg-black/65 flex items-center justify-center p-5" role="dialog" aria-modal="true" aria-label="Document version history">
    <div className="w-full max-w-3xl max-h-[85vh] rounded-2xl bg-white text-slate-900 shadow-2xl flex flex-col overflow-hidden">
      <div className="flex items-center justify-between border-b p-4"><h2 className="font-semibold">Document history</h2><button type="button" aria-label="Close version history" onClick={onClose}><X size={18} /></button></div>
      <div className="overflow-y-auto p-4 space-y-3">
        <p className="text-xs text-slate-500">Previous originals are retained. New versions become searchable only after successful indexing.</p>
        {history.map(version => <div key={version.document_id} className="rounded-xl border p-3 flex items-center justify-between gap-3">
          <div className="min-w-0"><p className="font-medium text-sm truncate">v{version.revision} · {version.filename}</p><p className="text-xs text-slate-500 mt-1">{version.active ? 'Current' : version.state === 'completed' ? 'Archived' : version.state}{version.created_at ? ` · ${new Date(version.created_at).toLocaleString()}` : ''}</p></div>
          <div className="flex items-center gap-3 shrink-0"><a href={`http://localhost:8000/api/v1/documents/${version.document_id}/file`} target="_blank" rel="noopener noreferrer" title="Open original version"><Download size={16} /></a>
            {version.document_id !== documentId && version.state === 'completed' && <button type="button" className="inline-flex gap-1 items-center text-xs text-blue-600" onClick={() => compare(version.document_id)}><GitCompareArrows size={14} /> Compare</button>}
          </div>
        </div>)}
        {loading && <Loader2 size={20} className="animate-spin mx-auto" />}{error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        {diff && <div><p className="text-xs text-slate-500 mb-2">{diff.added_chunks} added chunks · {diff.removed_chunks} removed chunks. Chunk boundaries and overlap can affect this comparison.</p>
          <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-950 p-4 text-xs leading-relaxed text-slate-300">{diff.diff.length ? diff.diff.map((line, index) => <span key={index} className={`block ${line.startsWith('+') ? 'text-emerald-300' : line.startsWith('-') ? 'text-red-300' : ''}`}>{line}</span>) : 'No indexed text changes.'}</pre>
        </div>}
      </div>
    </div>
  </div>;
}
