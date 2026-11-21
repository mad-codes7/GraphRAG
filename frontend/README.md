# Dynamic GraphRAG frontend

React/TypeScript/Vite interface for document chat, PDF citation previews, evidence inspection, document revisions, and graph exploration.

Use Node.js 22.18+ or 24+. Start the FastAPI backend at http://localhost:8000, then run from this directory:

```powershell
npm ci
npm run dev
```

Open the printed Vite URL (default http://localhost:8501). Backend CORS must allow that origin. API calls currently target http://localhost:8000 directly.

```powershell
npm run build
node --experimental-strip-types --test tests/*.test.mjs
```

See the [project README](../README.md) for configuration, Neo4j setup, persistence, features, and limitations.
