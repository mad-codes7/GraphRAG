import React, { useState, useEffect, useRef } from 'react';
import {
  ArrowUp,
  Loader2,
  AlertCircle,
  Maximize2,
  Minimize2,
  SquarePen,
  Trash2,
  PanelLeft,
  Database,
  Network,
  FileText,
  X,
  Plus,
  Copy,
  Check,
  Sparkles,
  Sun,
  Moon,
} from 'lucide-react';
import type { ChatMessageItem, ChatThread, EvidenceSource, HealthResponse } from './types';
import AnswerCard from './components/AnswerCard';
import EvidencePanel from './components/EvidencePanel';
import GraphVisualizer from './components/GraphVisualizer';
import DocumentManager from './components/DocumentManager';
import DocumentViewer from './components/DocumentViewer';
import { requestAnswer } from './api/answers';

const STORAGE_KEY = 'graphrag_chat_threads_v1';

function createEmptyThread(): ChatThread {
  return {
    id: `chat_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
    title: 'New chat',
    messages: [],
    createdAt: new Date().toISOString(),
  };
}

function loadThreads(): ChatThread[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed) && parsed.length > 0) {
        return parsed;
      }
    }
  } catch {
    // ignore storage parse errors
  }
  return [createEmptyThread()];
}

function App() {
  const [threads, setThreads] = useState<ChatThread[]>(loadThreads);
  const [activeThreadId, setActiveThreadId] = useState<string>(() => loadThreads()[0].id);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [answerStage, setAnswerStage] = useState('starting');

  // Layout & Panels
  const [darkMode, setDarkMode] = useState(true);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [docsOpen, setDocsOpen] = useState(false);
  const [inspectorMsgId, setInspectorMsgId] = useState<string | null>(null);
  const [inspectorTab, setInspectorTab] = useState<'graph' | 'evidence' | 'document'>('graph');
  const [isGraphFullScreen, setIsGraphFullScreen] = useState(false);
  const [copiedMsgId, setCopiedMsgId] = useState<string | null>(null);
  const [activeCitationSource, setActiveCitationSource] = useState<EvidenceSource | null>(null);

  // Document-Scoped Q&A & Live Health
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);

  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const activeThread = threads.find(t => t.id === activeThreadId) || threads[0];
  const isEmptyChat = !activeThread || activeThread.messages.length === 0;

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(threads));
    } catch {
      // ignore storage quota errors
    }
  }, [threads]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [activeThread?.messages.length, loading]);

  useEffect(() => {
    const fetchHealth = async () => {
      try {
        const res = await fetch('http://localhost:8000/api/v1/health');
        if (res.ok) {
          const data: HealthResponse = await res.json();
          setHealth(data);
          setApiOnline(true);
        } else {
          setApiOnline(false);
        }
      } catch {
        setApiOnline(false);
      }
    };
    fetchHealth();
    const interval = setInterval(fetchHealth, 15000);
    return () => clearInterval(interval);
  }, []);

  const handleNewChat = () => {
    const newThread = createEmptyThread();
    setThreads(prev => [newThread, ...prev]);
    setActiveThreadId(newThread.id);
    setInspectorMsgId(null);
  };

  const handleDeleteThread = (threadId: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setThreads(prev => {
      const remaining = prev.filter(t => t.id !== threadId);
      if (remaining.length === 0) {
        const fresh = createEmptyThread();
        setActiveThreadId(fresh.id);
        setInspectorMsgId(null);
        return [fresh];
      }
      if (threadId === activeThreadId) {
        setActiveThreadId(remaining[0].id);
        setInspectorMsgId(null);
      }
      return remaining;
    });
  };

  const handleToggleDocSelection = (docId: string) => {
    setSelectedDocIds(prev =>
      prev.includes(docId) ? prev.filter(id => id !== docId) : [...prev, docId]
    );
  };

  const handleDocDeleted = (docId: string) => {
    setSelectedDocIds(prev => prev.filter(id => id !== docId));
  };

  const handleCopyAnswer = async (msgId: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedMsgId(msgId);
      setTimeout(() => setCopiedMsgId(null), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  const sendMessage = async (questionText: string) => {
    const trimmed = questionText.trim();
    if (!trimmed || loading || !activeThread) return;

    const userMsg: ChatMessageItem = {
      id: `msg_${Date.now()}_u`,
      role: 'user',
      content: trimmed,
      timestamp: new Date().toISOString(),
    };

    const historyPayload = activeThread.messages
      .filter(m => !m.error && m.content.trim())
      .slice(-6)
      .map(m => ({ role: m.role, content: m.content }));

    setThreads(prev =>
      prev.map(t =>
        t.id === activeThread.id
          ? {
              ...t,
              title: t.messages.length === 0 ? trimmed.slice(0, 38) + (trimmed.length > 38 ? '…' : '') : t.title,
              messages: [...t.messages, userMsg],
            }
          : t
      )
    );
    setInput('');
    setLoading(true);
    setAnswerStage('starting');

    try {
      const data = await requestAnswer({
          question: trimmed,
          top_k: 5,
          hops: 2,
          chat_history: historyPayload,
          ...(selectedDocIds.length > 0 ? { document_ids: selectedDocIds } : {}),
        }, setAnswerStage);
      const assistantMsg: ChatMessageItem = {
        id: `msg_${Date.now()}_a`,
        role: 'assistant',
        content: data.answer,
        response: data,
        timestamp: new Date().toISOString(),
      };

      setThreads(prev =>
        prev.map(t =>
          t.id === activeThread.id
            ? { ...t, messages: [...t.messages, assistantMsg] }
            : t
        )
      );

      if (data.answer !== 'this is irrelevant' && (data.subgraph.nodes.length > 0 || data.sources.length > 0)) {
        setInspectorMsgId(assistantMsg.id);
        setInspectorTab('graph');
      }
    } catch (err: any) {
      const errorMsg: ChatMessageItem = {
        id: `msg_${Date.now()}_err`,
        role: 'assistant',
        content: '',
        error: err.message || 'An unexpected error occurred',
        timestamp: new Date().toISOString(),
      };
      setThreads(prev =>
        prev.map(t =>
          t.id === activeThread.id
            ? { ...t, messages: [...t.messages, errorMsg] }
            : t
        )
      );
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    sendMessage(input);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage(input);
    }
  };

  const inspectedMessage = activeThread?.messages.find(m => m.id === inspectorMsgId && m.response);

  const renderComposer = (centered: boolean) => (
    <form onSubmit={handleSubmit} className={centered ? 'w-full max-w-2xl mx-auto' : 'w-full max-w-3xl mx-auto'}>
      <div
        className={`rounded-[28px] px-3 py-2 border transition-all ${
          darkMode
            ? 'bg-[#303030] border-white/10 focus-within:border-white/25 shadow-lg'
            : 'bg-[#f4f4f4] border-slate-200/80 focus-within:border-slate-300 focus-within:bg-white shadow-sm focus-within:shadow-md'
        }`}
      >
        <div className="flex items-end gap-2">
          <button
            type="button"
            onClick={() => setDocsOpen(true)}
            title="Upload or manage Knowledge Base documents"
            className={`p-2 rounded-full transition-colors flex-shrink-0 mb-0.5 ${
              darkMode
                ? 'text-neutral-300 hover:bg-white/10 hover:text-white'
                : 'text-slate-600 hover:bg-slate-200/70 hover:text-slate-900'
            }`}
          >
            <Plus size={18} />
          </button>

          <textarea
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask anything"
            className={`flex-1 bg-transparent py-2.5 text-[15px] focus:outline-none resize-none max-h-40 ${
              darkMode ? 'text-neutral-100 placeholder-neutral-400' : 'text-slate-900 placeholder-slate-500'
            }`}
          />

          <button
            type="submit"
            disabled={loading || !input.trim()}
            className={`p-2 rounded-full transition-colors flex-shrink-0 mb-0.5 ${
              darkMode
                ? 'bg-white text-black hover:bg-neutral-200 disabled:bg-neutral-600 disabled:text-neutral-400'
                : 'bg-slate-900 text-white hover:bg-slate-800 disabled:bg-slate-300 disabled:text-white'
            } disabled:cursor-not-allowed`}
            title="Send message"
          >
            {loading ? <Loader2 size={18} className="animate-spin" /> : <ArrowUp size={18} />}
          </button>
        </div>
      </div>
      {!centered && (
        <p className={`text-[11px] text-center mt-2 ${darkMode ? 'text-neutral-500' : 'text-slate-400'}`}>
          Answers are grounded in your Knowledge Graph &amp; Vector Store.
        </p>
      )}
    </form>
  );

  return (
    <div
      className={`h-screen w-screen flex overflow-hidden font-sans ${
        darkMode ? 'bg-[#212121] text-neutral-100' : 'bg-white text-slate-900'
      }`}
    >
      {/* Left Sidebar (Modern ChatGPT) */}
      {sidebarOpen && (
        <aside
          className={`w-64 flex flex-col flex-shrink-0 border-r ${
            darkMode ? 'bg-[#171717] border-white/5 text-neutral-200' : 'bg-[#f9f9f9] border-slate-200/70 text-slate-700'
          }`}
        >
          <div className="h-14 px-3 flex items-center justify-between">
            <button
              onClick={() => setSidebarOpen(false)}
              className={`p-2 rounded-lg transition-colors ${
                darkMode ? 'text-neutral-400 hover:bg-white/10 hover:text-white' : 'text-slate-500 hover:bg-slate-200/60 hover:text-slate-900'
              }`}
              title="Close sidebar"
            >
              <PanelLeft size={18} />
            </button>
            <button
              onClick={handleNewChat}
              className={`p-2 rounded-lg transition-colors ${
                darkMode ? 'text-neutral-400 hover:bg-white/10 hover:text-white' : 'text-slate-600 hover:bg-slate-200/60 hover:text-slate-900'
              }`}
              title="New chat"
            >
              <SquarePen size={18} />
            </button>
          </div>

          <div className="px-2 pb-2">
            <button
              onClick={handleNewChat}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-sm font-medium transition-colors ${
                darkMode ? 'hover:bg-white/10 text-neutral-100' : 'hover:bg-slate-200/60 text-slate-800'
              }`}
            >
              <div
                className={`w-6 h-6 rounded-full flex items-center justify-center ${
                  darkMode ? 'bg-white text-black' : 'bg-slate-900 text-white'
                }`}
              >
                <Sparkles size={13} />
              </div>
              <span>New chat</span>
            </button>
          </div>

          <div className="flex-1 overflow-y-auto px-2 space-y-0.5">
            <div className={`px-3 py-1.5 text-[11px] font-medium ${darkMode ? 'text-neutral-500' : 'text-slate-400'}`}>
              Chats
            </div>
            {threads.map(thread => {
              const isActive = thread.id === activeThread?.id;
              return (
                <div
                  key={thread.id}
                  onClick={() => {
                    setActiveThreadId(thread.id);
                    const lastWithResp = [...thread.messages]
                      .reverse()
                      .find(m => m.response && m.response.answer !== 'this is irrelevant');
                    setInspectorMsgId(lastWithResp ? lastWithResp.id : null);
                  }}
                  className={`group flex items-center justify-between px-3 py-2 rounded-xl text-sm cursor-pointer transition-colors ${
                    isActive
                      ? darkMode
                        ? 'bg-[#2f2f2f] text-white font-medium'
                        : 'bg-slate-200/70 text-slate-900 font-medium'
                      : darkMode
                      ? 'text-neutral-400 hover:bg-white/5 hover:text-neutral-200'
                      : 'text-slate-600 hover:bg-slate-200/40 hover:text-slate-900'
                  }`}
                >
                  <span className="truncate pr-2">{thread.title}</span>
                  <button
                    onClick={(e) => handleDeleteThread(thread.id, e)}
                    title="Delete chat"
                    className="opacity-0 group-hover:opacity-100 p-1 text-neutral-400 hover:text-red-400 transition-opacity flex-shrink-0"
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              );
            })}
          </div>

          {/* Subtle System Status Footer */}
          <div
            className={`p-3 border-t text-[11px] space-y-1.5 ${
              darkMode ? 'border-white/5 text-neutral-400' : 'border-slate-200/70 text-slate-500'
            }`}
          >
            <div className="flex items-center justify-between">
              <span>API</span>
              <span className={apiOnline ? 'text-emerald-400 font-medium' : 'text-red-400 font-medium'}>
                {apiOnline === true ? '● Online' : apiOnline === false ? '● Offline' : '● Checking'}
              </span>
            </div>
            {health && (
              <>
                <div className="flex items-center justify-between">
                  <span>Neo4j</span>
                  <span className={health.dependencies.neo4j === 'connected' ? 'text-emerald-400 font-medium' : 'text-red-400 font-medium'}>
                    {health.dependencies.neo4j === 'connected' ? '● Connected' : '● Offline'}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span>ChromaDB</span>
                  <span className={health.dependencies.chromadb === 'connected' ? 'text-emerald-400 font-medium' : 'text-red-400 font-medium'}>
                    {health.dependencies.chromadb === 'connected' ? '● Ready' : '● Offline'}
                  </span>
                </div>
              </>
            )}
          </div>
        </aside>
      )}

      {/* Main Chat Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Minimal Top Bar */}
        <header className="h-14 px-4 flex items-center justify-between flex-shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            {!sidebarOpen && (
              <>
                <button
                  onClick={() => setSidebarOpen(true)}
                  className={`p-2 rounded-lg transition-colors ${
                    darkMode ? 'text-neutral-400 hover:bg-white/10 hover:text-white' : 'text-slate-500 hover:bg-slate-100 hover:text-slate-900'
                  }`}
                  title="Open sidebar"
                >
                  <PanelLeft size={18} />
                </button>
                <button
                  onClick={handleNewChat}
                  className={`p-2 rounded-lg transition-colors ${
                    darkMode ? 'text-neutral-400 hover:bg-white/10 hover:text-white' : 'text-slate-500 hover:bg-slate-100 hover:text-slate-900'
                  }`}
                  title="New chat"
                >
                  <SquarePen size={18} />
                </button>
              </>
            )}

            <div className="flex items-center gap-2 px-2 py-1 rounded-xl">
              <span className={`font-semibold text-[15px] ${darkMode ? 'text-neutral-100' : 'text-slate-800'}`}>
                Dynamic GraphRAG
              </span>
              {health?.llm_info?.model && (
                <span className={`text-xs hidden sm:inline ${darkMode ? 'text-neutral-400' : 'text-slate-400'}`}>
                  {health.llm_info.model}
                </span>
              )}
            </div>

            {selectedDocIds.length > 0 && (
              <span className="hidden sm:inline-flex items-center gap-1.5 bg-blue-500/15 text-blue-400 px-2.5 py-1 rounded-full text-xs font-medium border border-blue-500/30">
                Scoped to {selectedDocIds.length} {selectedDocIds.length === 1 ? 'doc' : 'docs'}
                <button onClick={() => setSelectedDocIds([])} className="underline ml-1">
                  Clear
                </button>
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => setDarkMode(prev => !prev)}
              className={`p-2 rounded-full transition-colors ${
                darkMode ? 'text-neutral-400 hover:bg-white/10 hover:text-white' : 'text-slate-500 hover:bg-slate-100 hover:text-slate-900'
              }`}
              title={darkMode ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
            >
              {darkMode ? <Sun size={17} /> : <Moon size={17} />}
            </button>

            <button
              onClick={() => setDocsOpen(true)}
              className={`flex items-center gap-2 px-3.5 py-1.5 rounded-full text-xs font-medium border transition-colors ${
                darkMode
                  ? 'bg-[#2f2f2f] text-neutral-100 border-white/10 hover:bg-[#3a3a3a]'
                  : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
              }`}
            >
              <Database size={14} />
              <span>Knowledge Base</span>
            </button>
          </div>
        </header>

        {/* Chat Body */}
        {isEmptyChat ? (
          <main className="flex-1 flex flex-col items-center justify-center px-4 pb-16">
            <div className="w-full max-w-2xl space-y-6 text-center">
              <h2 className={`text-3xl font-semibold tracking-tight ${darkMode ? 'text-white' : 'text-slate-900'}`}>
                What can I help with?
              </h2>

              {renderComposer(true)}

              <div className="flex flex-wrap justify-center gap-2 pt-1">
                {[
                  'Summarize key entities & relationships',
                  'Where did Einstein work and where is it located?',
                  'What are the main rules mentioned?',
                ].map(example => (
                  <button
                    key={example}
                    onClick={() => sendMessage(example)}
                    className={`text-xs px-3.5 py-2 rounded-full border transition-colors ${
                      darkMode
                        ? 'bg-[#2a2a2a] hover:bg-[#353535] text-neutral-300 border-white/10'
                        : 'bg-white hover:bg-slate-100 text-slate-600 border-slate-200'
                    }`}
                  >
                    {example}
                  </button>
                ))}
              </div>
            </div>
          </main>
        ) : (
          <>
            <main className="flex-1 overflow-y-auto px-4 py-4">
              <div className="max-w-3xl mx-auto space-y-7 pb-6">
                {activeThread?.messages.map(msg => (
                  <div key={msg.id} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                    {msg.role === 'user' ? (
                      <div
                        className={`max-w-[75%] px-5 py-3 rounded-3xl text-[15px] leading-relaxed whitespace-pre-wrap ${
                          darkMode ? 'bg-[#303030] text-neutral-100' : 'bg-[#f4f4f4] text-slate-900'
                        }`}
                      >
                        {msg.content}
                      </div>
                    ) : msg.error ? (
                      <div className="w-full bg-red-500/10 border border-red-500/30 text-red-400 p-4 rounded-2xl flex items-start gap-3 text-sm">
                        <AlertCircle className="flex-shrink-0 mt-0.5" size={18} />
                        <div>
                          <div className="font-semibold">Error</div>
                          <div>{msg.error}</div>
                        </div>
                      </div>
                    ) : msg.response ? (
                      <div className="w-full flex items-start gap-3.5">
                        <div
                          className={`w-7 h-7 rounded-full border flex items-center justify-center flex-shrink-0 mt-0.5 ${
                            darkMode ? 'border-white/15 bg-[#2a2a2a] text-neutral-200' : 'border-slate-200 bg-white text-slate-700 shadow-sm'
                          }`}
                        >
                          <Sparkles size={14} />
                        </div>

                        <div className="flex-1 min-w-0 space-y-3">
                          <AnswerCard
                            answer={msg.response.answer}
                            claims={msg.response.claims}
                            darkMode={darkMode}
                            onCitationClick={(eid) => {
                              setInspectorMsgId(msg.id);
                              const matchedSource = msg.response?.sources.find(s => s.source_id === eid);
                              if (matchedSource) {
                                setActiveCitationSource(matchedSource);
                                setInspectorTab('document');
                              } else {
                                setInspectorTab('evidence');
                              }
                            }}
                          />

                          <div className="flex flex-wrap items-center gap-2 pt-1">
                            <button
                              onClick={() => handleCopyAnswer(msg.id, msg.response!.answer)}
                              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs transition-colors ${
                                darkMode
                                  ? 'text-neutral-400 hover:text-white hover:bg-white/10'
                                  : 'text-slate-500 hover:text-slate-800 hover:bg-slate-100'
                              }`}
                              title="Copy answer"
                            >
                              {copiedMsgId === msg.id ? <Check size={13} className="text-emerald-500" /> : <Copy size={13} />}
                              <span>{copiedMsgId === msg.id ? 'Copied' : 'Copy'}</span>
                            </button>

                            {typeof msg.response.elapsed_ms === 'number' && <span className="text-[10px] text-slate-500">{(msg.response.elapsed_ms / 1000).toFixed(1)}s{msg.response.cache_hit ? ' · cached' : ''}</span>}
                            {msg.response.answer !== 'this is irrelevant' && (
                              <button
                                onClick={() => {
                                  setInspectorMsgId(msg.id);
                                  setInspectorTab('graph');
                                }}
                                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium border transition-colors ${
                                  inspectorMsgId === msg.id
                                    ? darkMode
                                      ? 'bg-white text-black border-white'
                                      : 'bg-slate-900 text-white border-slate-900'
                                    : darkMode
                                    ? 'bg-[#2a2a2a] text-neutral-200 border-white/10 hover:bg-[#353535]'
                                    : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-100'
                                }`}
                              >
                                <Network size={13} />
                                <span>
                                  Graph &amp; Evidence ({msg.response.subgraph.nodes.length} nodes · {msg.response.sources.length} sources)
                                </span>
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    ) : null}
                  </div>
                ))}

                {loading && (
                  <div className="flex items-start gap-3.5">
                    <div
                      className={`w-7 h-7 rounded-full border flex items-center justify-center flex-shrink-0 ${
                        darkMode ? 'border-white/15 bg-[#2a2a2a] text-neutral-200' : 'border-slate-200 bg-white text-slate-700 shadow-sm'
                      }`}
                    >
                      <Loader2 size={14} className="animate-spin" />
                    </div>
                    <div className={`text-sm pt-1 ${darkMode ? 'text-neutral-400' : 'text-slate-500'}`}>
                      {({ starting: 'Starting your search...', retrieval: 'Searching documents and graph paths...', generation: 'Composing an evidence-based answer...', validation: 'Checking citations...', cache: 'Loading the verified cached answer...' } as Record<string, string>)[answerStage] || 'Working on your answer...'}
                    </div>
                  </div>
                )}
                <div ref={messagesEndRef} />
              </div>
            </main>

            <footer className="px-4 pb-4 pt-2 flex-shrink-0">
              {renderComposer(false)}
            </footer>
          </>
        )}
      </div>

      {/* Knowledge Base Modal Overlay (never squishes the chat) */}
      {docsOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setDocsOpen(false)}
        >
          <div
            className="w-full max-w-5xl max-h-[85vh] bg-white text-slate-900 rounded-2xl shadow-2xl overflow-hidden flex flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50">
              <div className="flex items-center gap-2 font-semibold text-slate-800">
                <Database size={18} className="text-blue-600" />
                <span>Knowledge Base &amp; Document Scope</span>
              </div>
              <button
                onClick={() => setDocsOpen(false)}
                className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-200 hover:text-slate-800 transition-colors"
              >
                <X size={18} />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-6">
              <DocumentManager
                onDocReplaced={(previous, next) => setSelectedDocIds(ids => ids.map(id => id === previous ? next : id))}
                selectedDocIds={selectedDocIds}
                onToggleDocSelection={handleToggleDocSelection}
                onClearDocSelection={() => setSelectedDocIds([])}
                onDocDeleted={handleDocDeleted}
              />
            </div>
          </div>
        </div>
      )}

      {/* ChatGPT Canvas-Style Right Inspector */}
      {inspectedMessage?.response && (
        <aside
          className={
            isGraphFullScreen
              ? 'fixed inset-0 z-50 bg-[#171717] flex flex-col'
              : `${
                  inspectorTab === 'document'
                    ? 'w-[46vw] min-w-[420px] max-w-[740px]'
                    : 'w-[420px] xl:w-[480px]'
                } border-l flex flex-col flex-shrink-0 transition-all ${
                  darkMode ? 'border-white/10 bg-[#171717]' : 'border-slate-200/80 bg-white'
                }`
          }
        >
          {inspectorTab === 'document' ? (
            <div className="h-full flex flex-col">
              <DocumentViewer
                key={inspectedMessage.id}
                question={inspectedMessage.response.query}
                claims={inspectedMessage.response.claims}
                answer={inspectedMessage.response.answer}
                source={
                  inspectedMessage.response.sources.find(s =>
                    s.chunk_id === activeCitationSource?.chunk_id && s.document_id === activeCitationSource?.document_id
                  ) ||
                  inspectedMessage.response.sources[0] ||
                  null
                }
                sources={inspectedMessage.response.sources}
                onSelectSource={(s) => setActiveCitationSource(s)}
                darkMode={darkMode}
                isFullScreen={isGraphFullScreen}
                onToggleFullScreen={() => setIsGraphFullScreen(prev => !prev)}
                onClose={() => {
                  setIsGraphFullScreen(false);
                  setInspectorMsgId(null);
                }}
              />
            </div>
          ) : (
            <>
              <div
                className={`h-14 px-4 border-b flex items-center justify-between flex-shrink-0 ${
                  isGraphFullScreen || darkMode
                    ? 'bg-[#171717] border-white/10 text-neutral-200'
                    : 'bg-[#f9f9f9] border-slate-200/80 text-slate-800'
                }`}
              >
                <div className={`flex items-center gap-1 p-1 rounded-xl ${darkMode || isGraphFullScreen ? 'bg-white/10' : 'bg-slate-200/70'}`}>
                  <button
                    onClick={() => setInspectorTab('graph')}
                    className={`flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-medium transition-colors ${
                      inspectorTab === 'graph'
                        ? darkMode || isGraphFullScreen
                          ? 'bg-[#2f2f2f] text-white shadow-sm'
                          : 'bg-white text-slate-900 shadow-sm'
                        : darkMode || isGraphFullScreen
                        ? 'text-neutral-400 hover:text-white'
                        : 'text-slate-600 hover:text-slate-900'
                    }`}
                  >
                    <Network size={14} /> Subgraph
                  </button>
                  <button
                    onClick={() => setInspectorTab('evidence')}
                    className={`flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-medium transition-colors ${
                      inspectorTab === 'evidence'
                        ? darkMode || isGraphFullScreen
                          ? 'bg-[#2f2f2f] text-white shadow-sm'
                          : 'bg-white text-slate-900 shadow-sm'
                        : darkMode || isGraphFullScreen
                        ? 'text-neutral-400 hover:text-white'
                        : 'text-slate-600 hover:text-slate-900'
                    }`}
                  >
                    <FileText size={14} /> Evidence
                  </button>
                  <button
                    onClick={() => {
                      if (!activeCitationSource && inspectedMessage.response!.sources.length > 0) {
                        setActiveCitationSource(inspectedMessage.response!.sources[0]);
                      }
                      setInspectorTab('document');
                    }}
                    className={`flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-medium transition-colors ${
                      darkMode || isGraphFullScreen
                        ? 'text-neutral-400 hover:text-white'
                        : 'text-slate-600 hover:text-slate-900'
                    }`}
                  >
                    <FileText size={14} /> Document
                  </button>
                </div>

                <div className="flex items-center gap-1">
                  {inspectorTab === 'graph' && (
                    <button
                      onClick={() => setIsGraphFullScreen(prev => !prev)}
                      className="p-1.5 rounded-lg text-neutral-400 hover:text-white hover:bg-white/10 transition-colors"
                      title={isGraphFullScreen ? 'Exit Full Screen' : 'Full Screen'}
                    >
                      {isGraphFullScreen ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
                    </button>
                  )}
                  <button
                    onClick={() => {
                      setIsGraphFullScreen(false);
                      setInspectorMsgId(null);
                    }}
                    className="p-1.5 rounded-lg text-neutral-400 hover:text-red-400 hover:bg-red-500/10 transition-colors"
                    title="Close inspector"
                  >
                    <X size={16} />
                  </button>
                </div>
              </div>

              <div className="flex-1 overflow-y-auto relative">
                {inspectorTab === 'graph' ? (
                  <div className="h-full w-full bg-slate-900">
                    <GraphVisualizer subgraph={inspectedMessage.response.subgraph} />
                  </div>
                ) : (
                  <div className="p-4 bg-white text-slate-900 min-h-full">
                    <EvidencePanel
                        trace={inspectedMessage.response.retrieval_trace}
                      sources={inspectedMessage.response.sources}
                      paths={inspectedMessage.response.evidence_paths}
                      onOpenSource={(source) => {
                        setActiveCitationSource(source);
                        setInspectorTab('document');
                      }}
                    />
                  </div>
                )}
              </div>
            </>
          )}
        </aside>
      )}
    </div>
  );
}

export default App;
