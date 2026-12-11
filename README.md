# Dynamic GraphRAG

Document-grounded chat combining vector search, BM25 keyword retrieval, and a Neo4j knowledge graph. Answers include citations, original PDF passages, and inspectable graph evidence.

## Features

- **Document chat:** local conversation history, follow-up context, document scoping, validated citations, and an evidence panel.
- **Original PDF previews:** white pages preserve the original layout, with supporting passages highlighted using PyMuPDF. Original files remain unchanged. Other source types use indexed passage previews.
- **Better retrieval:** vector/BM25 reciprocal rank fusion, ranked and bounded graph paths, and retrieval traces showing search queries, channel ranks, and timing.
- **Explainable reasoning:** claims link to sources and graph paths. Each hop retains document/chunk provenance, extraction confidence, and passage links. Scores represent retrieval/extraction signals, not correctness probabilities.
- **Dynamic updates:** document replacements, revision history, chunk comparisons, URL refresh, and restart recovery. The previous version remains searchable until its replacement completes; failed updates leave it active.
- **Faster repeat requests:** answer caching, shared retrieval clients, parallel vector/keyword lookup, extraction reuse for unchanged chunks, and shared work for identical concurrent requests.
- **Progress feedback:** server-sent events report retrieval, generation, and validation, followed by a complete citation-validated answer.
- **Graph exploration:** 3D/flat views, entity/document/community grouping, search, directed/undirected shortest paths, date filtering, locally saved views, and source previews. Open library graphs refresh every five seconds and follow published replacements.

## Requirements

- Python 3.11+ recommended (project minimum: 3.10).
- Node.js 22.18+ or 24+, with npm.
- Neo4j 5+, either an existing instance or the included Docker Compose service.
- An API key and available model for Gemini, OpenAI, or Groq generation/extraction.
- Gemini/OpenAI embeddings for semantic retrieval. Hashing embeddings are an offline, non-semantic fallback.

ChromaDB runs inside the backend; no separate Chroma server is needed.

## Setup

### 1. Clone and install

PowerShell:

```powershell
git clone https://github.com/mad-codes7/GraphRAG.git
cd GraphRAG
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install PyPDF2 python-docx
Copy-Item .env.example .env
```

PyPDF2 provides PDF text extraction; python-docx provides DOCX parsing. PyMuPDF, included in requirements.txt, renders PDF highlights. Also run `python -m pip install openai` if using OpenAI generation or embeddings.

On macOS/Linux, activate with `source .venv/bin/activate` and copy configuration with `cp .env.example .env`.

### 2. Configure environment

Edit `.env`. Replace example model names with models available to your provider account. Generation and embedding models are configured separately.

| Setting | Purpose |
| --- | --- |
| LLM_PROVIDER | gemini, openai, or groq |
| LLM_MODEL / LLM_API_KEY | Generation/extraction model and key |
| EMBEDDING_PROVIDER | gemini, openai, or hashing |
| EMBEDDING_MODEL / EMBEDDING_API_KEY | Embedding model and key; an empty embedding key can fall back to LLM_API_KEY |
| NEO4J_URI | Local default: bolt://localhost:7687 |
| NEO4J_USER / NEO4J_PASSWORD | Credentials matching the running database |
| NEO4J_DATABASE | Local default: neo4j |
| CHROMA_PERSIST_DIR | Local default: ./chroma_data |
| CORS_ORIGINS | JSON array, e.g. ["http://localhost:8501"] |
| DEFAULT_TOP_K / DEFAULT_K_HOPS | Retrieved chunk count and graph traversal depth |
| CHUNK_SIZE / CHUNK_OVERLAP | Ingestion chunking settings |
| MAX_FILE_SIZE_MB | Upload limit; default 50 MB |

The frontend calls http://localhost:8000 directly, so use backend port 8000. LLM credentials remain necessary for extraction/answers when hashing embeddings are selected.

Changing embedding providers/models can change vector dimensions. Use a separate Chroma directory/collection and re-ingest instead of mixing incompatible vectors.

### 3. Start Neo4j

From the repository root:

```powershell
docker compose --env-file .env -f docker/docker-compose.yml up -d
```

Wait for Neo4j to become healthy. Its [database browser](http://localhost:7474) is optional. Compose persists data in named Docker volumes. Skip this step when using an existing Neo4j instance.

### 4. Start the backend

Run from the repository root so environment and storage paths resolve consistently:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

- [API documentation](http://localhost:8000/docs)
- [Health endpoint](http://localhost:8000/api/v1/health)

### 5. Start the frontend

In another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open [localhost:8501](http://localhost:8501). If occupied, Vite may select another port; use its printed URL and add that origin to CORS_ORIGINS if necessary.

## Usage

1. Open **Knowledge Base**, upload PDF/TXT/Markdown/DOCX or ingest a URL, and wait for processing.
2. Select documents to restrict retrieval, or leave the scope empty to search the active knowledge base.
3. Ask a question. Open citations for source passages; inspect **Graph & Evidence** for graph paths and retrieval details.
4. Use **Upload new version**, **Refresh URL**, and **Version history** to manage updates and chunk comparisons.
5. Explore document/combined graphs, inspect edge sources, find paths, and save local views.

## Persistence and updates

| Location | Contents |
| --- | --- |
| data/uploads/ | Original files for citation previews |
| data/revisions.sqlite3 | Revision publication state and knowledge generation |
| data/extraction_cache/ | Extraction reuse for unchanged chunks |
| chroma_data/ (configurable) | Persistent embeddings |
| Neo4j / Docker volumes | Documents, chunks, entities, relationships |
| Browser local storage | Chat history and saved graph views |

Back up these stores together. Archived revisions retain originals/indexed chunks but are excluded from current retrieval. Existing answers retain their source snapshots. Pending uploads recover on restart when original files remain available.

Run **one backend process** for ingestion/recovery; this uses a process-local worker pool, not a distributed queue. Answer caching holds up to 128 entries for two minutes, keyed by settings, question, history, document scope, and knowledge generation. Publication/deletion invalidates earlier cached answers.

## API overview

All paths below use the `/api/v1` prefix. See /docs for schemas and the complete list.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | /health | API/storage health |
| GET | /documents/ | Active documents and processing status |
| POST | /documents/upload | Multipart upload; optional replaces_document_id query parameter |
| POST | /documents/ingest-url | URL ingestion/refresh |
| DELETE | /documents/{id} | Delete document/indexed data |
| GET | /documents/{id}/revisions | Revision history |
| GET | /documents/{id}/diff?other_document_id={older_id} | Compare chunks in a revision chain |
| GET | /documents/{id}/graph | Document graph |
| GET | /documents/graph/all | Combined graph, optionally scoped |
| POST | /query/answer | Complete validated answer and evidence |
| POST | /query/answer/stream | Progress events followed by complete validated answer |

## Validation

From the repository root:

```powershell
python -m pytest tests/unit -q
```

Frontend:

```powershell
cd frontend
npm run build
node --experimental-strip-types --test tests/*.test.mjs
```

Latest local validation: 180 backend unit tests, nine frontend tests, and the production build passed. Unit tests isolate revision/upload state and mock external providers. Integration tests require dedicated databases/storage; some clear database contents. Live answer accuracy and provider latency require separate evaluation with real credentials and labeled questions.

## Current scope

- PDF highlights require originals and matching extractable text. Scanned PDFs need OCR; encrypted/unusual layouts may not highlight reliably.
- Semantic retrieval depends on the embedding model and extracted evidence; hashing embeddings are not semantic.
- Path search covers the loaded graph. Communities use deterministic label propagation. Multiple values across documents are review signals, not automatic contradiction verdicts.
- SSE streams progress and the final validated answer, rather than individual LLM tokens.
- This documents the local React/FastAPI application. Production hosting needs authentication, API/network configuration, persistent storage, and deployment setup.

## Project layout

```text
backend/api/          FastAPI routes and health checks
backend/generation/   Answers, citation validation, PDF highlights
backend/ingestion/    Parsing, chunking, extraction, reuse
backend/retrieval/    Hybrid ranking and bounded graph retrieval
backend/storage/      Neo4j, ChromaDB, embeddings, revisions
backend/utils/        LLM clients, caching, logging, text helpers
frontend/src/         Chat, evidence, PDF viewers, graph explorer
frontend/tests/       Stream and graph exploration tests
tests/                Backend unit/integration tests
docker/               Local Neo4j Compose service
data/sample_docs/     Example text documents
```

## License

MIT
