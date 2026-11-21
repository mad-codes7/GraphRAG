from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, BackgroundTasks, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from pathlib import Path
import mimetypes
from typing import Any
from urllib.parse import urlparse
import httpx
from backend.config import Settings
from backend.dependencies import get_settings
from backend.storage.neo4j_client import Neo4jClient
from backend.storage.neo4j_repo import Neo4jRepository
from backend.storage.chroma_client import ChromaClient
from backend.storage.chroma_repo import ChromaRepository
from backend.ingestion.pipeline import ExtractionPipeline
from backend.ingestion.parser import SUPPORTED_EXTENSIONS, html_to_text
from backend.models.document import Document, DocumentMetadata
import hashlib
from tempfile import NamedTemporaryFile
import os
import shutil
import uuid
import datetime
import difflib
from backend.storage.revisions import revisions
from backend.ingestion.extraction_cache import extract_cached
from concurrent.futures import ThreadPoolExecutor

router = APIRouter(prefix="/documents", tags=["documents"])

# Tracks documents deleted while ingestion is still running in the background
_cancelled_doc_ids: set[str] = set()

# Persistent store for original uploaded files so citations can open the exact document page
UPLOADS_DIR = Path("data/uploads")
_recovery_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ingestion-recovery")


def _find_uploaded_file(document_id: str) -> Path | None:
    if not UPLOADS_DIR.exists():
        return None
    for candidate in UPLOADS_DIR.glob(f"{document_id}.*"):
        if candidate.is_file():
            return candidate
    return None


def _remove_uploaded_file(document_id: str) -> None:
    path = _find_uploaded_file(document_id)
    if path and path.exists():
        try:
            path.unlink()
        except OSError:
            pass

def process_document_task(
    settings: Settings,
    tmp_path: str | None,
    doc_id: str,
    filename: str,
    pre_parsed_doc: Document | None = None,
):
    neo4j_client = Neo4jClient(settings)
    neo4j_repo = Neo4jRepository(neo4j_client)
    
    metadata = DocumentMetadata(
        document_id=doc_id,
        filename=filename,
        status="processing",
        uploaded_at=datetime.datetime.now(datetime.timezone.utc)
    )
    
    try:
        if doc_id not in _cancelled_doc_ids and not neo4j_repo.get_document_by_id(doc_id):
            pending = next((item for item in revisions.history(doc_id) if item["document_id"] == doc_id and item["state"] == "processing"), None)
            if pending:
                neo4j_repo.upsert_document(metadata.model_dump(mode="json"))
        pipeline = ExtractionPipeline(settings)
        chroma_repo = ChromaRepository(ChromaClient(settings))
        
        # 1. Parse and chunk
        if pre_parsed_doc is not None:
            document = pre_parsed_doc
        elif tmp_path is not None:
            document = pipeline.parser.parse(tmp_path)
        else:
            raise ValueError("Either tmp_path or pre_parsed_doc must be provided.")
        document.id = doc_id
        document.filename = filename
        
        chunks = pipeline.chunker.chunk_document(document)
        if doc_id in _cancelled_doc_ids or neo4j_repo.get_document_by_id(doc_id) is None:
            _cancelled_doc_ids.discard(doc_id)
            return

        metadata.page_count = len(document.metadata.get("page_breaks", [0]))
        metadata.chunk_count = len(chunks)
        neo4j_repo.upsert_document(metadata.model_dump(mode="json"))
        
        # 2. Extract and index
        results = []
        for i, chunk in enumerate(chunks):
            # Stop immediately if the document was deleted while processing
            if doc_id in _cancelled_doc_ids or neo4j_repo.get_document_by_id(doc_id) is None:
                neo4j_repo.delete_document(doc_id)
                chroma_repo.delete_chunks_by_doc_id(doc_id)
                _cancelled_doc_ids.discard(doc_id)
                return

            result, reused = extract_cached(pipeline, chunk, settings, revisions.path.parent / "extraction_cache")
            metadata.reused_chunks += int(reused)
            results.append(result)
            
            # Upsert provenance to Neo4j
            neo4j_repo.upsert_chunk(
                chunk_id=chunk.id,
                doc_id=doc_id,
                text=chunk.text,
                chunk_index=chunk.chunk_index,
                page_start=chunk.page_start,
                page_end=chunk.page_end
            )
            
            # Triplet ingestion
            for triplet in result.triplets:
                neo4j_repo.upsert_triplet(triplet)
                # Link chunk to extracted entities
                neo4j_repo.link_chunk_to_entity(chunk.id, triplet.subject.name, triplet.subject.type)
                neo4j_repo.link_chunk_to_entity(chunk.id, triplet.object.name, triplet.object.type)
                
            metadata.entity_count += result.entity_count
            metadata.relationship_count += result.triplet_count
            metadata.processed_chunks = i + 1
            neo4j_repo.upsert_document(metadata.model_dump(mode="json"))

        if doc_id in _cancelled_doc_ids or neo4j_repo.get_document_by_id(doc_id) is None:
            neo4j_repo.delete_document(doc_id)
            chroma_repo.delete_chunks_by_doc_id(doc_id)
            _cancelled_doc_ids.discard(doc_id)
            return
        
        # Upsert chunks to Chroma
        entities_per_chunk = [r.entities for r in results]
        entities_dicts = [[e.model_dump() for e in ents] for ents in entities_per_chunk]
        chroma_repo.upsert_chunks(chunks, extracted_entities=entities_dicts)
        
        # Mark completed
        metadata.status = "completed"
        neo4j_repo.upsert_document(metadata.model_dump(mode="json"))
        revisions.publish(doc_id)
        revisions.invalidate()
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        if doc_id not in _cancelled_doc_ids:
            metadata.status = "failed"
            metadata.error_message = str(e)
            neo4j_repo.upsert_document(metadata.model_dump(mode="json"))
            revisions.mark(doc_id, "failed")
    finally:
        neo4j_client.close()
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)


class UrlIngestRequest(BaseModel):
    url: str
    replaces_document_id: str | None = None


@router.post("/upload")
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    settings: Settings = Depends(get_settings),
    replaces_document_id: str | None = None,
) -> dict[str, Any]:
    filename = file.filename or "uploaded_file"
    ext = os.path.splitext(filename)[1].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Supported: {supported}",
        )
        
    # Read file to hash it
    content = await file.read()
    
    # Optional size limit
    MAX_SIZE_MB = getattr(settings, "max_file_size_mb", 50)
    if len(content) > MAX_SIZE_MB * 1024 * 1024:
        raise HTTPException(status_code=400, detail=f"File exceeds maximum size of {MAX_SIZE_MB}MB.")
        
    file_hash = hashlib.sha256(content).hexdigest()
    doc_id = f"doc_{file_hash[:16]}"
    
    neo4j_client = Neo4jClient(settings)
    neo4j_repo = Neo4jRepository(neo4j_client)
    
    # Check idempotency
    existing_doc = neo4j_repo.get_document_by_id(doc_id)
    if replaces_document_id and replaces_document_id != doc_id:
        previous = neo4j_repo.get_document_by_id(replaces_document_id)
        if not previous:
            raise HTTPException(status_code=404, detail="Document to replace was not found")
        if previous.get("status") != "completed":
            raise HTTPException(status_code=409, detail="Wait for the current document to finish processing")
        if existing_doc and existing_doc.get("status") in {"completed", "processing"}:
            raise HTTPException(status_code=409, detail="This file is already indexed; select its existing version instead")

    # Retain the original even when restoring a file for an already indexed document.
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    persistent_path = UPLOADS_DIR / f"{doc_id}{ext}"
    persistent_path.write_bytes(content)

    if existing_doc and existing_doc.get("status") in ["completed", "processing"]:
        return {
            "document_id": doc_id,
            "filename": filename,
            "status": existing_doc.get("status")
        }

    try:
        revision = revisions.register(doc_id, filename, replaces_document_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    
    # Save file to temp path with original extension
    with NamedTemporaryFile(delete=False, suffix=ext) as tmp:
        tmp.write(content)
        tmp_path = tmp.name
        
    # Clear any prior cancellation state if the same document is re-uploaded
    _cancelled_doc_ids.discard(doc_id)

    # Initialize doc metadata in processing state
    metadata = DocumentMetadata(
        document_id=doc_id,
        filename=filename,
        status="processing",
        uploaded_at=datetime.datetime.now(datetime.timezone.utc)
    )
    neo4j_repo.upsert_document(metadata.model_dump(mode="json"))
    
    # Queue background task
    background_tasks.add_task(process_document_task, settings, tmp_path, doc_id, filename)
        
    return {
        "document_id": doc_id,
        "filename": filename,
        "status": "processing",
        "revision": revision["revision"], "replaces_document_id": replaces_document_id,
    }


@router.post("/ingest-url")
async def ingest_url(
    payload: UrlIngestRequest,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Fetch a web page or plain-text URL and ingest its content into the knowledge graph."""
    url = payload.url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Please provide a valid http:// or https:// URL.")

    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "DynamicGraphRAG/1.0"})
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=400, detail=f"Failed to fetch URL: {exc}") from exc

    content_type = resp.headers.get("content-type", "").lower()
    raw_text = resp.text if ("text/plain" in content_type or "text/markdown" in content_type) else html_to_text(resp.text)
    if not raw_text.strip():
        raise HTTPException(status_code=400, detail="No readable text content found at the provided URL.")

    url_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
    doc_id = f"doc_{url_hash[:16]}"
    display_name = f"{parsed.netloc}{parsed.path}".rstrip("/") or url

    neo4j_client = Neo4jClient(settings)
    neo4j_repo = Neo4jRepository(neo4j_client)

    existing_doc = neo4j_repo.get_document_by_id(doc_id)
    if payload.replaces_document_id and payload.replaces_document_id != doc_id:
        previous = neo4j_repo.get_document_by_id(payload.replaces_document_id)
        if not previous:
            raise HTTPException(status_code=404, detail="Document to replace was not found")
        if previous.get("status") != "completed":
            raise HTTPException(status_code=409, detail="Wait for the current document to finish processing")
        if existing_doc and existing_doc.get("status") in {"completed", "processing"}:
            raise HTTPException(status_code=409, detail="This content is already indexed as another document")
    if existing_doc and existing_doc.get("status") in ["completed", "processing"]:
        return {
            "document_id": doc_id,
            "filename": display_name,
            "status": existing_doc.get("status"),
        }

    _cancelled_doc_ids.discard(doc_id)
    if payload.replaces_document_id and not neo4j_repo.get_document_by_id(payload.replaces_document_id):
        raise HTTPException(status_code=404, detail="Document to replace was not found")
    try:
        revisions.register(doc_id, display_name, payload.replaces_document_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    (UPLOADS_DIR / f"{doc_id}.txt").write_text(raw_text, encoding="utf-8")

    metadata = DocumentMetadata(
        document_id=doc_id,
        filename=display_name,
        status="processing",
        uploaded_at=datetime.datetime.now(datetime.timezone.utc),
        source_url=url,
    )
    neo4j_repo.upsert_document(metadata.model_dump(mode="json"))

    pre_parsed_doc = Document(
        id=doc_id,
        filename=display_name,
        file_type="url",
        content=raw_text,
        metadata={"source_url": url, "page_breaks": [0]},
    )
    background_tasks.add_task(process_document_task, settings, None, doc_id, display_name, pre_parsed_doc)

    return {
        "document_id": doc_id,
        "filename": display_name,
        "status": "processing",
    }


def resume_pending_ingestions(settings: Settings):
    """Recover accepted uploads after a process restart; never discard old versions."""
    for pending in revisions.pending():
        original = _find_uploaded_file(pending["document_id"])
        if not original:
            revisions.mark(pending["document_id"], "failed")
            continue
        with NamedTemporaryFile(delete=False, suffix=original.suffix) as temporary:
            temporary.write(original.read_bytes())
            tmp_path = temporary.name
        _recovery_pool.submit(process_document_task, settings, tmp_path, pending["document_id"], pending["filename"])

@router.get("/")
async def list_documents(settings: Settings = Depends(get_settings)) -> list[dict[str, Any]]:
    neo4j_client = Neo4jClient(settings)
    neo4j_repo = Neo4jRepository(neo4j_client)
    docs = neo4j_repo.get_all_documents()
    hidden = set(revisions.excluded_ids())
    result = []
    for doc in docs:
        history = revisions.history(doc["document_id"])
        current = next((item for item in history if item["document_id"] == doc["document_id"]), None)
        if current and (current["state"] == "deleted" or (doc["document_id"] in hidden and current["state"] == "completed")):
            continue
        result.append({**doc, "revision": current["revision"] if current else 1,
                       "revision_count": len(history) or 1, "root_id": current["root_id"] if current else doc["document_id"],
                       "status": "failed" if current and current["state"] == "failed" else doc["status"]})
    neo4j_client.close()
    return result


@router.get("/{document_id}/revisions")
def document_revisions(document_id: str, settings: Settings = Depends(get_settings)):
    history = revisions.history(document_id)
    if not history:
        client = Neo4jClient(settings)
        try:
            doc = Neo4jRepository(client).get_document_by_id(document_id)
        finally:
            client.close()
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")
        history = [{"document_id": document_id, "revision": 1, "state": doc.get("status"), "active": 1, "filename": doc.get("filename")}]
    return {"revisions": history}


@router.get("/{document_id}/diff")
def document_diff(document_id: str, other_document_id: str, settings: Settings = Depends(get_settings)):
    history = revisions.history(document_id)
    if not any(item["document_id"] == other_document_id for item in history):
        raise HTTPException(status_code=400, detail="Choose another revision of the same document")
    client = Neo4jClient(settings)
    try:
        repo = Neo4jRepository(client)
        before = [item["text"] for item in repo.get_document_chunks(other_document_id)]
        after = [item["text"] for item in repo.get_document_chunks(document_id)]
    finally:
        client.close()
    diff = list(difflib.unified_diff(before, after, fromfile=other_document_id, tofile=document_id, lineterm=""))
    return {"before": other_document_id, "after": document_id, "diff": diff,
            "added_chunks": sum(line.startswith('+') and not line.startswith('+++') for line in diff),
            "removed_chunks": sum(line.startswith('-') and not line.startswith('---') for line in diff)}

@router.get("/graph/all")
async def get_all_documents_graph(
    limit: int = Query(default=300, ge=1, le=2000),
    document_ids: str | None = Query(default=None, description="Comma-separated document IDs"),
    entity_type: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Retrieve the combined knowledge graph across all (or selected) documents."""
    try:
        neo4j_client = Neo4jClient(settings)
        neo4j_repo = Neo4jRepository(neo4j_client)
        doc_id_list = [d.strip() for d in document_ids.split(",") if d.strip()] if document_ids else None
        return neo4j_repo.get_all_documents_subgraph(
            limit=limit,
            document_ids=doc_id_list,
            entity_type=entity_type,
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{document_id}/graph")
async def get_document_graph(document_id: str, settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    try:
        neo4j_client = Neo4jClient(settings)
        neo4j_repo = Neo4jRepository(neo4j_client)
        
        doc = neo4j_repo.get_document_by_id(document_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")
            
        subgraph = neo4j_repo.get_document_subgraph(document_id)
        subgraph["document_names"] = {document_id: doc.get("filename", document_id)}
        return subgraph
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/{document_id}")
async def delete_document(document_id: str, settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    """Delete a document and clean up its chunks, relationships, and orphaned entities."""
    _cancelled_doc_ids.add(document_id)
    neo4j_client = Neo4jClient(settings)
    neo4j_repo = Neo4jRepository(neo4j_client)
    chroma_repo = ChromaRepository(ChromaClient(settings))

    deleted = neo4j_repo.delete_document(document_id)
    if not deleted:
        _cancelled_doc_ids.discard(document_id)
        raise HTTPException(status_code=404, detail="Document not found")

    chroma_repo.delete_chunks_by_doc_id(document_id)
    revisions.mark(document_id, "deleted")
    _remove_uploaded_file(document_id)
    return {"status": "deleted", "document_id": document_id}


@router.get("/{document_id}/file")
async def get_document_file(document_id: str, settings: Settings = Depends(get_settings)):
    """Serve the original uploaded document inline (supports PDF #page=N navigation)."""
    file_path = _find_uploaded_file(document_id)
    if not file_path:
        raise HTTPException(status_code=404, detail="Original document file not found on disk")

    neo4j_repo = Neo4jRepository(Neo4jClient(settings))
    doc = neo4j_repo.get_document_by_id(document_id)
    filename = doc.get("filename", file_path.name) if doc else file_path.name
    media_type, _ = mimetypes.guess_type(str(file_path))

    return FileResponse(
        path=file_path,
        media_type=media_type or "application/octet-stream",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.get("/{document_id}/chunks")
async def get_document_chunks(document_id: str, settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    """Return ordered chunks for a document so citations can jump to and highlight a page/chunk."""
    neo4j_repo = Neo4jRepository(Neo4jClient(settings))
    doc = neo4j_repo.get_document_by_id(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    chunks = neo4j_repo.get_document_chunks(document_id)
    return {
        "document_id": document_id,
        "filename": doc.get("filename", document_id),
        "chunks": chunks,
    }


@router.get("/{document_id}/highlight")
def get_highlighted_document(
    document_id: str,
    chunk_id: str = Query(..., min_length=1, max_length=250),
    settings: Settings = Depends(get_settings),
):
    """Serve a temporary PDF copy highlighting an authoritative citation chunk."""
    return _highlighted_document_response(document_id, chunk_id, settings)


class CitationHighlightRequest(BaseModel):
    chunk_id: str = Field(min_length=1, max_length=250)
    text: str = Field(default="", max_length=100000)
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    question: str = Field(default="", max_length=10000)
    claim: str = Field(default="", max_length=50000)


@router.post("/{document_id}/highlight")
def highlight_saved_citation(
    document_id: str,
    citation: CitationHighlightRequest,
    settings: Settings = Depends(get_settings),
):
    """Allow saved answers to locate their evidence after chunk IDs change."""
    return _highlighted_document_response(document_id, citation.chunk_id, settings, citation)


def _highlighted_document_response(
    document_id: str, chunk_id: str, settings: Settings,
    citation: CitationHighlightRequest | None = None,
):
    file_path = _find_uploaded_file(document_id)
    if not file_path or file_path.suffix.lower() != ".pdf":
        raise HTTPException(status_code=404, detail="Original PDF not found")
    client = Neo4jClient(settings)
    try:
        repo = Neo4jRepository(client)
        chunk = next((item for item in repo.get_document_chunks(document_id) if item["id"] == chunk_id), None)
    finally:
        client.close()
    if chunk is None and citation and citation.text.strip():
        # Old answers retain their original evidence even after re-indexing.
        # highlight_pdf checks this text against the actual original PDF.
        chunk = citation.model_dump()
    if chunk is None:
        raise HTTPException(status_code=404, detail="Citation chunk not found in this document")
    from backend.generation.pdf_highlights import highlight_pdf, select_citation_passage

    passage = select_citation_passage(chunk["text"], citation.question, citation.claim) if citation else chunk["text"]
    if citation and (citation.question or citation.claim):
        # Include the original cited pages so truncated chunks and headings do
        # not outrank a complete supporting passage on the same document pages.
        import pymupdf
        with pymupdf.open(file_path) as original:
            start = max(0, min((chunk.get("page_start") or 1) - 1, len(original) - 1))
            end = min(max(chunk.get("page_end") or start + 1, start + 1), len(original))
            page_text = "\n".join(original[index].get_text() for index in range(start, end))
        passage = select_citation_passage(chunk["text"] + "\n\n" + page_text, citation.question, citation.claim)
    pdf, matches, page, top = highlight_pdf(
        file_path, passage, chunk.get("page_start"), chunk.get("page_end"),
    )
    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": 'inline; filename="citation.pdf"',
        "Cache-Control": "no-store",
        "X-Highlight-Matches": str(matches),
        "X-Highlight-Page": str(page),
        "X-Highlight-Top": str(round(top, 2)),
        "Access-Control-Expose-Headers": "X-Highlight-Matches, X-Highlight-Page, X-Highlight-Top",
    })
