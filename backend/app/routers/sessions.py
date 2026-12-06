"""Reading sessions: start one, show the current section, move forward, and track progress.

Every endpoint works for the current reader only (the X-ReadSmart-User header).
"""

import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from app import repository as repo
from app.config import Settings
from app.deps import get_current_user, get_db, get_settings
from app.routers.documents import prepare_sections
from app.routers.responses import suggested_next
from app.schemas import CurrentSectionOut, LatestAttempt, SessionIn, SessionOut

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("", status_code=201, response_model=SessionOut)
def start_session(
    body: SessionIn,
    db: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_settings),
    user: sqlite3.Row = Depends(get_current_user),
):
    """Start reading a document from its first section, using the reader's grade (FR-SE-3)."""
    if repo.get_document(db, body.document_id, user["user_id"], user["grade"]) is None:
        raise HTTPException(404, "That reading wasn't found.")
    prepare_sections(db, settings, body.document_id, user["grade"])
    session_id = repo.create_session(db, body.document_id, user["grade"])
    return repo.get_session(db, session_id, user["user_id"])


@router.get("", response_model=list[SessionOut])
def list_sessions(db: sqlite3.Connection = Depends(get_db), user: sqlite3.Row = Depends(get_current_user)):
    """The reader's sessions, most recently used first, so they can pick up where they left off (FR-PR-2)."""
    return repo.list_sessions(db, user["user_id"])


@router.get("/{session_id}/current-section", response_model=CurrentSectionOut)
def current_section(
    session_id: int, db: sqlite3.Connection = Depends(get_db), user: sqlite3.Row = Depends(get_current_user)
):
    """The section the student should read now, plus their latest attempt at it (FR-SE-4, FR-SE-5)."""
    session = require_session(db, session_id, user)
    section = repo.get_section(db, session["document_id"], session["grade"], session["current_section_number"])
    latest = repo.latest_response(db, session_id, section["section_id"])
    attempt = None
    if latest:
        attempt = LatestAttempt(
            **latest,
            suggested_next=suggested_next(latest["feedback"], section["section_number"], session["total_sections"]),
        )
    return CurrentSectionOut(
        session_id=session_id,
        document_title=session["document_title"],
        grade=session["grade"],
        status=session["status"],
        section_id=section["section_id"],
        section_number=section["section_number"],
        total_sections=session["total_sections"],
        section_text=section["section_text"],
        latest_attempt=attempt,
    )


@router.post("/{session_id}/advance", response_model=SessionOut)
def advance(session_id: int, db: sqlite3.Connection = Depends(get_db), user: sqlite3.Row = Depends(get_current_user)):
    """Go to the next section after getting feedback, or finish after the last one (FR-SE-6, FR-SE-7)."""
    session = require_session(db, session_id, user)
    if session["status"] == "completed":
        raise HTTPException(409, "You already finished this reading.")
    section = repo.get_section(db, session["document_id"], session["grade"], session["current_section_number"])
    if repo.latest_response(db, session_id, section["section_id"]) is None:
        raise HTTPException(409, "Explain this section in your own words before moving on.")
    repo.advance_session(db, session_id, session["total_sections"])
    return repo.get_session(db, session_id, user["user_id"])


@router.get("/{session_id}/progress", response_model=SessionOut)
def progress(session_id: int, db: sqlite3.Connection = Depends(get_db), user: sqlite3.Row = Depends(get_current_user)):
    """Basic progress: sections completed out of the total (FR-PR-3)."""
    return require_session(db, session_id, user)


def require_session(db: sqlite3.Connection, session_id: int, user: sqlite3.Row) -> dict:
    session = repo.get_session(db, session_id, user["user_id"])
    if session is None:
        raise HTTPException(404, "That reading session wasn't found.")
    return session
