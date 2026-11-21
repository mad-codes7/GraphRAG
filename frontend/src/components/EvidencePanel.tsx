import React from 'react';
import { FileText, Network, ExternalLink, Share2 } from 'lucide-react';
import type { EvidenceSource, EvidencePath } from '../types';

interface EvidencePanelProps {
  sources: EvidenceSource[];
  paths: EvidencePath[];
  onOpenSource?: (source: EvidenceSource) => void;
  trace?: Record<string, any>;
}

export default function EvidencePanel({ sources, paths, onOpenSource, trace }: EvidencePanelProps) {
  return (
    <div className="space-y-8">
      {trace?.vector_search && <details className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
        <summary className="cursor-pointer font-semibold">How this answer was found</summary>
        <p className="mt-2">Search: {trace.vector_search.search_query || trace.query}</p>
        <p className="mt-1">{trace.vector_search.mode || 'Hybrid retrieval'} · {trace.vector_search.results_count} source passages · {trace.paths_returned} graph paths</p>
      </details>}
      <div className="flex items-center space-x-3 text-emerald-600 border-b border-slate-100 pb-4">
        <FileText size={24} />
        <h2 className="text-lg font-bold text-slate-800">Document Evidence</h2>
      </div>

      <div className="space-y-4">
        {sources.length === 0 ? (
          <p className="text-slate-400 italic">No document evidence found.</p>
        ) : (
          sources.map(source => (
            <div key={source.source_id} className="bg-slate-50 border border-slate-200 p-4 rounded-xl relative overflow-hidden group">
              <div className="absolute top-0 left-0 w-1 h-full bg-emerald-500"></div>
              <div className="flex justify-between items-start mb-2">
                <div className="flex items-center space-x-2">
                  <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800">
                    {source.source_id}
                  </span>
                  {source.document_name && (
                    <span className="text-xs text-slate-600 font-medium bg-slate-200 px-2 py-0.5 rounded">
                      {source.document_name}
                      {source.page_start !== null && ` (Page ${source.page_start}${source.page_end !== null && source.page_end !== source.page_start ? `-${source.page_end}` : ''})`}
                    </span>
                  )}
                </div>
                {onOpenSource ? (
                  <button
                    type="button"
                    onClick={() => onOpenSource(source)}
                    className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:text-blue-800 bg-blue-50 hover:bg-blue-100 px-2 py-0.5 rounded transition-colors"
                  >
                    <ExternalLink size={12} />
                    <span>Open Page</span>
                  </button>
                ) : (
                  source.score !== null && (
                    <span className="text-xs text-slate-400 font-mono">Score: {source.score.toFixed(3)}</span>
                  )
                )}
              </div>
              <p className="text-slate-700 text-sm italic break-words whitespace-pre-wrap">"{source.text}"</p>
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
          paths.map(ep => (
            <div key={ep.path_id} className="bg-slate-50 border border-slate-200 p-4 rounded-xl relative overflow-hidden">
              <div className="absolute top-0 left-0 w-1 h-full bg-purple-500"></div>
              <div className="mb-3">
                <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-purple-100 text-purple-800">
                  {ep.path_id}
                </span>
              </div>
              {ep.explanation && <p className="mb-3 text-xs text-slate-500">{ep.explanation}</p>}
              <div className="flex flex-wrap items-center gap-2 text-sm text-slate-700">
                {ep.path.nodes.map((node, i) => (
                  <React.Fragment key={i}>
                    <div className="px-3 py-1.5 bg-white border border-slate-300 rounded-md shadow-sm font-medium">
                      {node.name}
                    </div>
                    {i < ep.path.relationships.length && (
                      <div className="flex items-center text-purple-600 px-1 font-mono text-xs">
                        <span className="text-slate-300 mr-1">{ep.path.relationships[i].source === node.name ? '—' : '←'}</span>
                        <Share2 size={12} className="mr-1" />
                        [{ep.path.relationships[i].type}]
                        <span className="text-slate-300 ml-1">{ep.path.relationships[i].source === node.name ? '→' : '—'}</span>
                      </div>
                    )}
                  </React.Fragment>
                ))}
              </div>
              {(ep.source_ids || []).length > 0 && <div className="mt-3 flex flex-wrap gap-2">{ep.source_ids?.map(id => {
                const source = sources.find(item => item.source_id === id);
                return source && <button key={id} type="button" onClick={() => onOpenSource?.(source)} className="rounded-md border border-emerald-200 bg-emerald-50 px-2 py-1 text-xs text-emerald-800">{id} · {source.document_name || 'Source'}{source.page_start ? ` · p.${source.page_start}` : ''}</button>;
              })}</div>}
              <details className="mt-3 border-t border-slate-200 pt-2">
                <summary className="text-xs text-slate-500 cursor-pointer">Inspect relationship provenance</summary>
                <ol className="mt-2 space-y-2">{ep.path.relationships.map((relationship, index) => {
                  const source = sources.find(item => item.chunk_id === relationship.source_chunk_id && item.document_id === relationship.source_doc_id);
                  return <li key={index} className="text-xs text-slate-600 rounded-lg bg-white p-2 border border-slate-100">
                    <p>{relationship.source} → {relationship.type.replace(/_/g, ' ').toLowerCase()} → {relationship.target}</p>
                    {typeof relationship.confidence === 'number' && <p className="mt-1 text-[10px] text-slate-400">Extraction score: {Math.round(relationship.confidence * 100)}% · not a factual certainty score</p>}
                    {source ? <button type="button" className="text-emerald-700 mt-1 underline" onClick={() => onOpenSource?.(source)}>{source.source_id} · {source.document_name || 'Original passage'}{source.page_start ? ` · p.${source.page_start}` : ''}</button>
                      : <p className="text-[10px] text-slate-400 mt-1">Original passage not available in this response.</p>}
                  </li>;
                })}</ol>
              </details>
            </div>
          ))
        )}
      </div>

    </div>
  );
}
