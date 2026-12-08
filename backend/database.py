"""Neo4j database driver wrapper and schema/connectivity helpers.

All Cypher queries executed through this module MUST use parameterized queries
to prevent Cypher injection and leverage query-plan caching.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Any, Optional

from neo4j import READ_ACCESS, WRITE_ACCESS, Driver, GraphDatabase
from neo4j.exceptions import AuthError, Neo4jError, ServiceUnavailable

from backend.config import ROOT_DIR, Settings, get_settings

logger = logging.getLogger(__name__)


class Neo4jDatabase:
    """Thin, safe wrapper around the official Neo4j Python driver."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self._driver: Optional[Driver] = None

    @property
    def driver(self) -> Driver:
        """Lazily initialize and return the Neo4j driver."""
        if self._driver is None:
            if not self.settings.neo4j_password:
                raise ValueError(
                    "NEO4J_PASSWORD is empty. Copy .env.example to .env and set your Neo4j credentials."
                )
            self._driver = GraphDatabase.driver(
                self.settings.neo4j_uri,
                auth=(self.settings.neo4j_username, self.settings.neo4j_password),
            )
        return self._driver

    def close(self) -> None:
        """Close the underlying driver connection pool."""
        if self._driver is not None:
            self._driver.close()
            self._driver = None

    def verify_connectivity(self) -> dict[str, Any]:
        """Verify Neo4j connectivity and return server metadata."""
        self.driver.verify_connectivity()
        records = self.run_query(
            "CALL dbms.components() YIELD name, versions, edition RETURN name, versions, edition"
        )
        server_info = records[0] if records else {}
        return {
            "connected": True,
            "uri": self.settings.neo4j_uri,
            "database": self.settings.neo4j_database,
            "server": server_info,
        }

    def run_query(
        self, cypher: str, parameters: Optional[dict[str, Any]] = None
    ) -> list[dict[str, Any]]:
        """Execute a parameterized read-only Cypher query inside a read transaction.

        Using READ_ACCESS + execute_read enforces read-only execution at the
        Neo4j driver and server transaction level, making writes impossible.
        """
        params = parameters or {}

        def _tx_fn(tx):
            result = tx.run(cypher, params)
            return [record.data() for record in result]

        with self.driver.session(
            database=self.settings.neo4j_database,
            default_access_mode=READ_ACCESS,
        ) as session:
            return session.execute_read(_tx_fn)

    def run_write(
        self, cypher: str, parameters: Optional[dict[str, Any]] = None
    ) -> list[dict[str, Any]]:
        """Execute a parameterized write Cypher query inside a write transaction."""
        params = parameters or {}

        def _tx_fn(tx):
            res = tx.run(cypher, params)
            return [record.data() for record in res]

        with self.driver.session(
            database=self.settings.neo4j_database,
            default_access_mode=WRITE_ACCESS,
        ) as session:
            return session.execute_write(_tx_fn)

    def apply_cypher_file(self, file_path: Path) -> int:
        """Parse semicolon-delimited Cypher statements from a file and execute them.

        Lines beginning with `//` are treated as comments and ignored.
        Returns the number of statements executed.
        """
        raw_text = file_path.read_text(encoding="utf-8")
        cleaned_lines = [
            line for line in raw_text.splitlines() if not line.strip().startswith("//")
        ]
        statements = [
            stmt.strip()
            for stmt in "\n".join(cleaned_lines).split(";")
            if stmt.strip()
        ]
        for stmt in statements:
            self.run_write(stmt)
        return len(statements)

    def apply_constraints(self, constraints_path: Optional[Path] = None) -> int:
        """Apply uniqueness constraints and indexes from cypher/constraints.cypher."""
        path = constraints_path or (ROOT_DIR / "cypher" / "constraints.cypher")
        return self.apply_cypher_file(path)

    def get_label_counts(self) -> dict[str, int]:
        """Return node counts grouped by label."""
        rows = self.run_query(
            """
            MATCH (n)
            UNWIND labels(n) AS label
            RETURN label, count(*) AS count
            ORDER BY label
            """
        )
        return {row["label"]: row["count"] for row in rows}

    def get_relationship_counts(self) -> dict[str, int]:
        """Return relationship counts grouped by relationship type."""
        rows = self.run_query(
            """
            MATCH ()-[r]->()
            RETURN type(r) AS rel_type, count(*) AS count
            ORDER BY rel_type
            """
        )
        return {row["rel_type"]: row["count"] for row in rows}

    def reset_database(self, batch_size: int = 5000) -> int:
        """Delete all nodes and relationships in batches without hitting memory limits.

        Returns the total number of deleted nodes.
        """
        total_deleted = 0
        while True:
            rows = self.run_write(
                """
                MATCH (n)
                WITH n LIMIT $batch_size
                DETACH DELETE n
                RETURN count(*) AS deleted
                """,
                {"batch_size": batch_size},
            )
            deleted = rows[0]["deleted"] if rows else 0
            total_deleted += deleted
            if deleted < batch_size:
                break
        return total_deleted


def get_db() -> Neo4jDatabase:
    """FastAPI dependency / helper returning a Neo4jDatabase instance."""
    return Neo4jDatabase()


def main() -> int:
    """CLI entrypoint to verify Neo4j connectivity and optionally apply constraints."""
    parser = argparse.ArgumentParser(description="Verify Neo4j connectivity for NeuroVault AI")
    parser.add_argument(
        "--apply-constraints",
        action="store_true",
        help="Apply cypher/constraints.cypher after verifying connectivity",
    )
    parser.add_argument(
        "--counts",
        action="store_true",
        help="Print current node label and relationship counts",
    )
    args = parser.parse_args()

    db = Neo4jDatabase()
    try:
        info = db.verify_connectivity()
        print(f"Connected to Neo4j: {info['uri']} (database={info['database']})")
        if info.get("server"):
            srv = info["server"]
            print(f"Server: {srv.get('name')} {srv.get('versions')} ({srv.get('edition')})")
        if args.apply_constraints:
            count = db.apply_constraints()
            print(f"Applied {count} constraint/index statements.")
        if args.counts:
            print("Node counts:", db.get_label_counts())
            print("Relationship counts:", db.get_relationship_counts())
        return 0
    except (ValueError, AuthError, ServiceUnavailable, Neo4jError) as exc:
        print(f"Neo4j connection failed: {exc}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
