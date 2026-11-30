"""SQLite connection helpers.

SQLite keeps the whole database in one file (backend/data/readsmart.db by
default), so there is no separate database server to install or run.
"""

import sqlite3
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(database_path: Path) -> sqlite3.Connection:
    # FastAPI may run a request's code on more than one worker thread, so the
    # same-thread check is turned off. Each request still gets its own connection.
    conn = sqlite3.connect(database_path, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row  # lets code read columns by name: row["title"]
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite leaves foreign keys off by default
    return conn


def init_db(database_path: Path) -> None:
    """Create the database file and tables if they don't exist yet."""
    database_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(database_path)
    try:
        conn.executescript(SCHEMA_PATH.read_text())
        upgrade(conn)
        conn.commit()
    finally:
        conn.close()


def upgrade(conn: sqlite3.Connection) -> None:
    """Bring a database made by an older version of ReadSmart up to date.

    Reader profiles added documents.user_id. Older databases get the column
    here, with no owner for their existing readings. The first reader profile
    created afterwards takes over those readings (see repository.create_user).
    """
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(documents)")}
    if "user_id" not in columns:
        conn.execute("ALTER TABLE documents ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_user ON documents(user_id)")
