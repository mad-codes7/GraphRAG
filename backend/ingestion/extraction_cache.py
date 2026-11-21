"""Reuse extraction for unchanged chunks across document revisions."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from backend.models.triplet import ExtractionResult


def extract_cached(pipeline, chunk, settings, directory: Path):
    namespace = f"extraction-v1:{settings.llm_provider}:{settings.llm_model}"
    key = hashlib.sha256((namespace + chunk.text).encode()).hexdigest()
    path = directory / f"{key}.json"
    reused = False
    try:
        result = ExtractionResult.model_validate_json(path.read_text(encoding="utf-8"))
        reused = True
    except (OSError, ValueError):
        result = pipeline.process_chunk(chunk)
        directory.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False, suffix=".tmp") as temp:
            temp.write(result.model_dump_json())
            temporary = temp.name
        os.replace(temporary, path)
    # Cached model results must always point to the current revision and chunk.
    result = result.model_copy(deep=True)
    result.source_doc_id, result.source_chunk_id = chunk.doc_id, chunk.id
    for triplet in result.triplets:
        triplet.source_doc_id, triplet.source_chunk_id = chunk.doc_id, chunk.id
    return result, reused
