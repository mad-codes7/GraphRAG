"""Persistent revision publication state. Old versions remain intact for history."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3


class RevisionStore:
    def __init__(self, path: str | Path = "data/revisions.sqlite3"):
        self.path = Path(path)

    @contextmanager
    def connection(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path, timeout=15) as connection:
            connection.row_factory = sqlite3.Row
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS revisions (
                    document_id TEXT PRIMARY KEY, root_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    previous_id TEXT, filename TEXT NOT NULL, state TEXT NOT NULL,
                    created_at TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(root_id, revision)
                );
                CREATE TABLE IF NOT EXISTS knowledge_state (id INTEGER PRIMARY KEY, generation INTEGER NOT NULL);
                INSERT OR IGNORE INTO knowledge_state VALUES (1, 0);
            """)
            yield connection

    def register(self, document_id: str, filename: str, previous_id: str | None = None):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute("SELECT * FROM revisions WHERE document_id=?", (document_id,)).fetchone()
            if existing:
                if existing["state"] in {"failed", "deleted"}:
                    if existing["previous_id"]:
                        previous = connection.execute("SELECT active FROM revisions WHERE document_id=?", (existing["previous_id"],)).fetchone()
                        if not previous or not previous[0]:
                            raise ValueError("Replace the current active version of this document.")
                    if connection.execute("SELECT 1 FROM revisions WHERE root_id=? AND state='processing' AND document_id<>?", (existing["root_id"], document_id)).fetchone():
                        raise ValueError("A replacement for this document is already processing.")
                    connection.execute("UPDATE revisions SET state='processing', active=0 WHERE document_id=?", (document_id,))
                    self._bump(connection)
                return dict(existing)
            now = datetime.now(timezone.utc).isoformat()
            root_id, revision = document_id, 1
            if previous_id:
                previous = connection.execute("SELECT * FROM revisions WHERE document_id=?", (previous_id,)).fetchone()
                if previous is None:
                    connection.execute("INSERT INTO revisions VALUES (?, ?, 1, NULL, ?, 'completed', ?, 1)", (previous_id, previous_id, filename, now))
                    root_id = previous_id
                else:
                    if not previous["active"]:
                        raise ValueError("Replace the current active version of this document.")
                    root_id = previous["root_id"]
                if connection.execute("SELECT 1 FROM revisions WHERE root_id=? AND state='processing'", (root_id,)).fetchone():
                    raise ValueError("A replacement for this document is already processing.")
                revision = connection.execute("SELECT MAX(revision)+1 FROM revisions WHERE root_id=?", (root_id,)).fetchone()[0]
            connection.execute("INSERT INTO revisions VALUES (?, ?, ?, ?, ?, 'processing', ?, 0)", (document_id, root_id, revision, previous_id, filename, now))
            self._bump(connection)
            return {"document_id": document_id, "root_id": root_id, "revision": revision, "previous_id": previous_id}

    def publish(self, document_id: str):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            record = connection.execute("SELECT * FROM revisions WHERE document_id=?", (document_id,)).fetchone()
            if record and record["state"] == "processing":
                if record["previous_id"]:
                    previous = connection.execute("SELECT active FROM revisions WHERE document_id=?", (record["previous_id"],)).fetchone()
                    if not previous or not previous[0]:
                        raise ValueError("The preceding revision is no longer active")
                connection.execute("UPDATE revisions SET active=0 WHERE root_id=?", (record["root_id"],))
                connection.execute("UPDATE revisions SET active=1, state='completed' WHERE document_id=?", (document_id,))
                self._bump(connection)

    def mark(self, document_id: str, state: str):
        if state not in {"failed", "deleted"}:
            raise ValueError("Invalid revision state")
        with self.connection() as connection:
            connection.execute("UPDATE revisions SET state=?, active=0 WHERE document_id=?", (state, document_id))
            self._bump(connection)

    def history(self, document_id: str) -> list[dict]:
        if not self.path.exists():
            return []
        with self.connection() as connection:
            return [dict(row) for row in connection.execute("SELECT * FROM revisions WHERE root_id=(SELECT root_id FROM revisions WHERE document_id=?) ORDER BY revision DESC", (document_id,))]

    def pending(self) -> list[dict]:
        if not self.path.exists():
            return []
        with self.connection() as connection:
            return [dict(row) for row in connection.execute("SELECT * FROM revisions WHERE state='processing' ORDER BY created_at")]

    def excluded_ids(self) -> list[str]:
        if not self.path.exists():
            return []
        with self.connection() as connection:
            return [row[0] for row in connection.execute("SELECT document_id FROM revisions WHERE active=0")]

    def generation(self) -> int:
        if not self.path.exists():
            return 0
        with self.connection() as connection:
            return connection.execute("SELECT generation FROM knowledge_state WHERE id=1").fetchone()[0]

    def invalidate(self):
        with self.connection() as connection:
            self._bump(connection)

    @staticmethod
    def _bump(connection):
        connection.execute("UPDATE knowledge_state SET generation=generation+1 WHERE id=1")


revisions = RevisionStore()
