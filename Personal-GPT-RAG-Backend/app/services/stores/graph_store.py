"""
Neo4j graph store – manages the knowledge graph.
"""

from __future__ import annotations

from neo4j import AsyncGraphDatabase

from app.config import Settings

import structlog

logger = structlog.get_logger(__name__)


class GraphStore:
    """Async Neo4j driver wrapper."""

    def __init__(self, config: Settings):
        self._config = config
        self._driver = None
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def initialize(self) -> None:
        self._driver = AsyncGraphDatabase.driver(
            self._config.neo4j_uri,
            auth=(self._config.neo4j_user, self._config.neo4j_password),
        )
        # Create indexes for performance
        async with self._driver.session() as session:
            await session.run("CREATE INDEX chunk_id IF NOT EXISTS FOR (c:Chunk) ON (c.id)")
            await session.run("CREATE INDEX book_id IF NOT EXISTS FOR (b:Book) ON (b.id)")
        self._connected = True
        logger.info("neo4j_initialized")

    @property
    def driver(self):
        return self._driver

    async def health_check(self) -> bool:
        try:
            async with self._driver.session() as session:
                result = await session.run("RETURN 1")
                await result.single()
            return True
        except Exception:
            return False

    async def close(self) -> None:
        if self._driver:
            await self._driver.close()
