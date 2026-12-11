export interface Claim {
  text: string;
  evidence_ids: string[];
}

export interface Document {
  document_id: string;
  filename: string;
  status: string;
  uploaded_at: string;
  page_count: number;
  chunk_count: number;
  processed_chunks?: number;
  entity_count: number;
  relationship_count: number;
  error_message?: string | null;
  revision?: number;
  revision_count?: number;
  root_id?: string;
  reused_chunks?: number;
  source_url?: string | null;
}

export interface EvidenceSource {
  source_id: string;
  document_id: string;
  document_name: string | null;
  chunk_id: string;
  text: string;
  page_start: number | null;
  page_end: number | null;
  score: number | null;
}

export interface Node {
  name: string;
  type: string;
  [key: string]: any;
}

export interface Relationship {
  source: string;
  target: string;
  type: string;
  [key: string]: any;
}

export interface GraphPath {
  nodes: Node[];
  relationships: Relationship[];
  path_length?: number;
  hops?: number;
  score?: number | null;
}

export interface EvidencePath {
  path_id: string;
  path: GraphPath;
  source_ids?: string[];
  explanation?: string;
}

export interface Subgraph {
  nodes: Node[];
  relationships: Relationship[];
  paths: GraphPath[];
  entity_types?: string[];
  bridge_count?: number;
  document_names?: Record<string, string>;
}

export interface HealthResponse {
  status: string;
  version: string;
  timestamp: string;
  dependencies: {
    neo4j: string;
    chromadb: string;
    llm: string;
  };
  llm_info?: {
    provider: string;
    model: string;
  };
}

export interface ChatMessageItem {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  response?: AnswerResponse;
  error?: string;
  timestamp: string;
}

export interface ChatThread {
  id: string;
  title: string;
  messages: ChatMessageItem[];
  createdAt: string;
}

export interface AnswerResponse {
  query: string;
  answer: string;
  claims: Claim[];
  sources: EvidenceSource[];
  evidence_paths: EvidencePath[];
  subgraph: Subgraph;
  retrieval_trace?: Record<string, any>;
  elapsed_ms?: number;
  cache_hit?: boolean;
}

export interface DocumentRevision {
  document_id: string; revision: number; state: string; active: number;
  filename: string; previous_id?: string; created_at?: string;
}
