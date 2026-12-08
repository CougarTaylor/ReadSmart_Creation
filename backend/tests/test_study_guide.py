"""Study guides made from the feedback on one reading (FR-PR-8)."""

import io
from urllib.parse import unquote

from docx import Document

from app.services.evaluator import Correction, Feedback
from app.services.study_guide import content_disposition, download_name
from tests.conftest import as_reader

SECTION_ONE = Feedback(
    praise="Nice work on the main idea!",
    understood=["Honeybees live in colonies", "Each bee has a job"],
    corrections=[],
    missed_details=["A colony can have more than 50,000 bees"],
    next_step="Go on to the next section.",
    ready_for_next=True,
)
SECTION_TWO = Feedback(
    praise="Good try.",
    understood=[],
    corrections=[Correction(student_said="workers lay eggs", correct_idea="Only the queen lays eggs.")],
    missed_details=["Only the queen lays eggs", "She can lay 2,000 eggs in one day"],
    next_step="Read about the queen again.",
    ready_for_next=False,
)
BETTER = Feedback(
    praise="You got it all!",
    understood=["Honeybees live in colonies", "A colony can have more than 50,000 bees", "Each bee has a job"],
    corrections=[],
    missed_details=[],
    next_step="Go on to the next section.",
    ready_for_next=True,
)


def answer(client, session_id: int, text: str = "An answer") -> None:
    section = client.get(f"/sessions/{session_id}/current-section").json()
    response = client.post(
        "/responses", json={"session_id": session_id, "section_id": section["section_id"], "response_text": text}
    )
    assert response.status_code == 200, response.text


def guide_for(client, document_id: int) -> dict:
    response = client.get(f"/documents/{document_id}/study-guide")
    assert response.status_code == 200, response.text
    return response.json()


def test_guide_collects_the_did_well_and_missed_points_in_section_order(client, document, session, evaluator):
    evaluator.feedback = SECTION_ONE
    answer(client, session["session_id"])
    client.post(f"/sessions/{session['session_id']}/advance")
    evaluator.feedback = SECTION_TWO
    answer(client, session["session_id"])

    guide = guide_for(client, document["document_id"])
    assert guide["document_title"] == document["title"]
    assert guide["reader_name"] == "Test Reader"
    assert guide["grade"] == 6
    assert guide["total_sections"] == document["section_count"]
    assert guide["sections_answered"] == 2
    one, two = guide["sections"]
    assert (one["section_number"], two["section_number"]) == (1, 2)
    assert one["understood"] == SECTION_ONE.understood
    assert one["missed_details"] == SECTION_ONE.missed_details
    assert two["understood"] == []
    assert two["missed_details"] == SECTION_TWO.missed_details
    assert one["session_id"] == session["session_id"] and one["answered_at"]
    assert "corrections" not in one and "praise" not in one  # only the two kinds of points


def test_guide_uses_the_newest_answer_to_each_section(client, document, session, evaluator):
    evaluator.feedback = SECTION_ONE
    answer(client, session["session_id"], "First try")
    evaluator.feedback = BETTER
    answer(client, session["session_id"], "Second try")
    (section,) = guide_for(client, document["document_id"])["sections"]
    assert section["understood"] == BETTER.understood
    assert section["missed_details"] == []


def test_reading_again_updates_the_guide_one_section_at_a_time(client, document, session, evaluator):
    evaluator.feedback = SECTION_ONE
    answer(client, session["session_id"])
    client.post(f"/sessions/{session['session_id']}/advance")
    evaluator.feedback = SECTION_TWO
    answer(client, session["session_id"])

    again = client.post("/sessions", json={"document_id": document["document_id"]}).json()
    evaluator.feedback = BETTER
    answer(client, again["session_id"])

    one, two = guide_for(client, document["document_id"])["sections"]
    assert one["understood"] == BETTER.understood and one["session_id"] == again["session_id"]
    assert two["missed_details"] == SECTION_TWO.missed_details and two["session_id"] == session["session_id"]


def test_guide_follows_the_newest_grade_after_reading_again_at_another_grade(client, document, session, evaluator):
    evaluator.feedback = SECTION_ONE
    answer(client, session["session_id"])
    client.post(f"/sessions/{session['session_id']}/advance")
    answer(client, session["session_id"])

    reader = int(client.headers["X-ReadSmart-User"])
    client.patch(f"/users/{reader}", json={"grade": 4})
    again = client.post("/sessions", json={"document_id": document["document_id"]}).json()
    evaluator.feedback = BETTER
    answer(client, again["session_id"])

    guide = guide_for(client, document["document_id"])
    assert guide["grade"] == 4
    assert guide["total_sections"] == again["total_sections"]
    assert [s["section_number"] for s in guide["sections"]] == [1]  # the grade 6 answers no longer count
    assert guide["sections"][0]["understood"] == BETTER.understood


def test_guide_is_empty_before_any_answers(client, document, session):
    guide = guide_for(client, document["document_id"])
    assert guide["sections"] == []
    assert guide["sections_answered"] == 0
    assert guide["total_sections"] == document["section_count"]


def test_guide_belongs_to_the_reader_who_owns_the_reading(client, document, session):
    answer(client, session["session_id"])
    other = client.post("/users", json={"name": "Someone Else"}).json()["user_id"]
    for path in ("study-guide", "study-guide.docx"):
        response = client.get(f"/documents/{document['document_id']}/{path}", headers=as_reader(other))
        assert response.status_code == 404
    assert client.get("/documents/999/study-guide").status_code == 404


def test_guide_downloads_as_a_word_document(client, document, session, evaluator):
    evaluator.feedback = SECTION_ONE
    answer(client, session["session_id"])
    client.post(f"/sessions/{session['session_id']}/advance")
    evaluator.feedback = SECTION_TWO
    answer(client, session["session_id"])

    response = client.get(f"/documents/{document['document_id']}/study-guide.docx")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("attachment;")
    assert unquote(disposition.split("filename*=UTF-8''")[1]) == f"Study guide - {document['title']}.docx"

    word = Document(io.BytesIO(response.content))
    lines = [p.text for p in word.paragraphs]
    assert lines[0] == f"Study guide: {document['title']}"
    assert lines[1].startswith("Test Reader · Grade 6 · ")
    assert lines.count("What you did well") == 2 and lines.count("Details you missed") == 2
    assert "Section 1" in lines and "Section 2" in lines
    bullets = [p.text for p in word.paragraphs if p.style.name == "List Bullet"]
    assert bullets == SECTION_ONE.understood + SECTION_ONE.missed_details + SECTION_TWO.missed_details
    assert "Nothing listed yet. Try explaining this section again." in lines  # section 2 had nothing done well
    remaining = document["section_count"] - 2
    if remaining:
        assert f"You've explained 2 of {document['section_count']} sections so far. Finish the reading to add the rest." in lines
    assert word.core_properties.title == f"Study guide: {document['title']}"
    assert word.sections[0].footer.paragraphs[0].text.startswith("Made with ReadSmart. This feedback comes from AI")


def test_word_document_needs_an_answer_first(client, document, session):
    response = client.get(f"/documents/{document['document_id']}/study-guide.docx")
    assert response.status_code == 409
    assert "Explain at least one section" in response.json()["detail"]


def test_download_names_work_on_any_computer():
    assert download_name('Chapter 3: "Water" / Cycle?') == "Study guide - Chapter 3 Water Cycle.docx"
    assert download_name("???") == "Study guide.docx"
    assert download_name("A" * 200) == f"Study guide - {'A' * 80}.docx"
    header = content_disposition("Les abeilles à miel")
    assert 'filename="Study guide - Les abeilles a miel.docx"' in header
    assert "filename*=UTF-8''Study%20guide%20-%20Les%20abeilles%20%C3%A0%20miel.docx" in header
