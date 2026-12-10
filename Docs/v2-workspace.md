# Dynamic GraphRAG v2 — workspace foundation

Light Indigo/Cyan design, optional dark mode, six screens (Home, Assistant, Graph, Documents, Timeline, Compare). Uses real document and answer endpoints. The assistant displays independent queries in session history. Graph supports searchable 2D and existing 3D rendering. Comparison runs vector-only, graph-only and hybrid queries sequentially and records response time and cited evidence counts. Adaptive routing is a keyword heuristic. Timeline displays recorded document upload dates, not fact-validity history. Sidebar counts sum document extraction totals, not unique global entity counts.

Development: start the backend on port 8000, then cd frontend, npm ci, npm run dev. Vite proxies /api to the backend. Set VITE_API_BASE_URL for a separately hosted backend and configure its CORS.

Pending: temporal fact validity, revisions/deletion, conflict detection, source verification, streaming, accuracy benchmarks, full runtime verification. No CI/CD added.
