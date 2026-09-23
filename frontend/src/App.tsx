import React, { useState } from 'react';
import { Search, Loader2, AlertCircle, Maximize2, Minimize2 } from 'lucide-react';
import type { AnswerResponse } from './types';
import AnswerCard from './components/AnswerCard';
import EvidencePanel from './components/EvidencePanel';
import GraphVisualizer from './components/GraphVisualizer';

import DocumentManager from './components/DocumentManager';

function App() {
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AnswerResponse | null>(null);
  const [isGraphFullScreen, setIsGraphFullScreen] = useState(false);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;

    setLoading(true);
    setError(null);
    setResult(null);

    try {
      const res = await fetch('http://localhost:8000/api/v1/query/answer', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          question: query,
          top_k: 5,
          hops: 2
        }),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || `Server error: ${res.status}`);
      }

      const data: AnswerResponse = await res.json();
      setResult(data);
    } catch (err: any) {
      setError(err.message || 'An unexpected error occurred');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col items-center py-10 px-4 font-sans">
      <div className="w-full max-w-5xl">
        
        {/* Header & Search */}
        <div className="mb-8 text-center space-y-4">
          <h1 className="text-4xl font-extrabold text-slate-800 tracking-tight">
            Dynamic GraphRAG
          </h1>
          <p className="text-slate-500">Upload documents and ask any question to generate an explainable answer backed by the Knowledge Graph.</p>
        </div>

        <DocumentManager />
          
        <form onSubmit={handleSearch} className="max-w-2xl mx-auto mt-6 relative mb-12">
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g., Where did Einstein work and where is it located?"
              className="w-full pl-12 pr-4 py-4 rounded-full border border-slate-200 shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 text-lg transition-shadow"
            />
            <Search className="absolute left-4 top-1/2 -translate-y-1/2 text-slate-400" size={24} />
            <button
              type="submit"
              disabled={loading || !query.trim()}
              className="absolute right-2 top-1/2 -translate-y-1/2 bg-blue-600 hover:bg-blue-700 text-white px-6 py-2 rounded-full font-medium transition-colors disabled:opacity-50"
            >
              Ask
            </button>
          </form>

        {/* State Displays */}
        {loading && (
          <div className="flex flex-col items-center justify-center py-20 space-y-4 text-slate-500">
            <Loader2 className="animate-spin text-blue-500" size={48} />
            <p className="text-lg">Traversing the knowledge graph and generating answer...</p>
          </div>
        )}

        {error && (
          <div className="bg-red-50 border border-red-200 text-red-700 p-6 rounded-xl flex items-start space-x-3 mb-8">
            <AlertCircle className="flex-shrink-0 mt-0.5" />
            <div>
              <h3 className="font-semibold">Error</h3>
              <p>{error}</p>
            </div>
          </div>
        )}

        {/* Results Layout */}
        {result && (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            
            {/* Left Column: Answer & Evidence Panel */}
            <div className="lg:col-span-7 space-y-6 flex flex-col h-[800px]">
              {/* Answer Box */}
              <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-6 flex-shrink-0">
                <AnswerCard answer={result.answer} claims={result.claims} />
              </div>
              
              {/* Evidence Details (scrollable) */}
              <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-6 flex-1 overflow-y-auto">
                <EvidencePanel sources={result.sources} paths={result.evidence_paths} />
              </div>
            </div>

            {/* Right Column: Graph Visualizer */}
            <div className={
              isGraphFullScreen
                ? "fixed inset-0 z-50 bg-slate-900 flex flex-col"
                : "lg:col-span-5 bg-slate-900 rounded-2xl shadow-sm border border-slate-700 overflow-hidden h-[800px] flex flex-col"
            }>
              <div className="p-4 border-b border-slate-700 bg-slate-800 flex justify-between items-center">
                <h3 className="font-semibold text-slate-200">Retrieved Subgraph</h3>
                <button 
                  onClick={() => setIsGraphFullScreen(!isGraphFullScreen)}
                  className="p-1.5 text-slate-400 hover:text-slate-200 hover:bg-slate-700 rounded-lg transition-colors"
                  title={isGraphFullScreen ? "Exit Full Screen" : "Full Screen"}
                >
                  {isGraphFullScreen ? <Minimize2 size={18} /> : <Maximize2 size={18} />}
                </button>
              </div>
              <div className="flex-1 relative">
                <GraphVisualizer subgraph={result.subgraph} />
              </div>
            </div>

          </div>
        )}

      </div>
    </div>
  );
}

export default App;
