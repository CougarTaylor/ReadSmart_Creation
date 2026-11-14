"""Shapes of the JSON the API accepts and returns.

FastAPI uses these Pydantic models to validate requests (bad input gets a
422 error automatically) and to document every endpoint at /docs.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.services.evaluator import Feedback

MAX_RESPONSE_CHARS = 3000


class HealthOut(BaseModel):
    status: str
    ai_mode: Literal["openai", "demo"]
    ai_ready: bool
    speech_ready: bool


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


class LatestAttempt(BaseModel):
    response_id: int
    response_text: str
    input_type: Literal["typed", "spoken"]
    feedback: Feedback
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
