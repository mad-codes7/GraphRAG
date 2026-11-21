"""
Unit tests for:
1. Multi-format & URL ingestion (html_to_text, upload .txt/.md, /ingest-url)
2. Combined multi-document graph endpoint (/documents/graph/all)
3. Live system health check (/health)
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient

from backend.ingestion.parser import html_to_text
from backend.main import create_app


def test_html_to_text_strips_scripts_and_tags() -> None:
    raw = """
    <html>
      <head><style>body { color: red; }</style><script>alert('x')</script></head>
      <body><h1>GraphRAG &amp; AI</h1><p>Hello <b>world</b>.</p></body>
    </html>
    """
    cleaned = html_to_text(raw)
    assert "alert" not in cleaned
    assert "color: red" not in cleaned
    assert "GraphRAG & AI" in cleaned
    assert "Hello world ." in cleaned or "Hello world." in cleaned


def test_upload_accepts_txt_and_md_and_rejects_exe() -> None:
    app = create_app()
    client = TestClient(app)

    with patch("backend.api.routes.documents.Neo4jClient"), \
         patch("backend.api.routes.documents.Neo4jRepository") as mock_neo4j_cls, \
         patch("backend.api.routes.documents.process_document_task"):

        neo4j_inst = mock_neo4j_cls.return_value
        neo4j_inst.get_document_by_id.return_value = None

        res_txt = client.post(
            "/api/v1/documents/upload",
            files={"file": ("notes.txt", b"Hello GraphRAG notes", "text/plain")},
        )
        assert res_txt.status_code == 200
        assert res_txt.json()["status"] == "processing"
        assert res_txt.json()["filename"] == "notes.txt"

        res_md = client.post(
            "/api/v1/documents/upload",
            files={"file": ("readme.md", b"# Heading\nContent", "text/markdown")},
        )
        assert res_md.status_code == 200
        assert res_md.json()["status"] == "processing"

        res_bad = client.post(
            "/api/v1/documents/upload",
            files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
        )
        assert res_bad.status_code == 400
        assert "Unsupported file type" in res_bad.json()["detail"]


def test_ingest_url_validation_and_success() -> None:
    app = create_app()
    client = TestClient(app)

    res_bad = client.post("/api/v1/documents/ingest-url", json={"url": "ftp://example.com"})
    assert res_bad.status_code == 400

    mock_resp = MagicMock()
    mock_resp.text = "<html><body><h1>Article</h1><p>Alice works at Acme.</p></body></html>"
    mock_resp.headers = {"content-type": "text/html"}
    mock_resp.raise_for_status = MagicMock()

    mock_async_client = AsyncMock()
    mock_async_client.__aenter__.return_value.get = AsyncMock(return_value=mock_resp)

    with patch("backend.api.routes.documents.httpx.AsyncClient", return_value=mock_async_client), \
         patch("backend.api.routes.documents.Neo4jClient"), \
         patch("backend.api.routes.documents.Neo4jRepository") as mock_neo4j_cls, \
         patch("backend.api.routes.documents.process_document_task"):

        mock_neo4j_cls.return_value.get_document_by_id.return_value = None

        res_ok = client.post("/api/v1/documents/ingest-url", json={"url": "https://example.com/article"})
        assert res_ok.status_code == 200
        body = res_ok.json()
        assert body["status"] == "processing"
        assert body["filename"] == "example.com/article"
        assert body["document_id"].startswith("doc_")


def test_get_all_documents_graph_forwards_filters() -> None:
    app = create_app()
    client = TestClient(app)

    expected = {
        "nodes": [{"name": "Alice", "type": "PERSON", "is_bridge": True, "source_doc_ids": ["d1", "d2"]}],
        "relationships": [],
        "entity_types": ["PERSON"],
        "bridge_count": 1,
    }

    with patch("backend.api.routes.documents.Neo4jClient"), \
         patch("backend.api.routes.documents.Neo4jRepository") as mock_neo4j_cls:
        mock_neo4j_cls.return_value.get_all_documents_subgraph.return_value = expected

        res = client.get("/api/v1/documents/graph/all?limit=150&document_ids=d1,d2&entity_type=PERSON")
        assert res.status_code == 200
        assert res.json() == expected
        mock_neo4j_cls.return_value.get_all_documents_subgraph.assert_called_once_with(
            limit=150,
            document_ids=["d1", "d2"],
            entity_type="PERSON",
        )


def test_health_endpoint_reports_live_dependencies() -> None:
    app = create_app()
    client = TestClient(app)

    with patch("backend.api.health._check_neo4j", return_value="connected"), \
         patch("backend.api.health._check_chromadb", return_value="connected"):
        res = client.get("/api/v1/health")
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "healthy"
        assert data["dependencies"]["neo4j"] == "connected"
        assert data["dependencies"]["chromadb"] == "connected"
        assert "llm_info" in data


def test_get_document_file_inline_and_404(tmp_path, monkeypatch) -> None:
    import backend.api.routes.documents as docs_mod

    monkeypatch.setattr(docs_mod, "UPLOADS_DIR", tmp_path)
    pdf_file = tmp_path / "doc_123.pdf"
    pdf_file.write_bytes(b"%PDF-1.4 sample")

    app = create_app()
    client = TestClient(app)

    with patch("backend.api.routes.documents.Neo4jClient"), \
         patch("backend.api.routes.documents.Neo4jRepository") as mock_neo4j_cls:
        mock_neo4j_cls.return_value.get_document_by_id.return_value = {
            "id": "doc_123",
            "filename": "Rulebook.pdf",
        }

        res = client.get("/api/v1/documents/doc_123/file")
        assert res.status_code == 200
        assert res.content == b"%PDF-1.4 sample"
        assert "inline" in res.headers.get("content-disposition", "")

        res_missing = client.get("/api/v1/documents/doc_missing/file")
        assert res_missing.status_code == 404


def test_reupload_restores_original_pdf_without_reindexing(tmp_path, monkeypatch) -> None:
    import asyncio
    import hashlib
    from io import BytesIO
    from fastapi import BackgroundTasks, UploadFile
    from backend.config import Settings
    import backend.api.routes.documents as docs_mod

    monkeypatch.setattr(docs_mod, "UPLOADS_DIR", tmp_path)
    content = b"%PDF-1.4 original document bytes"
    doc_id = f"doc_{hashlib.sha256(content).hexdigest()[:16]}"
    background_tasks = BackgroundTasks()
    settings = Settings()

    with patch.object(docs_mod, "Neo4jClient"), \
         patch.object(docs_mod, "Neo4jRepository") as repo_cls, \
         patch.object(docs_mod, "process_document_task") as process:
        repo_cls.return_value.get_document_by_id.return_value = {
            "document_id": doc_id, "filename": "Rulebook2.pdf", "status": "completed",
        }
        response = asyncio.run(docs_mod.upload_document(
            background_tasks,
            UploadFile(filename="Rulebook2.pdf", file=BytesIO(content)),
            settings,
        ))
        assert response["status"] == "completed"
        assert (tmp_path / f"{doc_id}.pdf").read_bytes() == content
        assert not background_tasks.tasks
        process.assert_not_called()
        repo_cls.return_value.upsert_document.assert_not_called()
        served = asyncio.run(docs_mod.get_document_file(doc_id, settings))
        assert served.path.read_bytes() == content
        assert served.headers["content-type"] == "application/pdf"


def test_get_document_chunks_endpoint() -> None:
    app = create_app()
    client = TestClient(app)

    with patch("backend.api.routes.documents.Neo4jClient"), \
         patch("backend.api.routes.documents.Neo4jRepository") as mock_neo4j_cls:
        mock_neo4j_cls.return_value.get_document_by_id.return_value = {
            "id": "doc_123",
            "filename": "Rulebook.pdf",
        }
        mock_neo4j_cls.return_value.get_document_chunks.return_value = [
            {"id": "c1", "text": "Page 1 text", "chunk_index": 0, "page_start": 1, "page_end": 1}
        ]

        res = client.get("/api/v1/documents/doc_123/chunks")
        assert res.status_code == 200
        data = res.json()
        assert data["filename"] == "Rulebook.pdf"
        assert len(data["chunks"]) == 1
        assert data["chunks"][0]["page_start"] == 1
