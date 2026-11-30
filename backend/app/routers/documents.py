"""Add reading material (pasted text or an uploaded file) and look it up.

Every endpoint works for the current reader only (the X-ReadSmart-User header).
"""

import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app import repository as repo
from app.config import Settings
from app.deps import get_current_user, get_db, get_settings
from app.schemas import DocumentOut, SectionOut, TextDocumentIn
from app.services.extraction import ExtractedText, ExtractionError, extract_from_file, extract_from_text
from app.services.sectioning import split_into_sections

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", status_code=201, response_model=DocumentOut)
def create_from_text(
    body: TextDocumentIn,
    db: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_settings),
    user: sqlite3.Row = Depends(get_current_user),
):
    """Add a reading passage that was pasted or typed (FR-IN-1)."""
    try:
        extracted = extract_from_text(body.text)
    except ExtractionError as exc:
        raise HTTPException(400, str(exc)) from exc
    title = clean_title(body.title) or title_from_text(extracted.text)
    return _save(db, settings, user, extracted, title, original_filename=None)


@router.post("/upload", status_code=201, response_model=DocumentOut)
def create_from_file(
    file: UploadFile = File(description="A .pdf, .docx, or .txt file"),
    title: str | None = Form(default=None, max_length=200),
    db: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_settings),
    user: sqlite3.Row = Depends(get_current_user),
):
    """Upload a PDF, Word, or text file and extract its text (FR-IN-2, FR-IN-3)."""
    data = file.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"That file is too big. The limit is {settings.max_upload_mb} MB.")
    filename = Path(file.filename or "upload").name
    try:
        extracted = extract_from_file(filename, data)
    except ExtractionError as exc:
        raise HTTPException(400, str(exc)) from exc
    title = clean_title(title) or title_from_heading(extracted.text) or title_from_filename(filename)
    return _save(db, settings, user, extracted, title, original_filename=filename)


@router.get("", response_model=list[DocumentOut])
def list_documents(db: sqlite3.Connection = Depends(get_db), user: sqlite3.Row = Depends(get_current_user)):
    return [dict(row) for row in repo.list_documents(db, user["user_id"])]


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(
    document_id: int, db: sqlite3.Connection = Depends(get_db), user: sqlite3.Row = Depends(get_current_user)
):
    return dict(_require(db, document_id, user))


@router.get("/{document_id}/sections", response_model=list[SectionOut])
def list_sections(
    document_id: int, db: sqlite3.Connection = Depends(get_db), user: sqlite3.Row = Depends(get_current_user)
):
    _require(db, document_id, user)
    return [dict(row) for row in repo.list_sections(db, document_id)]


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: int, db: sqlite3.Connection = Depends(get_db), user: sqlite3.Row = Depends(get_current_user)
):
    """Delete a reading and everything saved with it: sessions, responses, and feedback."""
    if not repo.delete_document(db, document_id, user["user_id"]):
        raise HTTPException(404, "That reading wasn't found.")


def _require(db: sqlite3.Connection, document_id: int, user: sqlite3.Row) -> sqlite3.Row:
    row = repo.get_document(db, document_id, user["user_id"])
    if row is None:
        raise HTTPException(404, "That reading wasn't found.")
    return row


def _save(
    db: sqlite3.Connection,
    settings: Settings,
    user: sqlite3.Row,
    extracted: ExtractedText,
    title: str,
    original_filename: str | None,
):
    sections = split_into_sections(extracted.text, settings.section_target_words)
    document_id = repo.create_document(
        db,
        user_id=user["user_id"],
        title=title,
        source_type=extracted.source_type,
        original_filename=original_filename,
        text=extracted.text,
        word_count=extracted.word_count,
        sections=sections,
    )
    return dict(repo.get_document(db, document_id, user["user_id"]))


def clean_title(title: str | None) -> str:
    return " ".join((title or "").split())[:200]


def title_from_heading(text: str) -> str:
    """The first line, if it looks like a title rather than a sentence."""
    first_line = text.split("\n", 1)[0].strip()
    if 0 < len(first_line.split()) <= 10 and not first_line.endswith((".", "!", "?")):
        return clean_title(first_line)
    return ""


def title_from_filename(filename: str) -> str:
    stem = clean_title(Path(filename).stem.replace("_", " ").replace("-", " "))
    return stem[:1].upper() + stem[1:] if stem else "Untitled reading"


def title_from_text(text: str) -> str:
    """Use the first line if it looks like a title, otherwise the first few words."""
    words = text.split()
    return title_from_heading(text) or clean_title(" ".join(words[:6]) + ("..." if len(words) > 6 else ""))
