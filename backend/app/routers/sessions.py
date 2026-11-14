"""Reading sessions: start one, show the current section, move forward, and track progress."""

import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from app import repository as repo
from app.deps import get_db
from app.routers.responses import suggested_next
from app.schemas import CurrentSectionOut, LatestAttempt, SessionIn, SessionOut

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("", status_code=201, response_model=SessionOut)
def start_session(body: SessionIn, db: sqlite3.Connection = Depends(get_db)):
    """Start reading a document from its first section (FR-SE-3)."""
    if repo.get_document(db, body.document_id) is None:
        raise HTTPException(404, "That reading wasn't found.")
    session_id = repo.create_session(db, body.document_id)
    return repo.get_session(db, session_id)


@router.get("", response_model=list[SessionOut])
def list_sessions(db: sqlite3.Connection = Depends(get_db)):
    """All sessions, most recently used first, so a student can pick up where they left off (FR-PR-2)."""
    return repo.list_sessions(db)


@router.get("/{session_id}/current-section", response_model=CurrentSectionOut)
def current_section(session_id: int, db: sqlite3.Connection = Depends(get_db)):
    """The section the student should read now, plus their latest attempt at it (FR-SE-4, FR-SE-5)."""
    session = _require(db, session_id)
    section = repo.get_section(db, session["document_id"], session["current_section_number"])
    latest = repo.latest_response(db, session_id, section["section_id"])
    attempt = None
    if latest:
        row, feedback = latest
        attempt = LatestAttempt(
            response_id=row["response_id"],
            response_text=row["response_text"],
            input_type=row["input_type"],
            feedback=feedback,
            suggested_next=suggested_next(feedback, section["section_number"], session["total_sections"]),
        )
    return CurrentSectionOut(
        session_id=session_id,
        document_title=session["document_title"],
        status=session["status"],
        section_id=section["section_id"],
        section_number=section["section_number"],
        total_sections=session["total_sections"],
        section_text=section["section_text"],
        latest_attempt=attempt,
    )


@router.post("/{session_id}/advance", response_model=SessionOut)
def advance(session_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Go to the next section after getting feedback, or finish after the last one (FR-SE-6, FR-SE-7)."""
    session = _require(db, session_id)
    if session["status"] == "completed":
        raise HTTPException(409, "You already finished this reading.")
    section = repo.get_section(db, session["document_id"], session["current_section_number"])
    if repo.latest_response(db, session_id, section["section_id"]) is None:
        raise HTTPException(409, "Explain this section in your own words before moving on.")
    repo.advance_session(db, session_id, session["total_sections"])
    return repo.get_session(db, session_id)


@router.get("/{session_id}/progress", response_model=SessionOut)
def progress(session_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Basic progress: sections completed out of the total (FR-PR-3)."""
    return _require(db, session_id)


def _require(db: sqlite3.Connection, session_id: int) -> dict:
    session = repo.get_session(db, session_id)
    if session is None:
        raise HTTPException(404, "That reading session wasn't found.")
    return session
