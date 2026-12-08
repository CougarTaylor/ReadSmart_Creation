"""Study guides: the "What you did well" and "Details you missed" points from one reading.

A study guide uses the newest answer to each section, following the latest pass
through the reading (the same rule as Things to work on). Every endpoint works
for the current reader only (the X-ReadSmart-User header).
"""

import sqlite3
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from app import repository as repo
from app.deps import get_current_user, get_db
from app.schemas import StudyGuideOut, StudyGuideSection
from app.services.study_guide import DOCX_MEDIA_TYPE, content_disposition, study_guide_docx

router = APIRouter(prefix="/documents", tags=["study guide"])


@router.get("/{document_id}/study-guide", response_model=StudyGuideOut)
def study_guide(
    document_id: int, db: sqlite3.Connection = Depends(get_db), user: sqlite3.Row = Depends(get_current_user)
):
    """The points from the newest answer to each section of one reading, in reading order."""
    return build_study_guide(db, document_id, user)


@router.get(
    "/{document_id}/study-guide.docx",
    response_class=Response,
    responses={200: {"content": {DOCX_MEDIA_TYPE: {}}, "description": "The study guide as a Word document."}},
)
def download_study_guide(
    document_id: int, db: sqlite3.Connection = Depends(get_db), user: sqlite3.Row = Depends(get_current_user)
):
    """The same study guide as a Word document to keep, print, or edit."""
    guide = build_study_guide(db, document_id, user)
    if not guide.sections:
        raise HTTPException(409, "Explain at least one section of this reading first. Then you can make a study guide.")
    return Response(
        study_guide_docx(guide, date.today()),
        media_type=DOCX_MEDIA_TYPE,
        headers={"Content-Disposition": content_disposition(guide.document_title)},
    )


def build_study_guide(db: sqlite3.Connection, document_id: int, user: sqlite3.Row) -> StudyGuideOut:
    answers = repo.latest_answer_per_section(db, user["user_id"], document_id=document_id)
    if answers:
        grade = answers[0]["grade"]
    else:  # nothing answered yet: describe the reading at the grade of its newest session
        sessions = [s for s in repo.list_sessions(db, user["user_id"]) if s["document_id"] == document_id]
        grade = sessions[0]["grade"] if sessions else user["grade"]
    document = repo.get_document(db, document_id, user["user_id"], grade)
    if document is None:
        raise HTTPException(404, "That reading wasn't found.")

    answers.sort(key=lambda answer: answer["section_number"])
    return StudyGuideOut(
        document_id=document_id,
        document_title=document["title"],
        reader_name=user["name"],
        grade=grade,
        total_sections=document["section_count"],
        sections_answered=len(answers),
        sections=[
            StudyGuideSection(
                section_number=answer["section_number"],
                session_id=answer["session_id"],
                answered_at=answer["submitted_at"],
                understood=answer["feedback"].understood,
                missed_details=answer["feedback"].missed_details,
            )
            for answer in answers
        ],
    )
