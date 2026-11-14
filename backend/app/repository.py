"""All SQL queries live here, so the routers never write SQL themselves."""

import json
import sqlite3

from app.services.evaluator import Correction, Feedback
from app.services.sectioning import Section

# --- Documents --------------------------------------------------------------

_DOCUMENT_COLUMNS = """
    d.id AS document_id, d.title, d.source_type, d.original_filename, d.word_count, d.created_at,
    (SELECT COUNT(*) FROM sections s WHERE s.document_id = d.id) AS section_count
"""


def create_document(
    conn: sqlite3.Connection,
    *,
    title: str,
    source_type: str,
    original_filename: str | None,
    text: str,
    word_count: int,
    sections: list[Section],
) -> int:
    with conn:  # one transaction: the document and all its sections, or nothing
        cursor = conn.execute(
            "INSERT INTO documents (title, source_type, original_filename, extracted_text, word_count) "
            "VALUES (?, ?, ?, ?, ?)",
            (title, source_type, original_filename, text, word_count),
        )
        document_id = cursor.lastrowid
        conn.executemany(
            "INSERT INTO sections (document_id, section_number, section_text, word_count) VALUES (?, ?, ?, ?)",
            [(document_id, s.number, s.text, s.word_count) for s in sections],
        )
    return document_id


def get_document(conn: sqlite3.Connection, document_id: int) -> sqlite3.Row | None:
    return conn.execute(f"SELECT {_DOCUMENT_COLUMNS} FROM documents d WHERE d.id = ?", (document_id,)).fetchone()


def list_documents(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(f"SELECT {_DOCUMENT_COLUMNS} FROM documents d ORDER BY d.id DESC").fetchall()


def delete_document(conn: sqlite3.Connection, document_id: int) -> bool:
    with conn:
        cursor = conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
    return cursor.rowcount > 0


def list_sections(conn: sqlite3.Connection, document_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT id AS section_id, section_number, section_text, word_count "
        "FROM sections WHERE document_id = ? ORDER BY section_number",
        (document_id,),
    ).fetchall()


# --- Reading sessions -------------------------------------------------------

_SESSION_COLUMNS = """
    rs.id AS session_id, rs.document_id, d.title AS document_title, rs.status,
    rs.current_section_number, rs.started_at, rs.updated_at, rs.completed_at,
    (SELECT COUNT(*) FROM sections s WHERE s.document_id = rs.document_id) AS total_sections,
    (SELECT COUNT(*) FROM responses r WHERE r.session_id = rs.id) AS responses_submitted
"""


def create_session(conn: sqlite3.Connection, document_id: int) -> int:
    with conn:
        cursor = conn.execute("INSERT INTO reading_sessions (document_id) VALUES (?)", (document_id,))
    return cursor.lastrowid


def get_session(conn: sqlite3.Connection, session_id: int) -> dict | None:
    row = conn.execute(
        f"SELECT {_SESSION_COLUMNS} FROM reading_sessions rs JOIN documents d ON d.id = rs.document_id "
        "WHERE rs.id = ?",
        (session_id,),
    ).fetchone()
    return _with_progress(row) if row else None


def list_sessions(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        f"SELECT {_SESSION_COLUMNS} FROM reading_sessions rs JOIN documents d ON d.id = rs.document_id "
        "ORDER BY rs.updated_at DESC, rs.id DESC"
    ).fetchall()
    return [_with_progress(row) for row in rows]


def _with_progress(row: sqlite3.Row) -> dict:
    session = dict(row)
    if session["status"] == "completed":
        session["sections_completed"] = session["total_sections"]
    else:
        session["sections_completed"] = session["current_section_number"] - 1
    return session


def get_section(conn: sqlite3.Connection, document_id: int, section_number: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT id AS section_id, section_number, section_text, word_count "
        "FROM sections WHERE document_id = ? AND section_number = ?",
        (document_id, section_number),
    ).fetchone()


def advance_session(conn: sqlite3.Connection, session_id: int, total_sections: int) -> None:
    """Move to the next section, or mark the session completed after the last one."""
    with conn:
        conn.execute(
            """
            UPDATE reading_sessions SET
                status = CASE WHEN current_section_number >= ? THEN 'completed' ELSE status END,
                completed_at = CASE WHEN current_section_number >= ? THEN CURRENT_TIMESTAMP ELSE completed_at END,
                current_section_number = MIN(current_section_number + 1, ?),
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (total_sections, total_sections, total_sections, session_id),
        )


# --- Responses and feedback -----------------------------------------------


def save_response_with_feedback(
    conn: sqlite3.Connection,
    *,
    session_id: int,
    section_id: int,
    response_text: str,
    input_type: str,
    feedback: Feedback,
    evaluator: str,
) -> int:
    with conn:
        cursor = conn.execute(
            "INSERT INTO responses (session_id, section_id, response_text, input_type) VALUES (?, ?, ?, ?)",
            (session_id, section_id, response_text, input_type),
        )
        response_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO feedback (response_id, praise, understood, corrections, missed_details, next_step, "
            "ready_for_next, evaluator) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                response_id,
                feedback.praise,
                json.dumps(feedback.understood),
                json.dumps([c.model_dump() for c in feedback.corrections]),
                json.dumps(feedback.missed_details),
                feedback.next_step,
                int(feedback.ready_for_next),
                evaluator,
            ),
        )
        conn.execute("UPDATE reading_sessions SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (session_id,))
    return response_id


def latest_response(conn: sqlite3.Connection, session_id: int, section_id: int) -> tuple[sqlite3.Row, Feedback] | None:
    row = conn.execute(
        """
        SELECT r.id AS response_id, r.response_text, r.input_type,
               f.praise, f.understood, f.corrections, f.missed_details, f.next_step, f.ready_for_next
        FROM responses r JOIN feedback f ON f.response_id = r.id
        WHERE r.session_id = ? AND r.section_id = ?
        ORDER BY r.id DESC LIMIT 1
        """,
        (session_id, section_id),
    ).fetchone()
    if row is None:
        return None
    feedback = Feedback(
        praise=row["praise"],
        understood=json.loads(row["understood"]),
        corrections=[Correction(**c) for c in json.loads(row["corrections"])],
        missed_details=json.loads(row["missed_details"]),
        next_step=row["next_step"],
        ready_for_next=bool(row["ready_for_next"]),
    )
    return row, feedback
