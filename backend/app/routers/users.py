"""Reader profiles saved on this computer: list, add, and remove readers."""

import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from app import repository as repo
from app.deps import get_db
from app.schemas import UserIn, UserOut

router = APIRouter(prefix="/users", tags=["readers"])


@router.get("", response_model=list[UserOut])
def list_users(db: sqlite3.Connection = Depends(get_db)):
    """Everyone who has a reader profile on this computer, by name."""
    return [dict(row) for row in repo.list_users(db)]


@router.post("", status_code=201, response_model=UserOut)
def create_user(body: UserIn, db: sqlite3.Connection = Depends(get_db)):
    """Add a reader profile. Names must be unique (ignoring capital letters)."""
    try:
        user_id = repo.create_user(db, body.name)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            409, f'There is already a reader named "{body.name}". Pick that name from the list, or use another name.'
        ) from exc
    return dict(repo.get_user(db, user_id))


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Remove a reader and everything saved for them: readings, answers, and feedback."""
    if not repo.delete_user(db, user_id):
        raise HTTPException(404, "That reader wasn't found.")
