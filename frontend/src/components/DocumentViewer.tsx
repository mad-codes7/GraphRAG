import { useEffect, useRef, useState } from 'react';
import type { ChangeEvent } from 'react';
import { ChevronDown, Download, ExternalLink, FileText, Loader2, Maximize2, Minimize2, X } from 'lucide-react';
import type { Claim, EvidenceSource } from '../types';
import PdfCitationViewer from './PdfCitationViewer';

interface ChunkItem {
  id: string;
  text: string;
  chunk_index: number;
  page_start: number | null;
  page_end: number | null;
}

interface DocumentViewerProps {
  source: EvidenceSource | null;
  sources?: EvidenceSource[];
  onSelectSource?: (source: EvidenceSource) => void;
  darkMode?: boolean;
  isFullScreen?: boolean;
  onToggleFullScreen?: () => void;
  onClose?: () => void;
  question?: string;
  claims?: Claim[];
  answer?: string;
}

export default function DocumentViewer({
  source,
  sources = [],
  onSelectSource,
  darkMode = true,
  isFullScreen = false,
  onToggleFullScreen,
  onClose,
  question = '',
  claims = [],
  answer = '',
}: DocumentViewerProps) {
  const [loading, setLoading] = useState(false);
  const [isPdfAvailable, setIsPdfAvailable] = useState(false);
  const [chunks, setChunks] = useState<ChunkItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const targetChunkRef = useRef<HTMLDivElement | null>(null);
  const isPdfSource = /\.pdf$/i.test(source?.document_name || '');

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
        const res = await fetch(fileUrl);
        const contentType = res.headers.get('content-type') || '';

        if (!cancelled && res.ok && contentType.includes('pdf')) {
          setIsPdfAvailable(true);
          setLoading(false);
          return;
        }

        // Extracted chunks cannot reproduce a PDF's typography or page layout.
        if (isPdfSource) return;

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
  }, [source, isPdfSource]);

  const restoreOriginalPdf = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file || !source) return;
    const documentId = source.document_id;
    setRestoring(true);
    setError(null);
    try {
      const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
      const hash = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
      if (`doc_${hash.slice(0, 16)}` !== documentId) {
        throw new Error('Please select the same original PDF used for this document.');
      }
      const body = new FormData();
      body.append('file', file);
      const response = await fetch('http://localhost:8000/api/v1/documents/upload', { method: 'POST', body });
      if (!response.ok) throw new Error('Could not restore the original PDF. Please try again.');
      setIsPdfAvailable(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not restore the PDF.');
    } finally {
      setRestoring(false);
    }
  };

  useEffect(() => {
    if (!loading && chunks.length > 0 && targetChunkRef.current) {
      targetChunkRef.current.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [loading, chunks]);

  if (!source) {
    return (
      <div className={`h-full flex flex-col items-center justify-center p-6 text-center text-sm ${darkMode ? 'bg-[#171717] text-neutral-400' : 'bg-white text-slate-400'}`}>
        <FileText size={32} className="mb-2 opacity-40" />
        <p>Click any source citation (e.g. S1) to open the document here.</p>
      </div>
    );
  }

  const pageNumber = source.page_start ?? 1;
  const rawFileUrl = `http://localhost:8000/api/v1/documents/${source.document_id}/file`;
  const pdfUrl = `${rawFileUrl}#page=${pageNumber}&view=FitH&toolbar=0&navpanes=0`;

  return (
    <div className={`h-full flex flex-col ${darkMode ? 'bg-[#171717] text-neutral-100' : 'bg-[#f4f4f4] text-slate-900'}`}>
      {/* ChatGPT-style PDF Header Bar */}
      <div
        className={`h-14 px-4 flex items-center justify-between gap-2 flex-shrink-0 border-b ${
          darkMode ? 'bg-[#171717] border-white/10' : 'bg-white border-slate-200'
        }`}
      >
        {/* Document Selector Pill */}
        <div className="relative min-w-0">
          <button
            type="button"
            onClick={() => sources.length > 1 && setDropdownOpen(prev => !prev)}
            className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-medium border transition-colors max-w-[260px] ${
              darkMode
                ? 'bg-[#262626] border-white/10 text-neutral-100 hover:bg-[#303030]'
                : 'bg-slate-100 border-slate-200 text-slate-800 hover:bg-slate-200/70'
            }`}
            title={source.document_name || source.document_id}
          >
            <span className="px-1.5 py-0.5 rounded bg-red-500/20 text-red-400 text-[10px] font-bold flex-shrink-0">
              PDF
            </span>
            <span className="truncate">{source.document_name || source.document_id}</span>
            {source.page_start !== null && (
              <span className={`text-[11px] flex-shrink-0 ${darkMode ? 'text-neutral-400' : 'text-slate-500'}`}>
                p.{source.page_start}
              </span>
            )}
            {sources.length > 1 && <ChevronDown size={13} className="flex-shrink-0 opacity-70" />}
          </button>

          {dropdownOpen && sources.length > 1 && (
            <div
              className={`absolute left-0 mt-1.5 w-72 rounded-xl border shadow-xl z-20 py-1 max-h-60 overflow-y-auto ${
                darkMode ? 'bg-[#262626] border-white/10 text-neutral-100' : 'bg-white border-slate-200 text-slate-800'
              }`}
            >
              {sources.map(s => (
                <button
                  key={s.source_id}
                  type="button"
                  onClick={() => {
                    onSelectSource?.(s);
                    setDropdownOpen(false);
                  }}
                  className={`w-full text-left px-3 py-2 text-xs flex items-center justify-between gap-2 transition-colors ${
                    s.source_id === source.source_id
                      ? darkMode
                        ? 'bg-white/10 font-medium'
                        : 'bg-slate-100 font-medium'
                      : darkMode
                      ? 'hover:bg-white/5'
                      : 'hover:bg-slate-50'
                  }`}
                >
                  <span className="truncate">
                    <span className="font-bold text-emerald-400 mr-1.5">{s.source_id}</span>
                    {s.document_name || s.document_id}
                  </span>
                  {s.page_start !== null && (
                    <span className="text-[11px] opacity-60 flex-shrink-0">p.{s.page_start}</span>
                  )}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Right Action Icons (Download, Open Tab, Expand, Close) */}
        <div className="flex items-center gap-1 flex-shrink-0">
          {isPdfAvailable && (
            <>
              <a
                href={rawFileUrl}
                download={source.document_name || 'document.pdf'}
                className={`p-2 rounded-full transition-colors ${
                  darkMode ? 'text-neutral-300 hover:bg-white/10 hover:text-white' : 'text-slate-600 hover:bg-slate-100'
                }`}
                title="Download PDF"
              >
                <Download size={16} />
              </a>
              <a
                href={pdfUrl}
                target="_blank"
                rel="noopener noreferrer"
                className={`p-2 rounded-full transition-colors ${
                  darkMode ? 'text-neutral-300 hover:bg-white/10 hover:text-white' : 'text-slate-600 hover:bg-slate-100'
                }`}
                title={`Open Page ${pageNumber} in New Tab`}
              >
                <ExternalLink size={16} />
              </a>
            </>
          )}
          {onToggleFullScreen && (
            <button
              type="button"
              onClick={onToggleFullScreen}
              className={`p-2 rounded-full transition-colors ${
                darkMode ? 'text-neutral-300 hover:bg-white/10 hover:text-white' : 'text-slate-600 hover:bg-slate-100'
              }`}
              title={isFullScreen ? 'Exit Full Screen' : 'Expand'}
            >
              {isFullScreen ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
            </button>
          )}
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              className={`p-2 rounded-full transition-colors ${
                darkMode ? 'text-neutral-300 hover:bg-white/10 hover:text-white' : 'text-slate-600 hover:bg-slate-100'
              }`}
              title="Close"
            >
              <X size={16} />
            </button>
          )}
        </div>
      </div>

      {/* Document Canvas */}
      <div className="flex-1 min-h-0 overflow-y-auto relative bg-white text-slate-900" style={{ colorScheme: 'light' }}>
        {loading ? (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-neutral-400">
            <Loader2 size={24} className="animate-spin" />
            <span className="text-xs">Opening Page {pageNumber}...</span>
          </div>
        ) : isPdfAvailable ? (
          <PdfCitationViewer source={source} question={question}
            claim={claims.filter(claim => claim.evidence_ids.includes(source.source_id)).map(claim => claim.text).join(' ') || answer} />
        ) : isPdfSource ? (
          <div className="h-full flex flex-col items-center justify-center gap-3 p-8 text-center">
            <FileText size={32} className="text-slate-400" />
            <p className="text-sm font-medium">Open the original PDF</p>
            <p className="max-w-sm text-xs text-slate-500">
              Select {source.document_name} to display its exact pages, fonts, images, and layout. The original file was not saved with this older upload.
            </p>
            <input ref={fileInputRef} type="file" accept=".pdf,application/pdf" className="hidden" onChange={restoreOriginalPdf} />
            <button type="button" disabled={restoring} onClick={() => fileInputRef.current?.click()}
              className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white disabled:opacity-50">
              {restoring ? 'Opening PDF...' : 'Select original PDF'}
            </button>
            {error && <p role="alert" className="text-xs text-red-600">{error}</p>}
          </div>
        ) : error ? (
          <div className="p-6 text-center text-xs text-red-400">{error}</div>
        ) : chunks.length > 0 ? (
          <div className="p-4 space-y-3 max-w-2xl mx-auto">
            <div className="text-[11px] rounded-xl px-3.5 py-2.5 border bg-amber-50 border-amber-200 text-amber-800">
              Showing indexed document text:
            </div>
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
                      ? 'bg-white border-amber-400 ring-2 ring-amber-300 text-slate-900'
                      : 'bg-white border-slate-200 text-slate-800'
                  }`}
                >
                  <div className="flex items-center justify-between text-[11px] opacity-60 mb-2">
                    <span className="font-semibold">
                      Chunk #{chunk.chunk_index + 1}
                      {chunk.page_start !== null ? ` • Page ${chunk.page_start}` : ''}
                    </span>
                    {isTarget && (
                      <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-700 font-semibold">
                        {source.source_id}
                      </span>
                    )}
                  </div>
                  <p className="text-xs whitespace-pre-wrap leading-relaxed">{chunk.text}</p>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="p-6 text-center text-xs text-neutral-400">
            No content available for this document.
          </div>
        )}
      </div>
    </div>
  );
}
