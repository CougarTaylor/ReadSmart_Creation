"""Reader profiles saved on this computer: list, add, change grade, and remove readers."""

import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from app import repository as repo
from app.config import Settings
from app.deps import get_db, get_settings
from app.routers.documents import prepare_sections, section_words
from app.schemas import UserGradeIn, UserIn, UserOut

router = APIRouter(prefix="/users", tags=["readers"])


@router.get("", response_model=list[UserOut])
def list_users(db: sqlite3.Connection = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Everyone who has a reader profile on this computer, by name."""
    return [_out(row, settings) for row in repo.list_users(db)]


@router.post("", status_code=201, response_model=UserOut)
def create_user(body: UserIn, db: sqlite3.Connection = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Add a reader profile with their grade. Names must be unique (ignoring capital letters)."""
    try:
        user_id = repo.create_user(db, body.name, body.grade)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            409, f'There is already a reader named "{body.name}". Pick that name from the list, or use another name.'
        ) from exc
    return _out(repo.get_user(db, user_id), settings)


@router.patch("/{user_id}", response_model=UserOut)
def change_grade(
    user_id: int,
    body: UserGradeIn,
    db: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Change a reader's grade. It can be changed at any time.

    New readings use the new grade's section size. Readings the student has
    started but not answered yet switch to it too. Readings with answers keep
    their sections, so saved answers still match the text they were about.
    """
    if not repo.set_user_grade(db, user_id, body.grade):
        raise HTTPException(404, "That reader wasn't found.")
    for session in repo.unstarted_sessions(db, user_id, body.grade):
        prepare_sections(db, settings, session["document_id"], body.grade)
        repo.set_session_grade(db, session["session_id"], body.grade)
    return _out(repo.get_user(db, user_id), settings)


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Remove a reader and everything saved for them: readings, answers, and feedback."""
    if not repo.delete_user(db, user_id):
        raise HTTPException(404, "That reader wasn't found.")


def _out(row: sqlite3.Row, settings: Settings) -> dict:
    return {**dict(row), "section_words": section_words(settings, row["grade"])}
