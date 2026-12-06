"""Submit a student's explanation of a section and get AI feedback."""

import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from app import repository as repo
from app.deps import get_current_user, get_db, get_evaluator
from app.schemas import EvaluateIn, ResponseIn, ResponseOut
from app.services.evaluator import EvaluationError, Evaluator, Feedback

router = APIRouter(tags=["responses"])


@router.post("/responses", response_model=ResponseOut)
def submit_response(
    body: ResponseIn,
    db: sqlite3.Connection = Depends(get_db),
    user: sqlite3.Row = Depends(get_current_user),
    evaluator: Evaluator = Depends(get_evaluator),
):
    """Evaluate a response to the session's current section, then save both (FR-AI-1, FR-PR-1)."""
    session = repo.get_session(db, body.session_id, user["user_id"])
    if session is None:
        raise HTTPException(404, "That reading session wasn't found.")
    if session["status"] == "completed":
        raise HTTPException(409, "You already finished this reading.")
    section = repo.get_section(db, session["document_id"], session["grade"], session["current_section_number"])
    if section["section_id"] != body.section_id:
        raise HTTPException(409, "That isn't the section you're on now. Refresh the page to keep going.")

    try:
        feedback = evaluator.evaluate(section["section_text"], body.response_text)
    except EvaluationError as exc:
        # Nothing is saved, so the student can simply submit again (FR-AI-7).
        raise HTTPException(502, str(exc)) from exc

    response_id = repo.save_response_with_feedback(
        db,
        session_id=body.session_id,
        section_id=body.section_id,
        response_text=body.response_text,
        input_type=body.input_type,
        feedback=feedback,
        evaluator=evaluator.name,
    )
    return ResponseOut(
        response_id=response_id,
        section_number=section["section_number"],
        total_sections=session["total_sections"],
        feedback=feedback,
        suggested_next=suggested_next(feedback, section["section_number"], session["total_sections"]),
    )


@router.post("/evaluate", response_model=Feedback)
def evaluate(body: EvaluateIn, evaluator: Evaluator = Depends(get_evaluator)):
    """Evaluate a response against any section text without saving anything. Handy for testing prompts."""
    try:
        return evaluator.evaluate(body.section_text, body.response_text)
    except EvaluationError as exc:
        raise HTTPException(502, str(exc)) from exc


def suggested_next(feedback: Feedback, section_number: int, total_sections: int) -> str:
    """Which button the interface should highlight. This is guidance, never a grade."""
    if not feedback.ready_for_next:
        return "try_again"
    return "finish" if section_number >= total_sections else "next_section"
