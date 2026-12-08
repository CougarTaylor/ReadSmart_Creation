"""All SQL queries live here, so the routers never write SQL themselves.

Every reading belongs to a reader profile (documents.user_id). Functions that
look up readings or sessions take the reader's user_id and only return that
reader's rows, so one reader never sees another reader's work.

A reading is split into sections separately for each grade it is read at
(sections.grade), and each reading session remembers its grade.
"""

import json
import sqlite3

from app.services.evaluator import Correction, Feedback
from app.services.sectioning import Section, split_into_sections

# --- Reader profiles --------------------------------------------------------

_USER_COLUMNS = """
    u.id AS user_id, u.name, u.grade, u.created_at,
    (SELECT COUNT(*) FROM documents d WHERE d.user_id = u.id) AS reading_count
"""


def create_user(conn: sqlite3.Connection, name: str, grade: int) -> int:
    """Add a reader. Raises sqlite3.IntegrityError if the name is already taken.

    The very first reader also takes over any readings saved before reader
    profiles were added to ReadSmart, so nothing from earlier is lost.
    """
    with conn:
        is_first = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        user_id = conn.execute("INSERT INTO users (name, grade) VALUES (?, ?)", (name, grade)).lastrowid
        if is_first:
            conn.execute("UPDATE documents SET user_id = ? WHERE user_id IS NULL", (user_id,))
    return user_id


def get_user(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return conn.execute(f"SELECT {_USER_COLUMNS} FROM users u WHERE u.id = ?", (user_id,)).fetchone()


def list_users(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(f"SELECT {_USER_COLUMNS} FROM users u ORDER BY u.name").fetchall()


def set_user_grade(conn: sqlite3.Connection, user_id: int, grade: int) -> bool:
    with conn:
        cursor = conn.execute("UPDATE users SET grade = ? WHERE id = ?", (grade, user_id))
    return cursor.rowcount > 0


def delete_user(conn: sqlite3.Connection, user_id: int) -> bool:
    """Delete a reader and, through ON DELETE CASCADE, all of their readings, answers, and feedback."""
    with conn:
        cursor = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    return cursor.rowcount > 0


# --- Documents --------------------------------------------------------------

# section_count is for one grade, given as the :grade parameter.
_DOCUMENT_COLUMNS = """
    d.id AS document_id, d.title, d.source_type, d.original_filename, d.word_count, d.created_at,
    :grade AS grade,
    (SELECT COUNT(*) FROM sections s WHERE s.document_id = d.id AND s.grade = :grade) AS section_count
"""


def create_document(
    conn: sqlite3.Connection,
    *,
    user_id: int,
    title: str,
    source_type: str,
    original_filename: str | None,
    text: str,
    word_count: int,
    grade: int,
    sections: list[Section],
) -> int:
    with conn:  # one transaction: the document and all its sections, or nothing
        cursor = conn.execute(
            "INSERT INTO documents (user_id, title, source_type, original_filename, extracted_text, word_count) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, title, source_type, original_filename, text, word_count),
        )
        document_id = cursor.lastrowid
        _insert_sections(conn, document_id, grade, sections)
    return document_id


def ensure_sections(conn: sqlite3.Connection, document_id: int, grade: int, target_words: int) -> None:
    """Split a reading at this grade's section size, unless that was done already."""
    done = conn.execute(
        "SELECT 1 FROM sections WHERE document_id = ? AND grade = ? LIMIT 1", (document_id, grade)
    ).fetchone()
    if done:
        return
    text = conn.execute("SELECT extracted_text FROM documents WHERE id = ?", (document_id,)).fetchone()[0]
    with conn:
        _insert_sections(conn, document_id, grade, split_into_sections(text, target_words))


def _insert_sections(conn: sqlite3.Connection, document_id: int, grade: int, sections: list[Section]) -> None:
    conn.executemany(
        "INSERT INTO sections (document_id, grade, section_number, section_text, word_count) VALUES (?, ?, ?, ?, ?)",
        [(document_id, grade, s.number, s.text, s.word_count) for s in sections],
    )


def get_document(conn: sqlite3.Connection, document_id: int, user_id: int, grade: int) -> sqlite3.Row | None:
    return conn.execute(
        f"SELECT {_DOCUMENT_COLUMNS} FROM documents d WHERE d.id = :document_id AND d.user_id = :user_id",
        {"document_id": document_id, "user_id": user_id, "grade": grade},
    ).fetchone()


def list_documents(conn: sqlite3.Connection, user_id: int, grade: int) -> list[sqlite3.Row]:
    return conn.execute(
        f"SELECT {_DOCUMENT_COLUMNS} FROM documents d WHERE d.user_id = :user_id ORDER BY d.id DESC",
        {"user_id": user_id, "grade": grade},
    ).fetchall()


def document_ids(conn: sqlite3.Connection, user_id: int) -> list[int]:
    return [row[0] for row in conn.execute("SELECT id FROM documents WHERE user_id = ?", (user_id,))]


def delete_document(conn: sqlite3.Connection, document_id: int, user_id: int) -> bool:
    with conn:
        cursor = conn.execute("DELETE FROM documents WHERE id = ? AND user_id = ?", (document_id, user_id))
    return cursor.rowcount > 0


def list_sections(conn: sqlite3.Connection, document_id: int, grade: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT id AS section_id, section_number, section_text, word_count "
        "FROM sections WHERE document_id = ? AND grade = ? ORDER BY section_number",
        (document_id, grade),
    ).fetchall()


# --- Reading sessions -------------------------------------------------------

_SESSION_COLUMNS = """
    rs.id AS session_id, rs.document_id, d.title AS document_title, rs.grade, rs.status,
    rs.current_section_number, rs.started_at, rs.updated_at, rs.completed_at,
    (SELECT COUNT(*) FROM sections s WHERE s.document_id = rs.document_id AND s.grade = rs.grade) AS total_sections,
    (SELECT COUNT(*) FROM responses r WHERE r.session_id = rs.id) AS responses_submitted
"""


def create_session(conn: sqlite3.Connection, document_id: int, grade: int) -> int:
    with conn:
        cursor = conn.execute("INSERT INTO reading_sessions (document_id, grade) VALUES (?, ?)", (document_id, grade))
    return cursor.lastrowid


def unstarted_sessions(conn: sqlite3.Connection, user_id: int, grade: int) -> list[sqlite3.Row]:
    """The reader's sessions at another grade that have no answers yet, so they can still change size."""
    return conn.execute(
        """
        SELECT rs.id AS session_id, rs.document_id
        FROM reading_sessions rs JOIN documents d ON d.id = rs.document_id
        WHERE d.user_id = ? AND rs.status = 'in_progress' AND rs.grade != ?
          AND NOT EXISTS (SELECT 1 FROM responses r WHERE r.session_id = rs.id)
        """,
        (user_id, grade),
    ).fetchall()


def set_session_grade(conn: sqlite3.Connection, session_id: int, grade: int) -> None:
    with conn:
        conn.execute(
            "UPDATE reading_sessions SET grade = ?, current_section_number = 1, updated_at = CURRENT_TIMESTAMP "
            "WHERE id = ?",
            (grade, session_id),
        )


def get_session(conn: sqlite3.Connection, session_id: int, user_id: int) -> dict | None:
    row = conn.execute(
        f"SELECT {_SESSION_COLUMNS} FROM reading_sessions rs JOIN documents d ON d.id = rs.document_id "
        "WHERE rs.id = ? AND d.user_id = ?",
        (session_id, user_id),
    ).fetchone()
    return _with_progress(row) if row else None


def list_sessions(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    rows = conn.execute(
        f"SELECT {_SESSION_COLUMNS} FROM reading_sessions rs JOIN documents d ON d.id = rs.document_id "
        "WHERE d.user_id = ? ORDER BY rs.updated_at DESC, rs.id DESC",
        (user_id,),
    ).fetchall()
    return [_with_progress(row) for row in rows]


def _with_progress(row: sqlite3.Row) -> dict:
    session = dict(row)
    if session["status"] == "completed":
        session["sections_completed"] = session["total_sections"]
    else:
        session["sections_completed"] = session["current_section_number"] - 1
    return session


def get_section(conn: sqlite3.Connection, document_id: int, grade: int, section_number: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT id AS section_id, section_number, section_text, word_count "
        "FROM sections WHERE document_id = ? AND grade = ? AND section_number = ?",
        (document_id, grade, section_number),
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

_ATTEMPT_COLUMNS = """
    r.id AS response_id, r.session_id, r.section_id, r.response_text, r.input_type, r.submitted_at,
    f.praise, f.understood, f.corrections, f.missed_details, f.next_step, f.ready_for_next
"""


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


def latest_response(conn: sqlite3.Connection, session_id: int, section_id: int) -> dict | None:
    """The newest answer to one section in one session, with its feedback."""
    row = conn.execute(
        f"""
        SELECT {_ATTEMPT_COLUMNS}
        FROM responses r JOIN feedback f ON f.response_id = r.id
        WHERE r.session_id = ? AND r.section_id = ?
        ORDER BY r.id DESC LIMIT 1
        """,
        (session_id, section_id),
    ).fetchone()
    return _attempt(row) if row else None


def session_responses(conn: sqlite3.Connection, session_id: int) -> list[dict]:
    """Every answer in a session with its feedback, oldest first."""
    rows = conn.execute(
        f"""
        SELECT {_ATTEMPT_COLUMNS}
        FROM responses r JOIN feedback f ON f.response_id = r.id
        WHERE r.session_id = ?
        ORDER BY r.id
        """,
        (session_id,),
    ).fetchall()
    return [_attempt(row) for row in rows]


def latest_answer_per_section(conn: sqlite3.Connection, user_id: int, document_id: int | None = None) -> list[dict]:
    """The reader's newest answer to every section they have answered, newest first.

    Reading a document again at the same grade uses the same sections, so a
    better answer the second time replaces the older one here. After a grade
    change the sections are different, so for each reading only answers at the
    grade of its newest answer count: the list follows the latest pass through
    the reading.

    Pass document_id to get the answers for one reading only.
    """
    rows = conn.execute(
        f"""
        SELECT {_ATTEMPT_COLUMNS},
               s.section_number, s.grade, d.id AS document_id, d.title AS document_title,
               (SELECT COUNT(*) FROM sections s2 WHERE s2.document_id = d.id AND s2.grade = s.grade) AS total_sections
        FROM responses r
        JOIN feedback f ON f.response_id = r.id
        JOIN sections s ON s.id = r.section_id
        JOIN documents d ON d.id = s.document_id
        WHERE d.user_id = :user_id
          AND (:document_id IS NULL OR d.id = :document_id)
          AND r.id = (SELECT MAX(r2.id) FROM responses r2 WHERE r2.section_id = r.section_id)
          AND s.grade = (
              SELECT s3.grade FROM responses r3 JOIN sections s3 ON s3.id = r3.section_id
              WHERE s3.document_id = d.id ORDER BY r3.id DESC LIMIT 1
          )
        ORDER BY r.id DESC
        """,
        {"user_id": user_id, "document_id": document_id},
    ).fetchall()
    return [_attempt(row) for row in rows]


def _attempt(row: sqlite3.Row) -> dict:
    """Turn a responses + feedback row into a dict, with the feedback's JSON lists decoded."""
    attempt = dict(row)
    attempt["feedback"] = Feedback(
        praise=attempt.pop("praise"),
        understood=json.loads(attempt.pop("understood")),
        corrections=[Correction(**c) for c in json.loads(attempt.pop("corrections"))],
        missed_details=json.loads(attempt.pop("missed_details")),
        next_step=attempt.pop("next_step"),
        ready_for_next=bool(attempt.pop("ready_for_next")),
    )
    return attempt
