"""Turn a study guide into a Word document the student can download, print, or edit.

The guide's content comes from routers/study_guide.py: the "What you did well"
and "Details you missed" points from the newest answer to each section.
"""

import re
import unicodedata
from datetime import date, datetime
from io import BytesIO
from urllib.parse import quote

from docx import Document
from docx.shared import Pt, RGBColor

from app.schemas import StudyGuideOut

DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

DID_WELL = "What you did well"
MISSED = "Details you missed"
NOTHING_DONE_WELL = "Nothing listed yet. Try explaining this section again."
NOTHING_MISSED = "You didn't miss anything important."
INTRO = (
    "These are the ideas you explained well and the details you missed, from your newest answer "
    "to each section. Study the details you missed, then explain the section again to check yourself."
)
DISCLAIMER = (
    "Made with ReadSmart. This feedback comes from AI, which can make mistakes. "
    "If something seems wrong, check the reading or ask a teacher."
)
MUTED = RGBColor(0x58, 0x61, 0x74)


def progress_note(guide: StudyGuideOut) -> str | None:
    """A reminder when the student hasn't explained every section yet."""
    if guide.sections_answered >= guide.total_sections:
        return None
    return (
        f"You've explained {guide.sections_answered} of {guide.total_sections} sections so far. "
        "Finish the reading to add the rest."
    )


def study_guide_docx(guide: StudyGuideOut, made_on: date) -> bytes:
    doc = Document()
    doc.styles["Normal"].font.size = Pt(12)

    title = f"Study guide: {guide.document_title}"
    properties = doc.core_properties
    properties.title = title
    properties.subject = "Study guide"
    properties.author = properties.last_modified_by = "ReadSmart"
    properties.comments = ""
    properties.created = properties.modified = datetime.now()
    properties.revision = 1

    doc.add_heading(title, level=0)
    _muted(doc.add_paragraph(), f"{guide.reader_name} · Grade {guide.grade} · {made_on:%B} {made_on.day}, {made_on.year}")
    doc.add_paragraph(INTRO)
    note = progress_note(guide)
    if note:
        doc.add_paragraph().add_run(note).bold = True

    for section in guide.sections:
        doc.add_heading(f"Section {section.section_number}", level=1)
        _points(doc, DID_WELL, section.understood, NOTHING_DONE_WELL)
        _points(doc, MISSED, section.missed_details, NOTHING_MISSED)

    # In the page footer, so the reminder is on every printed page and never ends up alone on a new one.
    _muted(doc.sections[0].footer.paragraphs[0], DISCLAIMER, size=Pt(9))

    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _points(doc, heading: str, points: list[str], empty_text: str) -> None:
    doc.add_heading(heading, level=2)
    for point in points:
        doc.add_paragraph(point, style="List Bullet")
    if not points:
        _muted(doc.add_paragraph(), empty_text, italic=True)


def _muted(paragraph, text: str, *, italic: bool = False, size: Pt | None = None) -> None:
    run = paragraph.add_run(text)
    run.italic = italic
    run.font.color.rgb = MUTED
    if size:
        run.font.size = size


def download_name(title: str) -> str:
    """A file name that works on Windows, macOS, and Linux, like "Study guide - The Water Cycle.docx"."""
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", title)
    clean = " ".join(clean.split()).strip(". ")[:80].rstrip(". ")
    return f"Study guide - {clean}.docx" if clean else "Study guide.docx"


def content_disposition(title: str) -> str:
    """The download header, with a plain-ASCII fallback name for older browsers."""
    name = download_name(title)
    fallback = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    fallback = " ".join(fallback.split()) or "Study guide.docx"
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(name)}"
