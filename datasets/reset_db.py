"""Reset the Neo4j database (and optionally reload the synthetic dataset)."""

from __future__ import annotations

import argparse

from backend.database import Neo4jDatabase
from datasets.load_neo4j import load_into_neo4j


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset NeuroVault AI Neo4j database")
    parser.add_argument(
        "--reload",
        action="store_true",
        help="Reload constraints and synthetic Nexora Technologies dataset after clearing",
    )
    args = parser.parse_args()

    db = Neo4jDatabase()
    try:
        db.verify_connectivity()
        deleted = db.reset_database()
        print(f"Cleared database: deleted {deleted} nodes.")
        if args.reload:
            summary = load_into_neo4j(db)
            print("Reloaded synthetic dataset. Node counts:", summary["labels"])
        return 0
    except Exception as exc:
        print(f"Reset failed: {exc}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
