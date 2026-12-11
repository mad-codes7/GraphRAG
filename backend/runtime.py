"""Reuse thread-safe clients and bounded caches within this backend process."""
from functools import lru_cache
import hashlib
from backend.config import Settings
from backend.ingestion.extractor import BaseEntityExtractor, LLMEntityExtractor
from backend.storage.chroma_client import ChromaClient
from backend.storage.chroma_repo import ChromaRepository
from backend.storage.neo4j_client import Neo4jClient
from backend.storage.neo4j_repo import Neo4jRepository
from backend.utils.cache import ResultCache
from backend.utils.llm_client import LLMClient

answer_cache = ResultCache(maxsize=128, ttl=120)
_neo_clients = []

@lru_cache(maxsize=8)
def shared_chroma(settings_json):
    return ChromaRepository(ChromaClient(Settings.model_validate_json(settings_json)))

@lru_cache(maxsize=8)
def shared_neo4j(settings_json):
    client = Neo4jClient(Settings.model_validate_json(settings_json))
    _neo_clients.append(client)
    return Neo4jRepository(client)

class CachedExtractor(BaseEntityExtractor):
    def __init__(self, extractor):
        self.extractor = extractor
        self.cache = ResultCache(maxsize=256, ttl=300)

    def extract(self, text):
        return self.cache.get_or_compute(hashlib.sha256(text.encode()).hexdigest(), lambda: self.extractor.extract(text))[0]

@lru_cache(maxsize=8)
def shared_extractor(settings_json):
    settings = Settings.model_validate_json(settings_json)
    return CachedExtractor(LLMEntityExtractor(LLMClient(provider=settings.llm_provider, model=settings.llm_model,
        api_key=settings.llm_api_key, temperature=settings.llm_temperature, max_tokens=settings.llm_max_tokens)))

def close_shared_clients():
    for client in _neo_clients:
        client.close()
    _neo_clients.clear()
    shared_neo4j.cache_clear()
    shared_chroma.cache_clear()
    shared_extractor.cache_clear()
