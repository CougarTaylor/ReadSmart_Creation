"""Documents API: FR-IN-1 to FR-IN-7 and FR-SE-1 through the HTTP interface."""

from tests.conftest import PASSAGE
from tests.files import make_docx, make_image_only_pdf, make_pdf


def test_paste_text_creates_a_document_with_sections(client):
    response = client.post("/documents", json={"text": PASSAGE, "title": "  Bees   at Work "})
    assert response.status_code == 201
    document = response.json()
    assert document["title"] == "Bees at Work"
    assert document["source_type"] == "text"
    assert document["section_count"] >= 2

    sections = client.get(f"/documents/{document['document_id']}/sections").json()
    assert [s["section_number"] for s in sections] == list(range(1, document["section_count"] + 1))
    assert sections[0]["section_text"].startswith("How Honeybees Work Together")


def test_title_defaults_to_the_first_line_when_it_looks_like_a_title(document):
    assert document["title"] == "How Honeybees Work Together"


def test_title_defaults_to_the_first_words_otherwise(client):
    response = client.post("/documents", json={"text": "Bees are insects that make honey for the winter months."})
    assert response.json()["title"] == "Bees are insects that make honey..."


def test_empty_paste_is_rejected(client):
    response = client.post("/documents", json={"text": "   "})
    assert response.status_code == 400
    assert "paste or type" in response.json()["detail"]


def test_upload_pdf(client):
    pdf = make_pdf("Honeybees live in large groups called colonies. Each bee has a job to do in the hive.")
    response = client.post("/documents/upload", files={"file": ("bee_facts.pdf", pdf, "application/pdf")})
    assert response.status_code == 201, response.text
    document = response.json()
    assert document["source_type"] == "pdf"
    assert document["title"] == "Bee facts"  # from the file name, since the text has no title line
    assert document["original_filename"] == "bee_facts.pdf"


def test_upload_uses_the_documents_own_title_line(client):
    pdf = make_pdf("The Water Cycle", "Water moves from the ocean to the sky and back again in a loop that never stops.")
    response = client.post("/documents/upload", files={"file": ("scan_0042.pdf", pdf, "application/pdf")})
    assert response.json()["title"] == "The Water Cycle"


def test_upload_word_document_with_a_title(client):
    docx = make_docx("Bees make honey from flower nectar.", "They store it in wax cells.")
    response = client.post(
        "/documents/upload",
        files={"file": ("x.docx", docx, "application/octet-stream")},
        data={"title": "Honey"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["title"] == "Honey"
    sections = client.get(f"/documents/{response.json()['document_id']}/sections").json()
    assert sections[0]["section_text"] == "Bees make honey from flower nectar.\n\nThey store it in wax cells."


def test_upload_unsupported_type_lists_supported_types(client):
    response = client.post("/documents/upload", files={"file": ("photo.jpg", b"\xff\xd8\xff", "image/jpeg")})
    assert response.status_code == 400
    assert "PDF (.pdf), Word (.docx), and plain text (.txt)" in response.json()["detail"]


def test_upload_scanned_pdf_explains_the_problem(client):
    response = client.post("/documents/upload", files={"file": ("scan.pdf", make_image_only_pdf(), "application/pdf")})
    assert response.status_code == 400
    assert "scanned" in response.json()["detail"]


def test_upload_over_the_size_limit_is_rejected(client, settings):
    too_big = b"a" * (settings.max_upload_bytes + 1)
    response = client.post("/documents/upload", files={"file": ("big.txt", too_big, "text/plain")})
    assert response.status_code == 413
    assert "10 MB" in response.json()["detail"]


def test_list_get_and_delete_documents(client, document, session):
    document_id = document["document_id"]
    assert [d["document_id"] for d in client.get("/documents").json()] == [document_id]
    assert client.get(f"/documents/{document_id}").json()["title"] == document["title"]

    assert client.delete(f"/documents/{document_id}").status_code == 204
    assert client.get(f"/documents/{document_id}").status_code == 404
    # Deleting a reading also deletes its sessions (privacy: users can remove their data).
    assert client.get(f"/sessions/{session['session_id']}/progress").status_code == 404
    assert client.delete(f"/documents/{document_id}").status_code == 404
