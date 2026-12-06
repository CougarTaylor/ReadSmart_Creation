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

    - Reader profiles added documents.user_id. Existing readings get no owner,
      and the first reader profile created afterwards takes them over (see
      repository.create_user).
    - Grade levels added a grade to readers, sessions, and sections. Everything
      that existed before was made at the grade 6 section size, so it gets grade 6.
    """
    if "user_id" not in _columns(conn, "documents"):
        conn.execute("ALTER TABLE documents ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE")
    if "grade" not in _columns(conn, "users"):
        conn.execute("ALTER TABLE users ADD COLUMN grade INTEGER NOT NULL DEFAULT 6 CHECK (grade BETWEEN 4 AND 8)")
    if "grade" not in _columns(conn, "reading_sessions"):
        conn.execute(
            "ALTER TABLE reading_sessions ADD COLUMN grade INTEGER NOT NULL DEFAULT 6 CHECK (grade BETWEEN 4 AND 8)"
        )
    if "grade" not in _columns(conn, "sections"):
        _add_grade_to_sections(conn)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_user ON documents(user_id)")


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _add_grade_to_sections(conn: sqlite3.Connection) -> None:
    """Rebuild the sections table with a grade column.

    SQLite can't change a table's UNIQUE rule in place, so the rows are copied
    into a new table that replaces the old one. Foreign keys are switched off
    while the old table is dropped; otherwise SQLite would also delete every
    answer that points at a section (ON DELETE CASCADE).
    """
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.executescript(
            """
            BEGIN;
            CREATE TABLE sections_with_grade (
                id             INTEGER PRIMARY KEY,
                document_id    INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                grade          INTEGER NOT NULL CHECK (grade BETWEEN 4 AND 8),
                section_number INTEGER NOT NULL,
                section_text   TEXT NOT NULL,
                word_count     INTEGER NOT NULL,
                UNIQUE (document_id, grade, section_number)
            );
            INSERT INTO sections_with_grade (id, document_id, grade, section_number, section_text, word_count)
                SELECT id, document_id, 6, section_number, section_text, word_count FROM sections;
            DROP TABLE sections;
            ALTER TABLE sections_with_grade RENAME TO sections;
            COMMIT;
            """
        )
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    if conn.execute("PRAGMA foreign_key_check").fetchall():
        raise RuntimeError("The database upgrade left answers pointing at missing sections.")
