import { useEffect, useRef, useState } from 'react';
import { ExternalLink, FileText, Loader2, X } from 'lucide-react';
import type { EvidenceSource } from '../types';

interface ChunkItem {
  id: string;
  text: string;
  chunk_index: number;
  page_start: number | null;
  page_end: number | null;
}

interface DocumentViewerModalProps {
  source: EvidenceSource | null;
  onClose: () => void;
}

export default function DocumentViewerModal({ source, onClose }: DocumentViewerModalProps) {
  const [loading, setLoading] = useState(false);
  const [isPdfAvailable, setIsPdfAvailable] = useState(false);
  const [chunks, setChunks] = useState<ChunkItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const targetChunkRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!source) return;

    let cancelled = false;
    setLoading(true);
    setIsPdfAvailable(false);
    setChunks([]);
    setError(null);

    const loadDocument = async () => {
      try {
        const fileUrl = `http://localhost:8000/api/v1/documents/${source.document_id}/file`;
        const headRes = await fetch(fileUrl, { method: 'HEAD' });
        const contentType = headRes.headers.get('content-type') || '';

        if (!cancelled && headRes.ok && contentType.includes('pdf')) {
          setIsPdfAvailable(true);
          setLoading(false);
          return;
        }

        // Fallback for text/markdown/URL docs or older uploads without file on disk: load chunks
        const chunksRes = await fetch(`http://localhost:8000/api/v1/documents/${source.document_id}/chunks`);
        if (chunksRes.ok) {
          const data = await chunksRes.json();
          if (!cancelled) {
            setChunks(data.chunks || []);
          }
        } else if (!cancelled) {
          setError('Document content could not be loaded.');
        }
      } catch {
        if (!cancelled) {
          setError('Failed to connect to document server.');
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };

    loadDocument();
    return () => {
      cancelled = true;
    };
  }, [source]);

  useEffect(() => {
    if (!loading && chunks.length > 0 && targetChunkRef.current) {
      targetChunkRef.current.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [loading, chunks]);

  if (!source) return null;

  const pageNumber = source.page_start ?? 1;
  const pdfUrl = `http://localhost:8000/api/v1/documents/${source.document_id}/file#page=${pageNumber}`;

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4 md:p-6"
      onClick={onClose}
    >
      <div
        className="w-full max-w-5xl h-[88vh] bg-white text-slate-900 rounded-2xl shadow-2xl overflow-hidden flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Modal Header */}
        <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="px-2 py-0.5 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800">
              {source.source_id}
            </span>
            <FileText size={17} className="text-blue-600 flex-shrink-0" />
            <div className="truncate">
              <span className="font-semibold text-slate-800 text-sm">
                {source.document_name || source.document_id}
              </span>
              {source.page_start !== null && (
                <span className="ml-2 text-xs text-slate-500 font-medium">
                  Page {source.page_start}
                  {source.page_end !== null && source.page_end !== source.page_start
                    ? `–${source.page_end}`
                    : ''}
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            {isPdfAvailable && (
              <a
                href={pdfUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-blue-50 text-blue-700 hover:bg-blue-100 border border-blue-200 transition-colors"
              >
                <ExternalLink size={13} />
                <span>Open Page {pageNumber} in New Tab</span>
              </a>
            )}
            <button
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-200 hover:text-slate-900 transition-colors"
              title="Close viewer"
            >
              <X size={18} />
            </button>
          </div>
        </div>

        {/* Cited Excerpt Banner */}
        <div className="px-5 py-2.5 bg-amber-50 border-b border-amber-200/80 text-xs text-amber-950 flex items-start gap-2">
          <span className="font-semibold flex-shrink-0">Cited Excerpt:</span>
          <span className="line-clamp-2 italic">"{source.text}"</span>
        </div>

        {/* Document Body */}
        <div className="flex-1 overflow-y-auto bg-slate-100 relative">
          {loading ? (
            <div className="absolute inset-0 flex flex-col items-center justify-center text-slate-500 gap-2">
              <Loader2 size={28} className="animate-spin text-blue-600" />
              <span className="text-sm">Opening document at Page {pageNumber}...</span>
            </div>
          ) : isPdfAvailable ? (
            <iframe
              key={pdfUrl}
              src={pdfUrl}
              title={source.document_name || 'Document Viewer'}
              className="w-full h-full border-0"
            />
          ) : error ? (
            <div className="p-8 text-center text-sm text-red-600">{error}</div>
          ) : chunks.length > 0 ? (
            <div className="max-w-3xl mx-auto p-6 space-y-4">
              {chunks.map((chunk) => {
                const isTarget =
                  chunk.id === source.chunk_id ||
                  (source.text && chunk.text.includes(source.text.slice(0, 60)));
                return (
                  <div
                    key={chunk.id}
                    ref={isTarget ? targetChunkRef : undefined}
                    className={`p-4 rounded-xl border transition-all ${
                      isTarget
                        ? 'bg-amber-50 border-amber-400 ring-2 ring-amber-300 shadow-sm'
                        : 'bg-white border-slate-200'
                    }`}
                  >
                    <div className="flex items-center justify-between text-[11px] text-slate-500 mb-2">
                      <span className="font-semibold">
                        Chunk #{chunk.chunk_index + 1}
                        {chunk.page_start !== null ? ` • Page ${chunk.page_start}` : ''}
                      </span>
                      {isTarget && (
                        <span className="px-2 py-0.5 rounded-full bg-amber-200 text-amber-900 font-semibold">
                          Matched Citation ({source.source_id})
                        </span>
                      )}
                    </div>
                    <p className="text-sm text-slate-800 whitespace-pre-wrap leading-relaxed">
                      {chunk.text}
                    </p>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="p-8 text-center text-sm text-slate-500">
              No chunks available for this document.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
