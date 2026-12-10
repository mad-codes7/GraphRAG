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
  entity_count: number;
  relationship_count: number;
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
}

export interface EvidencePath {
  path_id: string;
  path: GraphPath;
}

export interface Subgraph {
  nodes: Node[];
  relationships: Relationship[];
  paths: GraphPath[];
}

export interface AnswerResponse {
  query: string;
  answer: string;
  claims: Claim[];
  sources: EvidenceSource[];
  evidence_paths: EvidencePath[];
  subgraph: Subgraph;
}
