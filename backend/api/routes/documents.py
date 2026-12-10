from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, BackgroundTasks
from typing import Any
from backend.config import Settings
from backend.dependencies import get_settings
from backend.storage.neo4j_client import Neo4jClient
from backend.storage.neo4j_repo import Neo4jRepository
from backend.storage.chroma_client import ChromaClient
from backend.storage.chroma_repo import ChromaRepository
from backend.ingestion.pipeline import ExtractionPipeline
from backend.models.document import DocumentMetadata
import hashlib
from tempfile import NamedTemporaryFile
import os
import shutil
import uuid
import datetime

router = APIRouter(prefix="/documents", tags=["documents"])

def process_document_task(settings: Settings, tmp_path: str, doc_id: str, filename: str):
    neo4j_client = Neo4jClient(settings)
    neo4j_repo = Neo4jRepository(neo4j_client)
    
    metadata = DocumentMetadata(
        document_id=doc_id,
        filename=filename,
        status="processing",
        uploaded_at=datetime.datetime.now(datetime.timezone.utc)
    )
    
    try:
        pipeline = ExtractionPipeline(settings)
        chroma_repo = ChromaRepository(ChromaClient(settings))
        
        # 1. Parse and chunk
        document = pipeline.parser.parse(tmp_path)
        document.id = doc_id
        document.filename = filename
        
        chunks = pipeline.chunker.chunk_document(document)
        metadata.page_count = len(document.metadata.get("page_breaks", [0]))
        metadata.chunk_count = len(chunks)
        neo4j_repo.upsert_document(metadata.model_dump(mode="json"))
        
        # 2. Extract and index
        results = []
        for i, chunk in enumerate(chunks):
            result = pipeline.process_chunk(chunk)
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
        
        # Upsert chunks to Chroma
        entities_per_chunk = [r.entities for r in results]
        entities_dicts = [[e.model_dump() for e in ents] for ents in entities_per_chunk]
        chroma_repo.upsert_chunks(chunks, extracted_entities=entities_dicts)
        
        # Mark completed
        metadata.status = "completed"
        neo4j_repo.upsert_document(metadata.model_dump(mode="json"))
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        metadata.status = "failed"
        metadata.error_message = str(e)
        neo4j_repo.upsert_document(metadata.model_dump(mode="json"))
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


@router.post("/upload")
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    settings: Settings = Depends(get_settings)
) -> dict[str, Any]:
    if not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")
        
    # Read file to hash it
    content = await file.read()
    
    # Optional size limit
    MAX_SIZE_MB = getattr(settings, "MAX_PDF_SIZE_MB", 10)
    if len(content) > MAX_SIZE_MB * 1024 * 1024:
        raise HTTPException(status_code=400, detail=f"File exceeds maximum size of {MAX_SIZE_MB}MB.")
        
    file_hash = hashlib.sha256(content).hexdigest()
    doc_id = f"doc_{file_hash[:16]}"
    
    neo4j_client = Neo4jClient(settings)
    neo4j_repo = Neo4jRepository(neo4j_client)
    
    # Check idempotency
    existing_doc = neo4j_repo.get_document_by_id(doc_id)
    if existing_doc and existing_doc.get("status") in ["completed", "processing"]:
        return {
            "document_id": doc_id,
            "filename": file.filename,
            "status": existing_doc.get("status")
        }
    
    # Save file to temp path
    with NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(content)
        tmp_path = tmp.name
        
    # Initialize doc metadata in processing state
    metadata = DocumentMetadata(
        document_id=doc_id,
        filename=file.filename,
        status="processing",
        uploaded_at=datetime.datetime.now(datetime.timezone.utc)
    )
    neo4j_repo.upsert_document(metadata.model_dump(mode="json"))
    
    # Queue background task
    background_tasks.add_task(process_document_task, settings, tmp_path, doc_id, file.filename)
        
    return {
        "document_id": doc_id,
        "filename": file.filename,
        "status": "processing"
    }

@router.get("/")
async def list_documents(settings: Settings = Depends(get_settings)) -> list[dict[str, Any]]:
    neo4j_client = Neo4jClient(settings)
    neo4j_repo = Neo4jRepository(neo4j_client)
    docs = neo4j_repo.get_all_documents()
    return docs

@router.get("/{document_id}/graph")
async def get_document_graph(document_id: str, settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    try:
        neo4j_client = Neo4jClient(settings)
        neo4j_repo = Neo4jRepository(neo4j_client)
        
        doc = neo4j_repo.get_document_by_id(document_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")
            
        subgraph = neo4j_repo.get_document_subgraph(document_id)
        return subgraph
    except HTTPException:
        # Preserve intentional API errors (for example, a missing document).
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))
