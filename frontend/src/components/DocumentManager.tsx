import React, { useState, useEffect } from 'react';
import { Upload, FileText, CheckCircle, XCircle, Clock, Database, Layers, Network, X } from 'lucide-react';
import type { Document, Subgraph } from '../types';
import GraphVisualizer from './GraphVisualizer';

export default function DocumentManager() {
  const [documents, setDocuments] = useState<Document[]>([]);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  
  // State for viewing full document graph
  const [activeGraphDoc, setActiveGraphDoc] = useState<{ id: string, name: string } | null>(null);
  const [fullGraph, setFullGraph] = useState<Subgraph | null>(null);
  const [loadingGraph, setLoadingGraph] = useState(false);

  const fetchDocuments = async () => {
    try {
      const res = await fetch('http://localhost:8000/api/v1/documents/');
      if (res.ok) {
        const data = await res.json();
        setDocuments(data);
      }
    } catch (e) {
      console.error("Failed to fetch documents", e);
    }
  };

  useEffect(() => {
    fetchDocuments();
    const interval = setInterval(fetchDocuments, 5000);
    return () => clearInterval(interval);
  }, []);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    setError(null);
    const formData = new FormData();
    formData.append('file', file);

    try {
      const res = await fetch('http://localhost:8000/api/v1/documents/upload', {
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

  const handleViewGraph = async (docId: string, docName: string) => {
    setActiveGraphDoc({ id: docId, name: docName });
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

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-6 mb-8 relative">
      
      {/* Full Graph Modal */}
      {activeGraphDoc && (
        <div className="fixed inset-0 z-50 bg-slate-900/90 backdrop-blur-sm flex flex-col p-4 md:p-8">
          <div className="bg-slate-800 rounded-t-2xl border border-slate-700 p-4 flex justify-between items-center shadow-lg z-10">
            <div>
              <h2 className="text-xl font-bold text-white flex items-center gap-2">
                <Network className="text-blue-400" /> Full Knowledge Graph
              </h2>
              <p className="text-slate-400 text-sm mt-1">{activeGraphDoc.name}</p>
            </div>
            <button 
              onClick={() => setActiveGraphDoc(null)}
              className="p-2 bg-slate-700 hover:bg-red-500 hover:text-white text-slate-300 rounded-full transition-colors"
            >
              <X size={20} />
            </button>
          </div>
          
          <div className="flex-1 bg-slate-950 border-x border-b border-slate-700 rounded-b-2xl overflow-hidden relative shadow-2xl">
            {loadingGraph ? (
              <div className="absolute inset-0 flex flex-col items-center justify-center text-slate-400">
                <Clock size={40} className="animate-spin text-blue-500 mb-4" />
                <p>Loading full document graph...</p>
              </div>
            ) : fullGraph ? (
              <GraphVisualizer subgraph={fullGraph} />
            ) : (
              <div className="absolute inset-0 flex items-center justify-center text-red-400">
                Failed to load graph data.
              </div>
            )}
          </div>
        </div>
      )}

      <div className="flex justify-between items-center mb-6">
        <h2 className="text-xl font-bold text-slate-800 flex items-center">
          <Database className="mr-2 text-blue-500" /> Knowledge Base Documents
        </h2>
        
        <div className="relative">
          <input
            type="file"
            accept=".pdf"
            onChange={handleFileUpload}
            disabled={uploading}
            className="absolute inset-0 w-full h-full opacity-0 cursor-pointer disabled:cursor-not-allowed"
          />
          <button 
            disabled={uploading}
            className="flex items-center space-x-2 bg-blue-50 text-blue-700 hover:bg-blue-100 px-4 py-2 rounded-lg font-medium transition-colors disabled:opacity-50"
          >
            {uploading ? <Clock className="animate-spin" size={18} /> : <Upload size={18} />}
            <span>{uploading ? 'Processing...' : 'Upload PDF'}</span>
          </button>
        </div>
      </div>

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
          {documents.map(doc => (
            <div key={doc.document_id} className="border border-slate-100 rounded-xl p-4 bg-slate-50 relative overflow-hidden group hover:border-blue-200 transition-colors flex flex-col justify-between">
              <div>
                <div className={`absolute top-0 left-0 w-1 h-full ${doc.status === 'completed' ? 'bg-emerald-500' : doc.status === 'failed' ? 'bg-red-500' : 'bg-amber-500'}`}></div>
                <div className="flex items-start justify-between mb-3">
                  <div className="flex items-center text-slate-700 font-medium truncate pr-2">
                    <FileText size={16} className="mr-2 flex-shrink-0 text-slate-400" />
                    <span className="truncate" title={doc.filename}>{doc.filename}</span>
                  </div>
                  {doc.status === 'completed' && <CheckCircle size={16} className="text-emerald-500 flex-shrink-0" />}
                  {doc.status === 'processing' && <Clock size={16} className="text-amber-500 animate-pulse flex-shrink-0" />}
                  {doc.status === 'failed' && <XCircle size={16} className="text-red-500 flex-shrink-0" />}
                </div>
                
                <div className="grid grid-cols-2 gap-2 text-xs text-slate-500 mt-4 mb-4">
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
              {doc.status === 'completed' && doc.entity_count > 0 && (
                <button 
                  onClick={() => handleViewGraph(doc.document_id, doc.filename)}
                  className="w-full flex items-center justify-center gap-2 bg-white hover:bg-blue-50 text-blue-600 border border-blue-100 py-2 rounded-lg text-sm font-medium transition-colors mt-auto"
                >
                  <Network size={16} /> View Full Graph
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
