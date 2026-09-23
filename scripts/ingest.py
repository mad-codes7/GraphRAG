#!/usr/bin/env python
"""
Dynamic GraphRAG — Phase 1 Ingestion Script

Runs the extraction pipeline on documents and outputs structured
S-P-O triplets.

Usage:
    python scripts/ingest.py --input data/sample_docs
    python scripts/ingest.py --input data/sample_docs/einstein.txt
    python scripts/ingest.py --input data/sample_docs --format json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

from backend.config import Settings  # noqa: E402
from backend.ingestion.pipeline import ExtractionPipeline  # noqa: E402
from backend.models.triplet import ExtractionResult  # noqa: E402
from backend.utils.logging import setup_logging  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the Dynamic GraphRAG extraction pipeline.",
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Path to a file or directory of documents to process.",
    )
    parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="Output format: 'text' (human-readable) or 'json'.",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=None,
        help="Override chunk size (characters).",
    )
    parser.add_argument(
        "--chunk-overlap",
        type=int,
        default=None,
        help="Override chunk overlap (characters).",
    )
    parser.add_argument(
        "--store",
        action="store_true",
        help="Store the extracted data into Neo4j and ChromaDB.",
    )
    args = parser.parse_args()

    # Load settings from .env
    settings = Settings()
    if args.chunk_size is not None:
        settings.chunk_size = args.chunk_size
    if args.chunk_overlap is not None:
        settings.chunk_overlap = args.chunk_overlap

    setup_logging(level=settings.log_level)

    # Build the pipeline
    pipeline = ExtractionPipeline(settings=settings)
    
    sync_service = None
    if args.store:
        from backend.storage.neo4j_client import Neo4jClient
        from backend.storage.neo4j_repo import Neo4jRepository
        from backend.storage.chroma_client import ChromaClient
        from backend.storage.chroma_repo import ChromaRepository
        from backend.ingestion.sync import StorageSynchronizer
        
        n4j_client = Neo4jClient(settings)
        n4j_repo = Neo4jRepository(n4j_client)
        c_client = ChromaClient(settings)
        c_repo = ChromaRepository(c_client)
        
        sync_service = StorageSynchronizer(n4j_repo, c_repo)

    input_path = Path(args.input).resolve()

    if input_path.is_file():
        doc = pipeline.parser.parse(str(input_path))
        results = pipeline.process_document(doc)
        if sync_service:
            sync_service.store_document(doc, pipeline.chunker.chunk_document(doc), results)
        all_results = {input_path.name: results}
    elif input_path.is_dir():
        from backend.ingestion.parser import FileParser
        fp = FileParser()
        docs = fp.parse_directory(input_path)
        all_results = {}
        for doc in docs:
            results = pipeline.process_document(doc)
            if sync_service:
                sync_service.store_document(doc, pipeline.chunker.chunk_document(doc), results)
            all_results[doc.filename] = results
    else:
        print(f"Error: '{input_path}' is not a valid file or directory.", file=sys.stderr)
        sys.exit(1)

    # Output
    if args.format == "json":
        _output_json(all_results)
    else:
        _output_text(all_results)


def _output_text(all_results: dict[str, list[ExtractionResult]]) -> None:
    """Print human-readable extraction output."""
    for filename, results in all_results.items():
        print(f"\n{'='*60}")
        print(f"Document: {filename}")
        print(f"{'='*60}")

        for i, result in enumerate(results):
            print(f"\n--- Chunk {i+1} ---")

            if result.entities:
                print(f"\n  Entities ({len(result.entities)}):")
                for ent in result.entities:
                    mentions_str = ", ".join(f'"{m}"' for m in ent.mentions if m != ent.name)
                    mention_note = f"  (also: {mentions_str})" if mentions_str else ""
                    print(f"    • [{ent.type}] {ent.name}{mention_note}")
                    if ent.description:
                        print(f"      {ent.description}")

            if result.triplets:
                print(f"\n  Triplets ({len(result.triplets)}):")
                for t in result.triplets:
                    spo = t.to_spo_dict()
                    print(
                        f"    {spo['subject']}  "
                        f"--[{spo['predicate']}]-->  "
                        f"{spo['object']}  "
                        f"(confidence: {t.confidence:.2f})"
                    )
            else:
                print("\n  No triplets extracted.")

    # Summary
    total_entities = sum(r.entity_count for res in all_results.values() for r in res)
    total_triplets = sum(r.triplet_count for res in all_results.values() for r in res)
    print(f"\n{'='*60}")
    print(f"SUMMARY: {len(all_results)} document(s), {total_entities} entities, {total_triplets} triplets")
    print(f"{'='*60}")


def _output_json(all_results: dict[str, list[ExtractionResult]]) -> None:
    """Print JSON extraction output."""
    output = {}
    for filename, results in all_results.items():
        output[filename] = [
            {
                "source_chunk_id": r.source_chunk_id,
                "entities": [
                    {"name": e.name, "type": e.type, "description": e.description, "mentions": e.mentions}
                    for e in r.entities
                ],
                "triplets": [t.to_spo_dict() | {"confidence": t.confidence} for t in r.triplets],
            }
            for r in results
        ]
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
