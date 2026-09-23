# Dynamic GraphRAG

> Real-Time Knowledge Graph Integration for Accurate and Explainable Text Generation

A hybrid GraphRAG system that combines semantic vector retrieval with a dynamic knowledge graph to improve multi-hop reasoning, knowledge freshness, and explainability of LLM-generated answers.

## Quick Start

### Prerequisites

- Python 3.11+
- Neo4j 5+ (via Docker or local install)
- API key for Google Gemini or OpenAI

### Setup

```bash
# 1. Clone and enter the project
cd Dynmic_graphRAG

# 2. Create virtual environment
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # macOS/Linux

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
copy .env.example .env
# Edit .env with your API keys and Neo4j password

# 5. Start Neo4j (via Docker)
docker compose -f docker/docker-compose.yml up -d

# 6. Run the backend
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

# 7. Run the frontend (in a separate terminal)
cd frontend
npm install
npm run dev
```

### Running Tests

```bash
pytest -v
```

## Project Structure

```
Dynmic_graphRAG/
├── backend/          # FastAPI backend
│   ├── api/          # Route handlers
│   ├── config.py     # Environment configuration
│   ├── errors.py     # Error handling
│   ├── generation/   # LLM answer generation (Phase 4)
│   ├── ingestion/    # Document processing (Phase 1)
│   ├── main.py       # Application entry point
│   ├── models/       # Pydantic data models
│   ├── retrieval/    # Hybrid retrieval (Phase 3)
│   ├── storage/      # Neo4j + ChromaDB (Phase 2)
│   └── utils/        # Shared utilities
├── frontend/         # React + Vite UI frontend
├── tests/            # Test suite
├── docker/           # Docker Compose
└── Docs/             # Project specification
```

## Architecture

```
Raw Documents → Parser → Chunker → Entity Extractor → S-P-O Triplets
                                                           │
                                          ┌────────────────┴────────────────┐
                                          ▼                                 ▼
                                       Neo4j                            ChromaDB
                                   Knowledge Graph                   Vector Store
                                          │                                 │
                                          └────────────┬───────────────────┘
                                                       ▼
                                                Hybrid Retrieval
                                                       ▼
                                                  LLM Generation
                                                       ▼
                                              Answer + Evidence Path
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/health` | Service health check |
| `POST` | `/api/v1/ingest` | Upload and process document (Phase 2) |
| `POST` | `/api/v1/query` | Query the knowledge graph (Phase 3-4) |
| `GET` | `/api/v1/graph/*` | Graph exploration (Phase 2) |

## License

MIT
