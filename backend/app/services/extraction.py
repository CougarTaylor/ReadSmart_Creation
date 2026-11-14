"""Turn pasted text or an uploaded file into clean plain text.

Supported inputs: pasted text, PDF (.pdf), Word (.docx), and plain text (.txt).
Every problem raises ExtractionError with a message that is safe to show the user.
"""

import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from docx import Document as load_docx
from docx.table import Table
from pypdf import PdfReader

SUPPORTED_FILES = "ReadSmart can read PDF (.pdf), Word (.docx), and plain text (.txt) files."
MIN_LETTERS = 20  # less than this means there is no usable text, e.g. a scanned PDF
MAX_WORDS = 30_000  # roughly a 100-page book; keeps AI costs and section counts sensible

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ENDS_SENTENCE = re.compile(r"[.!?…:][\"'”’)\]]*$")


class ExtractionError(Exception):
    """The input could not be turned into usable reading text."""


@dataclass
class ExtractedText:
    text: str
    source_type: str  # "text", "pdf", "docx" or "txt"

    @property
    def word_count(self) -> int:
        return len(self.text.split())


def extract_from_text(text: str) -> ExtractedText:
    return _finish(clean_text(text), "text")


def extract_from_file(filename: str, data: bytes) -> ExtractedText:
    extension = Path(filename).suffix.lower()
    if not data:
        raise ExtractionError("That file is empty.")
    if extension == ".pdf":
        return _finish(clean_text(_read_pdf(data)), "pdf")
    if extension == ".docx":
        return _finish(clean_text(_read_docx(data)), "docx")
    if extension == ".txt":
        return _finish(clean_text(_read_txt(data)), "txt")
    if extension == ".doc":
        raise ExtractionError(
            "Older Word files (.doc) aren't supported. In Word, choose Save As and pick .docx. "
            + SUPPORTED_FILES
        )
    raise ExtractionError("That type of file isn't supported. " + SUPPORTED_FILES)


def clean_text(text: str) -> str:
    """Normalize line endings and spacing without changing the words."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace(" ", " ").replace("\t", " ").replace("­", "")
    text = _CONTROL_CHARS.sub("", text)
    lines = [re.sub(r" {2,}", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _finish(text: str, source_type: str) -> ExtractedText:
    letters = sum(ch.isalpha() for ch in text)
    if letters < MIN_LETTERS:
        if source_type == "pdf":
            raise ExtractionError(
                "We couldn't find any text in this PDF. It may be a scanned image, "
                "which ReadSmart can't read yet. Try copying the text and pasting it instead."
            )
        if source_type == "text":
            raise ExtractionError("Please paste or type a reading passage (at least a sentence or two).")
        raise ExtractionError("We couldn't find enough text in this file to read.")
    extracted = ExtractedText(text, source_type)
    if extracted.word_count > MAX_WORDS:
        raise ExtractionError(
            f"This reading is too long ({extracted.word_count:,} words). "
            f"Please use a shorter part, like one chapter (up to {MAX_WORDS:,} words)."
        )
    return extracted


# --- PDF ------------------------------------------------------------------


def _read_pdf(data: bytes) -> str:
    if b"%PDF-" not in data[:1024]:
        raise ExtractionError("This file doesn't look like a real PDF. " + SUPPORTED_FILES)
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError("This PDF is password-protected. Remove the password and try again.")
        pages = [page.extract_text() or "" for page in reader.pages]
    except ExtractionError:
        raise
    except Exception as exc:  # pypdf raises many different errors for damaged files
        raise ExtractionError("We couldn't read this PDF. The file may be damaged or password-protected.") from exc
    return "\n\n".join(reflow_pdf_page(page) for page in pages)


def reflow_pdf_page(page_text: str) -> str:
    """Rejoin PDF lines into paragraphs.

    A PDF stores text as printed lines, so one paragraph comes out as many
    lines. A line that finishes a sentence ends the paragraph when the first
    word of the next line would have fit after it: a text wrapper would have
    put that word on the same line unless the paragraph ended there. The
    longest line on the page stands in for the width of a full line. Short
    lines without ending punctuation at the start of a paragraph are headings.
    """
    text = re.sub(r"(\w)-\n([a-z])", r"\1\2", page_text)  # words split by a hyphen across lines
    lines = [line.strip() for line in text.split("\n")]
    lines = [line for line in lines if line and not re.fullmatch(r"(page\s*)?\d+", line, re.IGNORECASE)]
    if not lines:
        return ""
    longest = max(len(line) for line in lines)
    paragraphs: list[str] = []
    current: list[str] = []
    for i, line in enumerate(lines):
        next_line = lines[i + 1] if i + 1 < len(lines) else ""
        ends_sentence = bool(_ENDS_SENTENCE.search(line))
        if not current and len(line) < 0.75 * longest and not ends_sentence and len(line.split()) <= 10:
            paragraphs.append(line)  # heading
            continue
        current.append(line)
        next_word = next_line.split()[0] if next_line else ""
        if ends_sentence and len(line) + 1 + len(next_word) <= longest - 2:
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    return "\n\n".join(paragraphs)


# --- Word -----------------------------------------------------------------


def _read_docx(data: bytes) -> str:
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise ExtractionError("This file doesn't look like a real Word (.docx) file. " + SUPPORTED_FILES)
    try:
        document = load_docx(io.BytesIO(data))
        blocks: list[str] = []
        for block in document.iter_inner_content():  # paragraphs and tables, in order
            if isinstance(block, Table):
                for row in block.rows:
                    cells: list[str] = []
                    for cell in row.cells:
                        text = cell.text.strip()
                        if text and text not in cells:  # merged cells repeat their text
                            cells.append(text)
                    if cells:
                        blocks.append(" | ".join(cells))
            elif block.text.strip():
                blocks.append(block.text)
    except Exception as exc:
        raise ExtractionError("We couldn't read this Word file. The file may be damaged.") from exc
    return "\n\n".join(blocks)


# --- Plain text -----------------------------------------------------------


def _read_txt(data: bytes) -> str:
    if b"\x00" in data[:4096]:
        raise ExtractionError("This file doesn't look like plain text. " + SUPPORTED_FILES)
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")
