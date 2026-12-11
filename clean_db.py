import os
from dotenv import load_dotenv
from neo4j import GraphDatabase
import chromadb
import shutil

load_dotenv()

# 1. Clear Neo4j
uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
user = os.environ.get("NEO4J_USER", "neo4j")
password = os.environ.get("NEO4J_PASSWORD", "changeme")

print("Connecting to Neo4j...")
driver = GraphDatabase.driver(uri, auth=(user, password))
with driver.session() as session:
    session.run("MATCH (n) DETACH DELETE n")
print("✅ Neo4j database cleared (all nodes and relationships deleted).")

# 2. Clear ChromaDB
print("Connecting to local ChromaDB...")
client = chromadb.PersistentClient(path="./chroma_data")

for collection_name in ["document_chunks", "entity_descriptions"]:
    try:
        client.delete_collection(collection_name)
        print(f"✅ Deleted ChromaDB collection: {collection_name}")
    except Exception as e:
        print(f"Collection {collection_name} does not exist or already deleted.")
        
# Clear documents folder
if os.path.exists("./data/documents"):
    for file in os.listdir("./data/documents"):
        if file.endswith(".pdf") or file.endswith(".txt"):
            os.remove(os.path.join("./data/documents", file))
    print("✅ Cleared documents folder")

print("All databases have been successfully wiped clean!")
