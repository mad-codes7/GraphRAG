import React, { useState, useEffect, useMemo, useRef, useCallback } from 'react';
import { Upload, FileText, CheckCircle, XCircle, Clock, Database, Layers, Network, X, Trash2, Filter, Globe, Search } from 'lucide-react';
import type { Document, Subgraph } from '../types';
import GraphVisualizer from './GraphVisualizer';
import RevisionHistory from './RevisionHistory';

interface DocumentManagerProps {
  selectedDocIds?: string[];
  onToggleDocSelection?: (docId: string) => void;
  onClearDocSelection?: () => void;
  onDocDeleted?: (docId: string) => void;
  onDocReplaced?: (previousId: string, nextId: string) => void;
}

export default function DocumentManager({
  selectedDocIds = [],
  onToggleDocSelection,
  onClearDocSelection,
  onDocDeleted,
  onDocReplaced,
}: DocumentManagerProps) {
  const [documents, setDocuments] = useState<Document[]>([]);
  const [uploading, setUploading] = useState(false);
  const [urlInput, setUrlInput] = useState('');
  const [ingestingUrl, setIngestingUrl] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [historyDocId, setHistoryDocId] = useState<string | null>(null);
  const pendingReplacements = useRef(new Map<string, string>());

  // State for viewing single or combined document graph
  const [activeGraphDoc, setActiveGraphDoc] = useState<{ id: string, name: string, isAll?: boolean, rootId?: string } | null>(null);
  const [fullGraph, setFullGraph] = useState<Subgraph | null>(null);
  const [loadingGraph, setLoadingGraph] = useState(false);
  const [graphSearch, setGraphSearch] = useState('');
  const [graphTypeFilter, setGraphTypeFilter] = useState('ALL');

  const fetchDocuments = useCallback(async () => {
    try {
      const res = await fetch('http://localhost:8000/api/v1/documents/');
      if (res.ok) {
        const data = await res.json();
        setDocuments(previous => JSON.stringify(previous) === JSON.stringify(data) ? previous : data);
        for (const [previous, next] of pendingReplacements.current) {
          if (data.some((doc: Document) => doc.document_id === next && doc.status === 'completed')) {
            onDocReplaced?.(previous, next); pendingReplacements.current.delete(previous);
          }
        }
      }
    } catch (e) {
      console.error("Failed to fetch documents", e);
    }
  }, [onDocReplaced]);

  const hasProcessing = documents.some(d => d.status === 'processing');

  useEffect(() => {
    const initial = setTimeout(fetchDocuments, 0);
    const interval = setInterval(fetchDocuments, hasProcessing ? 1500 : 5000);
    return () => { clearTimeout(initial); clearInterval(interval); };
  }, [hasProcessing, fetchDocuments]);

  useEffect(() => {
    if (!activeGraphDoc) return;
    const controller = new AbortController();
    let refreshing = false;
    const refreshGraph = async () => {
      if (refreshing) return;
      refreshing = true;
      try {
        const current = !activeGraphDoc.isAll && documents.find(doc =>
          doc.status === 'completed' && (doc.root_id || doc.document_id) === activeGraphDoc.rootId);
        if (current && current.document_id !== activeGraphDoc.id) {
          setActiveGraphDoc({ id: current.document_id, name: current.filename, rootId: current.root_id || current.document_id });
          return;
        }
        const params = new URLSearchParams({ limit: '400' });
        if (selectedDocIds.length) params.set('document_ids', selectedDocIds.join(','));
        const path = activeGraphDoc.isAll ? `graph/all?${params}` : `${activeGraphDoc.id}/graph`;
        const response = await fetch(`http://localhost:8000/api/v1/documents/${path}`, { signal: controller.signal });
        if (response.ok && !controller.signal.aborted) {
          const graph: Subgraph = await response.json();
          if (!controller.signal.aborted) setFullGraph(previous => JSON.stringify(previous) === JSON.stringify(graph) ? previous : graph);
        }
      } catch { /* Keep the displayed graph while the backend reconnects. */ }
      finally { refreshing = false; }
    };
    void refreshGraph();
    const interval = setInterval(refreshGraph, 5000);
    return () => { controller.abort(); clearInterval(interval); };
  }, [activeGraphDoc, documents, selectedDocIds]);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>, replacesId?: string) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    setError(null);
    const formData = new FormData();
    formData.append('file', file);

    try {
      const res = await fetch(`http://localhost:8000/api/v1/documents/upload${replacesId ? `?replaces_document_id=${encodeURIComponent(replacesId)}` : ''}`, {
        method: 'POST',
        body: formData,
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || 'Upload failed');
      }

      if (data.status === 'already_exists') {
        setError('Document already exists in the knowledge base.');
      }
      if (replacesId && data.document_id !== replacesId) pendingReplacements.current.set(replacesId, data.document_id);

      await fetchDocuments();
    } catch (err: any) {
      setError(err.message || 'Failed to upload document');
    } finally {
      setUploading(false);
      if (e.target) {
        e.target.value = ''; // Reset input
      }
    }
  };

  const handleDeleteDocument = async (docId: string, docName: string) => {
    if (!window.confirm(`Delete "${docName}" and remove its chunks and graph data?`)) {
      return;
    }

    setDeletingId(docId);
    setError(null);
    try {
      const res = await fetch(`http://localhost:8000/api/v1/documents/${docId}`, {
        method: 'DELETE',
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail || 'Failed to delete document');
      }
      onDocDeleted?.(docId);
      await fetchDocuments();
    } catch (err: any) {
      setError(err.message || 'Failed to delete document');
    } finally {
      setDeletingId(null);
    }
  };

  const handleUrlIngest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!urlInput.trim()) return;

    setIngestingUrl(true);
    setError(null);
    try {
      const res = await fetch('http://localhost:8000/api/v1/documents/ingest-url', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: urlInput.trim() }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || 'URL ingestion failed');
      }
      setUrlInput('');
      await fetchDocuments();
    } catch (err: any) {
      setError(err.message || 'Failed to ingest URL');
    } finally {
      setIngestingUrl(false);
    }
  };

  const refreshUrl = async (doc: Document) => {
    setIngestingUrl(true); setError(null);
    try {
      const response = await fetch('http://localhost:8000/api/v1/documents/ingest-url', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: doc.source_url, replaces_document_id: doc.document_id }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || 'URL refresh failed');
      if (result.document_id !== doc.document_id) pendingReplacements.current.set(doc.document_id, result.document_id);
      await fetchDocuments();
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'URL refresh failed'); }
    finally { setIngestingUrl(false); }
  };

  const handleViewGraph = async (docId: string, docName: string) => {
    const doc = documents.find(item => item.document_id === docId);
    setActiveGraphDoc({ id: docId, name: docName, isAll: false, rootId: doc?.root_id || docId });
    setGraphSearch('');
    setGraphTypeFilter('ALL');
    setLoadingGraph(true);
    setFullGraph(null);
    try {
      const res = await fetch(`http://localhost:8000/api/v1/documents/${docId}/graph`);
      if (res.ok) {
        const data = await res.json();
        setFullGraph(data);
      }
    } catch (e) {
      console.error("Failed to fetch document graph", e);
    } finally {
      setLoadingGraph(false);
    }
  };

  const handleViewAllGraph = async () => {
    const scopeLabel = selectedDocIds.length > 0
      ? `Combined Graph (${selectedDocIds.length} selected docs)`
      : 'Combined Knowledge Graph (All Documents)';
    setActiveGraphDoc({ id: 'all', name: scopeLabel, isAll: true });
    setGraphSearch('');
    setGraphTypeFilter('ALL');
    setLoadingGraph(true);
    setFullGraph(null);
    try {
      const params = new URLSearchParams({ limit: '400' });
      if (selectedDocIds.length > 0) {
        params.set('document_ids', selectedDocIds.join(','));
      }
      const res = await fetch(`http://localhost:8000/api/v1/documents/graph/all?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setFullGraph(data);
      }
    } catch (e) {
      console.error("Failed to fetch combined graph", e);
    } finally {
      setLoadingGraph(false);
    }
  };

  const filteredGraph = useMemo<Subgraph | null>(() => {
    if (!fullGraph) return null;
    if (!graphSearch.trim() && graphTypeFilter === 'ALL') return fullGraph;

    const term = graphSearch.trim().toLowerCase();
    const matchingNodes = fullGraph.nodes.filter(n => {
      const matchesName = !term || n.name.toLowerCase().includes(term);
      const matchesType = graphTypeFilter === 'ALL' || n.type === graphTypeFilter;
      return matchesName && matchesType;
    });
    const nodeNames = new Set(matchingNodes.map(n => n.name));
    const matchingRels = fullGraph.relationships.filter(
      r => nodeNames.has(r.source) && nodeNames.has(r.target)
    );
    return {
      ...fullGraph,
      nodes: matchingNodes,
      relationships: matchingRels,
    };
  }, [fullGraph, graphSearch, graphTypeFilter]);

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-6 mb-8 relative">
      {historyDocId && <RevisionHistory documentId={historyDocId} onClose={() => setHistoryDocId(null)} />}

      {/* Full Graph Modal */}
      {activeGraphDoc && (
        <div className="fixed inset-0 z-50 bg-slate-900/90 backdrop-blur-sm flex flex-col p-4 md:p-8">
          <div className="bg-slate-800 rounded-t-2xl border border-slate-700 p-4 flex flex-wrap justify-between items-center gap-3 shadow-lg z-10">
            <div>
              <h2 className="text-xl font-bold text-white flex items-center gap-2">
                <Network className="text-blue-400" /> {activeGraphDoc.isAll ? 'Combined Knowledge Graph Explorer' : 'Document Knowledge Graph'}
              </h2>
              <p className="text-slate-400 text-sm mt-1">
                {activeGraphDoc.name}
                {filteredGraph && (
                  <span className="ml-2 text-slate-300">
                    • {filteredGraph.nodes.length} entities • {filteredGraph.relationships.length} relationships
                    {typeof fullGraph?.bridge_count === 'number' && fullGraph.bridge_count > 0 && (
                      <span className="ml-2 text-amber-400">({fullGraph.bridge_count} cross-doc bridges)</span>
                    )}
                  </span>
                )}
              </p>
            </div>

            <div className="flex items-center gap-2 flex-wrap">
              {fullGraph && (
                <>
                  <div className="relative">
                    <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
                    <input
                      type="text"
                      value={graphSearch}
                      onChange={(e) => setGraphSearch(e.target.value)}
                      placeholder="Filter entities..."
                      className="pl-8 pr-3 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
                    />
                  </div>
                  {fullGraph.entity_types && fullGraph.entity_types.length > 0 && (
                    <select
                      value={graphTypeFilter}
                      onChange={(e) => setGraphTypeFilter(e.target.value)}
                      className="px-2.5 py-1.5 bg-slate-900 border border-slate-700 rounded-lg text-sm text-slate-200 focus:outline-none focus:ring-1 focus:ring-blue-500"
                    >
                      <option value="ALL">All Types</option>
                      {fullGraph.entity_types.map(t => (
                        <option key={t} value={t}>{t}</option>
                      ))}
                    </select>
                  )}
                </>
              )}
              <button
                onClick={() => setActiveGraphDoc(null)}
                className="p-2 bg-slate-700 hover:bg-red-500 hover:text-white text-slate-300 rounded-full transition-colors"
              >
                <X size={20} />
              </button>
            </div>
          </div>

          <div className="flex-1 bg-slate-950 border-x border-b border-slate-700 rounded-b-2xl overflow-hidden relative shadow-2xl">
            {loadingGraph ? (
              <div className="absolute inset-0 flex flex-col items-center justify-center text-slate-400">
                <Clock size={40} className="animate-spin text-blue-500 mb-4" />
                <p>Loading knowledge graph...</p>
              </div>
            ) : filteredGraph ? (
              <GraphVisualizer subgraph={filteredGraph} />
            ) : (
              <div className="absolute inset-0 flex items-center justify-center text-red-400">
                Failed to load graph data.
              </div>
            )}
          </div>
        </div>
      )}

      <div className="flex flex-wrap justify-between items-center gap-3 mb-6">
        <div className="flex items-center gap-3 flex-wrap">
          <h2 className="text-xl font-bold text-slate-800 flex items-center">
            <Database className="mr-2 text-blue-500" /> Knowledge Base Documents
          </h2>
          {selectedDocIds.length > 0 && (
            <div className="flex items-center gap-2 bg-blue-50 text-blue-700 px-3 py-1 rounded-full text-xs font-medium border border-blue-200">
              <Filter size={13} />
              <span>Scoped to {selectedDocIds.length} {selectedDocIds.length === 1 ? 'doc' : 'docs'}</span>
              {onClearDocSelection && (
                <button
                  onClick={onClearDocSelection}
                  className="ml-1 text-blue-500 hover:text-blue-800 underline"
                >
                  Clear
                </button>
              )}
            </div>
          )}
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {documents.some(d => d.status === 'completed' && d.entity_count > 0) && (
            <button
              onClick={handleViewAllGraph}
              className="flex items-center space-x-1.5 bg-slate-100 text-slate-700 hover:bg-slate-200 px-3 py-2 rounded-lg text-sm font-medium transition-colors"
            >
              <Network size={16} className="text-blue-600" />
              <span>Explore All Graphs</span>
            </button>
          )}

          <div className="relative">
            <input
              type="file"
              accept=".pdf,.txt,.md,.docx"
              onChange={event => handleFileUpload(event)}
              disabled={uploading}
              className="absolute inset-0 w-full h-full opacity-0 cursor-pointer disabled:cursor-not-allowed"
            />
            <button
              disabled={uploading}
              className="flex items-center space-x-2 bg-blue-50 text-blue-700 hover:bg-blue-100 px-4 py-2 rounded-lg font-medium transition-colors disabled:opacity-50"
            >
              {uploading ? <Clock className="animate-spin" size={18} /> : <Upload size={18} />}
              <span>{uploading ? 'Processing...' : 'Upload File'}</span>
            </button>
          </div>
        </div>
      </div>

      {/* Web URL Ingestion Bar */}
      <form onSubmit={handleUrlIngest} className="flex gap-2 mb-5">
        <div className="relative flex-1">
          <Globe size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="url"
            value={urlInput}
            onChange={(e) => setUrlInput(e.target.value)}
            placeholder="Or paste a webpage / article URL (https://...) to ingest"
            disabled={ingestingUrl}
            className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50"
          />
        </div>
        <button
          type="submit"
          disabled={ingestingUrl || !urlInput.trim()}
          className="px-4 py-2 text-sm font-medium rounded-lg bg-slate-800 hover:bg-slate-900 text-white transition-colors disabled:opacity-50 flex items-center gap-1.5"
        >
          {ingestingUrl && <Clock size={14} className="animate-spin" />}
          <span>{ingestingUrl ? 'Fetching...' : 'Add URL'}</span>
        </button>
      </form>

      {error && (
        <div className="mb-4 p-3 bg-red-50 text-red-700 text-sm rounded-lg border border-red-100 flex items-center">
          <XCircle size={16} className="mr-2" />
          {error}
        </div>
      )}

      {documents.length === 0 ? (
        <div className="text-center py-8 text-slate-400">
          <FileText size={48} className="mx-auto mb-3 opacity-20" />
          <p>No documents in the knowledge base yet.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {documents.map(doc => {
            const isSelected = selectedDocIds.includes(doc.document_id);
            const processed = doc.processed_chunks ?? 0;
            const totalChunks = doc.chunk_count ?? 0;
            const progressPct = totalChunks > 0 ? Math.min(100, Math.round((processed / totalChunks) * 100)) : 0;

            return (
            <div
              key={doc.document_id}
              className={`border rounded-xl p-4 bg-slate-50 relative overflow-hidden group transition-colors flex flex-col justify-between ${
                isSelected ? 'border-blue-400 ring-1 ring-blue-300 bg-blue-50/30' : 'border-slate-100 hover:border-blue-200'
              }`}
            >
              <div>
                <div className={`absolute top-0 left-0 w-1 h-full ${doc.status === 'completed' ? 'bg-emerald-500' : doc.status === 'failed' ? 'bg-red-500' : 'bg-amber-500'}`}></div>
                <div className="flex items-start justify-between mb-3 gap-2">
                  <div className="flex items-center text-slate-700 font-medium truncate pr-1">
                    {doc.status === 'completed' && onToggleDocSelection ? (
                      <input
                        type="checkbox"
                        checked={isSelected}
                        onChange={() => onToggleDocSelection(doc.document_id)}
                        title="Include this document in Q&A scope"
                        className="mr-2 h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500 cursor-pointer flex-shrink-0"
                      />
                    ) : (
                      <FileText size={16} className="mr-2 flex-shrink-0 text-slate-400" />
                    )}
                    <span className="truncate" title={doc.filename}>{doc.filename}</span>
                    <span className="ml-2 text-[10px] text-slate-400 shrink-0">v{doc.revision || 1}</span>
                  </div>
                  <div className="flex items-center gap-1.5 flex-shrink-0">
                    {doc.status === 'completed' && <CheckCircle size={16} className="text-emerald-500" />}
                    {doc.status === 'processing' && <Clock size={16} className="text-amber-500 animate-pulse" />}
                    {doc.status === 'failed' && <XCircle size={16} className="text-red-500" />}
                    <button
                      onClick={() => handleDeleteDocument(doc.document_id, doc.filename)}
                      disabled={deletingId === doc.document_id}
                      title="Delete document and clean up graph"
                      className="p-1 text-slate-400 hover:text-red-600 hover:bg-red-50 rounded transition-colors disabled:opacity-40"
                    >
                      <Trash2 size={15} />
                    </button>
                  </div>
                </div>

                {/* Live Ingestion Progress Bar */}
                {doc.status === 'processing' && (
                  <div className="mb-3 bg-white p-2 rounded-lg border border-amber-100">
                    <div className="flex justify-between text-xs text-amber-700 font-medium mb-1">
                      <span>
                        {totalChunks > 0
                          ? `Extracting chunk ${processed} of ${totalChunks}`
                          : 'Parsing PDF & chunking...'}
                      </span>
                      {totalChunks > 0 && <span>{progressPct}%</span>}
                    </div>
                    <div className="w-full bg-amber-100 rounded-full h-1.5 overflow-hidden">
                      <div
                        className={`bg-amber-500 h-1.5 rounded-full transition-all duration-300 ${
                          totalChunks === 0 ? 'w-1/3 animate-pulse' : ''
                        }`}
                        style={totalChunks > 0 ? { width: `${progressPct}%` } : undefined}
                      />
                    </div>
                  </div>
                )}

                {doc.status === 'failed' && doc.error_message && (
                  <p className="text-xs text-red-600 bg-red-50 p-2 rounded border border-red-100 mb-3 truncate" title={doc.error_message}>
                    {doc.error_message}
                  </p>
                )}

                <div className="grid grid-cols-2 gap-2 text-xs text-slate-500 mt-2 mb-4">
                  <div className="flex items-center bg-white p-1.5 rounded border border-slate-100">
                    <FileText size={14} className="mr-1.5 text-slate-400" />
                    <span>{doc.page_count} Pages</span>
                  </div>
                  <div className="flex items-center bg-white p-1.5 rounded border border-slate-100">
                    <Layers size={14} className="mr-1.5 text-slate-400" />
                    <span>{doc.chunk_count} Chunks</span>
                  </div>
                  <div className="flex items-center bg-white p-1.5 rounded border border-slate-100">
                    <Database size={14} className="mr-1.5 text-emerald-400" />
                    <span>{doc.entity_count} Entities</span>
                  </div>
                  <div className="flex items-center bg-white p-1.5 rounded border border-slate-100">
                    <Database size={14} className="mr-1.5 text-purple-400" />
                    <span>{doc.relationship_count} Rel</span>
                  </div>
                </div>
              </div>

              {/* Actions */}
              <div className="flex items-center gap-3 text-xs mb-3">
                <button type="button" className="text-slate-500 hover:text-blue-600" onClick={() => setHistoryDocId(doc.document_id)}>Version history</button>
                {doc.source_url && doc.status === 'completed' && <button type="button" disabled={ingestingUrl} className="text-blue-600 disabled:opacity-50" onClick={() => refreshUrl(doc)}>Refresh URL</button>}
                {doc.status === 'completed' && <label className={`text-blue-600 ${uploading ? 'opacity-50 pointer-events-none' : 'cursor-pointer'}`}>
                  Upload new version<input type="file" accept=".pdf,.txt,.md,.docx" disabled={uploading} onChange={event => handleFileUpload(event, doc.document_id)} className="sr-only" />
                </label>}
              </div>
              {!!doc.reused_chunks && <p className="text-[10px] text-emerald-600 mb-2">{doc.reused_chunks} unchanged chunks reused</p>}
              {doc.status === 'completed' && doc.entity_count > 0 && (
                <button
                  onClick={() => handleViewGraph(doc.document_id, doc.filename)}
                  className="w-full flex items-center justify-center gap-2 bg-white hover:bg-blue-50 text-blue-600 border border-blue-100 py-2 rounded-lg text-sm font-medium transition-colors mt-auto"
                >
                  <Network size={16} /> View Full Graph
                </button>
              )}
            </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
