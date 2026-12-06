"""Look back at past answers and feedback, and see what to work on.

Every endpoint works for the current reader only (the X-ReadSmart-User header).
"""

import sqlite3

from fastapi import APIRouter, Depends, Query

from app import repository as repo
from app.deps import get_current_user, get_db
from app.routers.sessions import require_session
from app.schemas import SectionHistory, SessionHistoryOut, WorkOnItem
from app.services.evaluator import Feedback

router = APIRouter(tags=["review"])


@router.get("/sessions/{session_id}/history", response_model=SessionHistoryOut)
def session_history(
    session_id: int, db: sqlite3.Connection = Depends(get_db), user: sqlite3.Row = Depends(get_current_user)
):
    """Every section the student has reached in this session, with all of their answers and feedback."""
    session = require_session(db, session_id, user)
    reached = session["total_sections"] if session["status"] == "completed" else session["current_section_number"]
    attempts = repo.session_responses(db, session_id)
    sections = [
        SectionHistory(
            section_id=section["section_id"],
            section_number=section["section_number"],
            section_text=section["section_text"],
            attempts=[a for a in attempts if a["section_id"] == section["section_id"]],
        )
        for section in repo.list_sections(db, session["document_id"], session["grade"])
        if section["section_number"] <= reached
    ]
    return SessionHistoryOut(session=session, sections=sections)


@router.get("/work-on", response_model=list[WorkOnItem])
def work_on(
    limit: int = Query(default=50, ge=1, le=200),
    db: sqlite3.Connection = Depends(get_db),
    user: sqlite3.Row = Depends(get_current_user),
):
    """Sections whose most recent feedback still has something to practice, newest first.

    Only the newest answer to each section counts. Explaining a section again
    and getting it right (no corrections or missed details) removes it from
    this list.
    """
    items = []
    for attempt in repo.latest_answer_per_section(db, user["user_id"]):
        feedback: Feedback = attempt["feedback"]
        if not needs_work(feedback):
            continue
        items.append(
            WorkOnItem(
                document_id=attempt["document_id"],
                document_title=attempt["document_title"],
                session_id=attempt["session_id"],
                section_id=attempt["section_id"],
                section_number=attempt["section_number"],
                total_sections=attempt["total_sections"],
                submitted_at=attempt["submitted_at"],
                response_text=attempt["response_text"],
                corrections=feedback.corrections,
                missed_details=feedback.missed_details,
                next_step=feedback.next_step,
                ready_for_next=feedback.ready_for_next,
            )
        )
        if len(items) == limit:
            break
    return items


def needs_work(feedback: Feedback) -> bool:
    return bool(feedback.corrections or feedback.missed_details or not feedback.ready_for_next)
