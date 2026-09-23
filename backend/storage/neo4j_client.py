"""
Dynamic GraphRAG — Neo4j Connection Manager
"""

from __future__ import annotations

from typing import Any, Generator

from neo4j import GraphDatabase, Driver, Session

from backend.config import Settings
from backend.utils.logging import get_logger

logger = get_logger(__name__)


class Neo4jClient:
    """Manages connection to the Neo4j database."""

    def __init__(self, settings: Settings) -> None:
        self.uri = settings.neo4j_uri
        self.user = settings.neo4j_user
        self.password = settings.neo4j_password
        self.database = settings.neo4j_database
        
        self.driver: Driver | None = None

    def connect(self) -> None:
        """Initialize the driver connection."""
        if self.driver is not None:
            return

        try:
            self.driver = GraphDatabase.driver(
                self.uri,
                auth=(self.user, self.password) if self.password else None
            )
            self.driver.verify_connectivity()
            logger.info("Connected to Neo4j at %s", self.uri)
        except Exception as exc:
            logger.error("Failed to connect to Neo4j: %s", exc)
            if self.driver:
                self.driver.close()
                self.driver = None
            raise

    def close(self) -> None:
        """Close the driver connection."""
        if self.driver is not None:
            self.driver.close()
            self.driver = None
            logger.info("Closed Neo4j connection.")

    def get_session(self) -> Session:
        """Return a synchronous Neo4j session.
        
        Usage:
            with client.get_session() as session:
                session.run(...)
        """
        if self.driver is None:
            self.connect()
            
        return self.driver.session(database=self.database)  # type: ignore[union-attr]

    def verify_connection(self) -> bool:
        """Ping the database to verify it's reachable."""
        try:
            if self.driver is None:
                self.connect()
            self.driver.verify_connectivity()  # type: ignore[union-attr]
            return True
        except Exception:
            return False
