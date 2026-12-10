# Render deployment

Use a single Docker web service on branch main, Dockerfile at the repository root, and port supplied by Render. No GitHub Actions or automatic deploys are required. The frontend and FastAPI use the same origin. `/_health` checks the web process and reports whether the frontend build exists; it does not verify Neo4j or LLM access.

For an actual cloud workspace set these environment variables securely in Render:

- WORKSPACE_PASSWORD: strong password for HTTP Basic auth (username workspace).
- NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD, NEO4J_DATABASE: external Neo4j database.
- LLM_PROVIDER, LLM_MODEL, LLM_API_KEY: valid provider/model/key.
- EMBEDDING_PROVIDER, EMBEDDING_MODEL, EMBEDDING_API_KEY: valid embedding provider and key.
- CHROMA_PERSIST_DIR: directory on a persistent disk if using a paid service.

Before configuration the public frontend renders but protected APIs return 503. Do not upload sensitive material. Free Render web service storage is ephemeral; vector data can disappear on restarts and become inconsistent with Neo4j. Use persistent storage before relying on durable ingestion. Neo4j and model credentials are not committed. No live deployment or full runtime test is implied by this configuration.
