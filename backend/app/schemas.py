"""Shapes of the JSON the API accepts and returns.

FastAPI uses these Pydantic models to validate requests (bad input gets a
422 error automatically) and to document every endpoint at /docs.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.services.evaluator import Correction, Feedback

MAX_RESPONSE_CHARS = 3000


class HealthOut(BaseModel):
    status: str
    ai_mode: Literal["openai", "demo"]
    ai_ready: bool
    speech_ready: bool


# --- Reader profiles ------------------------------------------------------


class UserIn(BaseModel):
    name: str = Field(description="The reader's name or nickname, as it should appear in the app.")

    @field_validator("name")
    @classmethod
    def _tidy_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Please type a name.")
        if len(value) > 40:
            raise ValueError("Please use a name with 40 characters or fewer.")
        return value


class UserOut(BaseModel):
    user_id: int
    name: str
    created_at: str
    reading_count: int


# --- Documents --------------------------------------------------------------


class TextDocumentIn(BaseModel):
    text: str = Field(description="The reading passage, pasted or typed.", max_length=300_000)
    title: str | None = Field(default=None, max_length=200)


class DocumentOut(BaseModel):
    document_id: int
    title: str
    source_type: Literal["text", "pdf", "docx", "txt"]
    original_filename: str | None
    word_count: int
    section_count: int
    created_at: str


class SectionOut(BaseModel):
    section_id: int
    section_number: int
    section_text: str
    word_count: int


# --- Sessions ---------------------------------------------------------------


class SessionIn(BaseModel):
    document_id: int


class SessionOut(BaseModel):
    session_id: int
    document_id: int
    document_title: str
    status: Literal["in_progress", "completed"]
    current_section_number: int
    total_sections: int
    sections_completed: int
    responses_submitted: int
    started_at: str
    updated_at: str
    completed_at: str | None


class Attempt(BaseModel):
    """One answer the student gave and the feedback they got for it."""

    response_id: int
    response_text: str
    input_type: Literal["typed", "spoken"]
    submitted_at: str
    feedback: Feedback


class LatestAttempt(Attempt):
    suggested_next: Literal["next_section", "try_again", "finish"]


class CurrentSectionOut(BaseModel):
    session_id: int
    document_title: str
    status: Literal["in_progress", "completed"]
    section_id: int
    section_number: int
    total_sections: int
    section_text: str
    latest_attempt: LatestAttempt | None = Field(
        description="The student's most recent response to this section, so feedback survives a page refresh."
    )


# --- Reviewing past answers -----------------------------------------------


class SectionHistory(BaseModel):
    section_id: int
    section_number: int
    section_text: str
    attempts: list[Attempt] = Field(description="Every answer to this section in this session, oldest first.")


class SessionHistoryOut(BaseModel):
    session: SessionOut
    sections: list[SectionHistory] = Field(description="Sections the student has reached so far, in order.")


class WorkOnItem(BaseModel):
    """A section whose most recent feedback still has something to practice."""

    document_id: int
    document_title: str
    session_id: int
    section_id: int
    section_number: int
    total_sections: int
    submitted_at: str
    response_text: str
    corrections: list[Correction]
    missed_details: list[str]
    next_step: str
    ready_for_next: bool


# --- Responses and feedback -----------------------------------------------


def _not_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Please write or say something about the section first.")
    return value


class ResponseIn(BaseModel):
    session_id: int
    section_id: int
    response_text: str = Field(max_length=MAX_RESPONSE_CHARS)
    input_type: Literal["typed", "spoken"] = "typed"

    _strip = field_validator("response_text")(_not_blank)


class ResponseOut(BaseModel):
    response_id: int
    section_number: int
    total_sections: int
    feedback: Feedback
    suggested_next: Literal["next_section", "try_again", "finish"]


class EvaluateIn(BaseModel):
    section_text: str = Field(max_length=20_000)
    response_text: str = Field(max_length=MAX_RESPONSE_CHARS)

    _strip = field_validator("section_text", "response_text")(_not_blank)


class TranscriptOut(BaseModel):
    transcript: str
