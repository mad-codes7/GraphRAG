import React from 'react';
import { FileText, Network, ExternalLink, Share2 } from 'lucide-react';
import type { EvidenceSource, EvidencePath } from '../types';

interface EvidencePanelProps {
  sources: EvidenceSource[];
  paths: EvidencePath[];
  onOpenSource?: (source: EvidenceSource) => void;
  trace?: Record<string, any>;
}

function formatPageLabel(pageStart: number | null, pageEnd: number | null): string {
  if (pageStart === null) return '';
  const hasRange = pageEnd !== null && pageEnd !== pageStart;
  return ` (Page ${pageStart}${hasRange ? `-${pageEnd}` : ''})`;
}

export default function EvidencePanel({ sources, paths, onOpenSource, trace }: EvidencePanelProps) {
  const findSourceById = (id: string) => sources.find(item => item.source_id === id);

  return (
    <div className="space-y-8">
      {trace?.vector_search && (
        <details className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
          <summary className="cursor-pointer font-semibold">How this answer was found</summary>
          <p className="mt-2">Search: {trace.vector_search.search_query || trace.query}</p>
          <p className="mt-1">
            {trace.vector_search.mode || 'Hybrid retrieval'} · {trace.vector_search.results_count} source passages · {trace.paths_returned} graph paths
          </p>
        </details>
      )}

      <div className="flex items-center space-x-3 text-emerald-600 border-b border-slate-100 pb-4">
        <FileText size={24} />
        <h2 className="text-lg font-bold text-slate-800">Document Evidence</h2>
      </div>

      <div className="space-y-4">
        {sources.length === 0 ? (
          <p className="text-slate-400 italic">No document evidence found.</p>
        ) : (
          sources.map(src => (
            <div key={src.source_id} className="bg-slate-50 border border-slate-200 p-4 rounded-xl relative overflow-hidden group">
              <div className="absolute top-0 left-0 w-1 h-full bg-emerald-500"></div>
              <div className="flex justify-between items-start mb-2">
                <div className="flex items-center space-x-2">
                  <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800">
                    {src.source_id}
                  </span>
                  {src.document_name && (
                    <span className="text-xs text-slate-600 font-medium bg-slate-200 px-2 py-0.5 rounded">
                      {src.document_name}
                      {formatPageLabel(src.page_start, src.page_end)}
                    </span>
                  )}
                </div>
                {onOpenSource ? (
                  <button
                    type="button"
                    onClick={() => onOpenSource(src)}
                    className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:text-blue-800 bg-blue-50 hover:bg-blue-100 px-2 py-0.5 rounded transition-colors"
                  >
                    <ExternalLink size={12} />
                    <span>Open Page</span>
                  </button>
                ) : (
                  src.score !== null && (
                    <span className="text-xs text-slate-400 font-mono">Score: {src.score.toFixed(3)}</span>
                  )
                )}
              </div>
              <p className="text-slate-700 text-sm italic break-words whitespace-pre-wrap">"{src.text}"</p>
            </div>
          ))
        )}
      </div>

      <div className="flex items-center space-x-3 text-purple-600 border-b border-slate-100 pb-4 pt-6">
        <Network size={24} />
        <h2 className="text-lg font-bold text-slate-800">Graph Paths</h2>
      </div>

      <div className="space-y-4">
        {paths.length === 0 ? (
          <p className="text-slate-400 italic">No graph paths found.</p>
        ) : (
          paths.map(evidencePath => (
            <div key={evidencePath.path_id} className="bg-slate-50 border border-slate-200 p-4 rounded-xl relative overflow-hidden">
              <div className="absolute top-0 left-0 w-1 h-full bg-purple-500"></div>
              <div className="mb-3">
                <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-purple-100 text-purple-800">
                  {evidencePath.path_id}
                </span>
              </div>
              {evidencePath.explanation && (
                <p className="mb-3 text-xs text-slate-500">{evidencePath.explanation}</p>
              )}
              <div className="flex flex-wrap items-center gap-2 text-sm text-slate-700">
                {evidencePath.path.nodes.map((node, idx) => {
                  const edge = evidencePath.path.relationships[idx];
                  const isForward = edge?.source === node.name;
                  return (
                    <React.Fragment key={idx}>
                      <div className="px-3 py-1.5 bg-white border border-slate-300 rounded-md shadow-sm font-medium">
                        {node.name}
                      </div>
                      {idx < evidencePath.path.relationships.length && edge && (
                        <div className="flex items-center text-purple-600 px-1 font-mono text-xs">
                          <span className="text-slate-300 mr-1">{isForward ? '—' : '←'}</span>
                          <Share2 size={12} className="mr-1" />
                          [{edge.type}]
                          <span className="text-slate-300 ml-1">{isForward ? '→' : '—'}</span>
                        </div>
                      )}
                    </React.Fragment>
                  );
                })}
              </div>

              {(evidencePath.source_ids || []).length > 0 && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {evidencePath.source_ids?.map(sourceId => {
                    const matched = findSourceById(sourceId);
                    return matched && (
                      <button
                        key={sourceId}
                        type="button"
                        onClick={() => onOpenSource?.(matched)}
                        className="rounded-md border border-emerald-200 bg-emerald-50 px-2 py-1 text-xs text-emerald-800"
                      >
                        {sourceId} · {matched.document_name || 'Source'}{matched.page_start ? ` · p.${matched.page_start}` : ''}
                      </button>
                    );
                  })}
                </div>
              )}

              <details className="mt-3 border-t border-slate-200 pt-2">
                <summary className="text-xs text-slate-500 cursor-pointer">Inspect relationship provenance</summary>
                <ol className="mt-2 space-y-2">
                  {evidencePath.path.relationships.map((rel, relIdx) => {
                    const matched = sources.find(
                      item => item.chunk_id === rel.source_chunk_id && item.document_id === rel.source_doc_id
                    );
                    return (
                      <li key={relIdx} className="text-xs text-slate-600 rounded-lg bg-white p-2 border border-slate-100">
                        <p>{rel.source} → {rel.type.replace(/_/g, ' ').toLowerCase()} → {rel.target}</p>
                        {typeof rel.confidence === 'number' && (
                          <p className="mt-1 text-[10px] text-slate-400">
                            Extraction score: {Math.round(rel.confidence * 100)}% · not a factual certainty score
                          </p>
                        )}
                        {matched ? (
                          <button
                            type="button"
                            className="text-emerald-700 mt-1 underline"
                            onClick={() => onOpenSource?.(matched)}
                          >
                            {matched.source_id} · {matched.document_name || 'Original passage'}{matched.page_start ? ` · p.${matched.page_start}` : ''}
                          </button>
                        ) : (
                          <p className="text-[10px] text-slate-400 mt-1">Original passage not available in this response.</p>
                        )}
                      </li>
                    );
                  })}
                </ol>
              </details>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
