"""Reading material input: FR-IN-1, FR-IN-2, FR-IN-3, FR-IN-5, FR-IN-6."""

import pytest

from app.services.extraction import ExtractionError, clean_text, extract_from_file, extract_from_text, reflow_pdf_page
from tests.files import make_docx, make_image_only_pdf, make_pdf

BEES = (
    "Honeybees live in large groups called colonies. A single colony can have more than 50,000 bees, "
    "but each bee has a job to do. Some bees clean the hive and others fly out to find food."
)
QUEEN = "The queen is the only bee in the colony that lays eggs. Worker bees feed her and keep her safe."


def test_pasted_text_is_cleaned_but_words_are_kept():
    result = extract_from_text("  Bees   are busy.\r\n\r\n\r\n\tThey make honey every summer day.  ")
    assert result.source_type == "text"
    assert result.text == "Bees are busy.\n\nThey make honey every summer day."
    assert result.word_count == 9


def test_pasted_text_must_have_real_words():
    with pytest.raises(ExtractionError, match="paste or type"):
        extract_from_text("   \n\n  ...  ")


def test_pdf_text_is_extracted_and_rejoined_into_paragraphs():
    result = extract_from_file("bees.pdf", make_pdf("How Bees Work", BEES, QUEEN))
    assert result.source_type == "pdf"
    assert result.text.split("\n\n") == ["How Bees Work", BEES, QUEEN]


def test_multi_page_pdf_includes_every_page():
    result = extract_from_file("bees.pdf", make_pdf(BEES, pages=3))
    assert result.text.count("Honeybees live in large groups") == 3


def test_scanned_pdf_without_text_gets_a_clear_error():
    with pytest.raises(ExtractionError, match="scanned image"):
        extract_from_file("scan.pdf", make_image_only_pdf())


def test_word_document_paragraphs_and_tables_are_extracted():
    data = make_docx("Bees at Work", BEES, "", QUEEN, table=[["Bee", "Job"], ["Worker", "Finds food"]])
    result = extract_from_file("bees.docx", data)
    assert result.source_type == "docx"
    assert result.text.split("\n\n") == ["Bees at Work", BEES, QUEEN, "Bee | Job", "Worker | Finds food"]


def test_text_file_is_read_in_utf8_or_windows_encoding():
    assert extract_from_file("notes.txt", BEES.encode("utf-8")).text == BEES
    assert "café" in extract_from_file("notes.txt", ("At the café, " + BEES).encode("cp1252")).text


@pytest.mark.parametrize(
    ("filename", "data", "message"),
    [
        ("picture.png", b"\x89PNG....", "isn't supported"),
        ("old.doc", b"\xd0\xcf\x11\xe0", r"Older Word files \(.doc\)"),
        ("fake.pdf", b"This is just text pretending to be a PDF.", "doesn't look like a real PDF"),
        ("fake.docx", b"plain text, not a zip", "doesn't look like a real Word"),
        ("broken.pdf", b"%PDF-1.4 garbage garbage", "couldn't"),
        ("binary.txt", b"\x00\x01\x02binary", "doesn't look like plain text"),
        ("empty.pdf", b"", "empty"),
    ],
)
def test_unsupported_or_broken_files_get_friendly_errors(filename, data, message):
    with pytest.raises(ExtractionError, match=message) as error:
        extract_from_file(filename, data)
    if "supported" in message:
        assert "PDF (.pdf), Word (.docx), and plain text (.txt)" in str(error.value)  # FR-IN-5 lists the types


def test_reflow_joins_hyphenated_words_and_drops_page_numbers():
    page = "Bees collect pol-\nlen from many flowers and carry it home to the hive in baskets on their legs.\nShort end.\n7"
    assert reflow_pdf_page(page) == "Bees collect pollen from many flowers and carry it home to the hive in baskets on their legs. Short end."


def test_clean_text_removes_control_characters():
    assert clean_text("Bees\x07 buzz. Loudly.") == "Bees buzz. Loudly."
