# Dynamic GraphRAG

## Real-Time Knowledge Graph Integration for Accurate and Explainable Text Generation

> A hybrid GraphRAG system that combines semantic vector retrieval with a dynamic knowledge graph to improve multi-hop reasoning, knowledge freshness, and explainability of LLM-generated answers.

---

# 1. Project Overview

Dynamic GraphRAG is a Retrieval-Augmented Generation (RAG) system designed to overcome several limitations of conventional vector-based RAG systems.

Traditional RAG systems generally:

1. Split documents into chunks.
2. Generate embeddings for the chunks.
3. Store the embeddings in a vector database.
4. Retrieve the most semantically similar chunks for a query.
5. Provide those chunks to an LLM.
6. Generate an answer.

This approach works well for many simple questions, but it becomes difficult when a question requires:

- Multi-hop reasoning
- Relationship tracing across multiple documents
- Understanding explicit relationships between entities
- Following a chain of facts
- Keeping the knowledge base updated
- Providing transparent evidence for an answer

Dynamic GraphRAG addresses these limitations by combining:

- Semantic vector search
- Knowledge graph representation
- Dynamic entity and relationship extraction
- Graph traversal
- Subgraph retrieval
- LLM-based answer generation
- Explicit evidence/reference paths

The proposed architecture combines the semantic recall of a vector index with the structural connectivity of a knowledge graph.

---

# 2. Problem Statement

Large Language Models have significantly improved Natural Language Processing, but they still face problems such as:

- Knowledge staleness
- Domain-specific knowledge limitations
- Hallucination
- Difficulty performing reliable multi-hop reasoning
- Lack of transparent reasoning evidence

Traditional Naive RAG primarily depends on vector similarity.

For example:

```text
User Query
    |
    v
Embedding
    |
    v
Vector Database
    |
    v
Top-K Similar Chunks
    |
    v
LLM
    |
    v
Answer