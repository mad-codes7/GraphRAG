import React from 'react';
import { FileText, Share2, Network } from 'lucide-react';
import type { EvidenceSource, EvidencePath } from '../types';

interface EvidencePanelProps {
  sources: EvidenceSource[];
  paths: EvidencePath[];
}

export default function EvidencePanel({ sources, paths }: EvidencePanelProps) {
  return (
    <div className="space-y-8">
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
                {source.score !== null && (
                  <span className="text-xs text-slate-400 font-mono">Score: {source.score.toFixed(3)}</span>
                )}
              </div>
              <p className="text-slate-700 text-sm italic">"{source.text}"</p>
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
              <div className="flex flex-wrap items-center gap-2 text-sm text-slate-700">
                {ep.path.nodes.map((node, i) => (
                  <React.Fragment key={i}>
                    <div className="px-3 py-1.5 bg-white border border-slate-300 rounded-md shadow-sm font-medium">
                      {node.name}
                    </div>
                    {i < ep.path.relationships.length && (
                      <div className="flex items-center text-purple-600 px-1 font-mono text-xs">
                        <span className="text-slate-300 mr-1">-</span>
                        <Share2 size={12} className="mr-1" />
                        [{ep.path.relationships[i].type}]
                        <span className="text-slate-300 ml-1">→</span>
                      </div>
                    )}
                  </React.Fragment>
                ))}
              </div>
            </div>
          ))
        )}
      </div>

    </div>
  );
}
