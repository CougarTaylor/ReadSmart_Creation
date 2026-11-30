"""The full reading loop: sessions, responses, feedback, and progress.

Covers FR-SE-3 to FR-SE-7, FR-RE-1, FR-RE-2, FR-AI-1, FR-AI-5, FR-AI-7, FR-PR-1 to FR-PR-3.
"""

from fastapi.testclient import TestClient

from app.main import create_app
from app.services.evaluator import EvaluationError


def current(client, session_id: int) -> dict:
    response = client.get(f"/sessions/{session_id}/current-section")
    assert response.status_code == 200, response.text
    return response.json()


def answer(client, session_id: int, section_id: int, text: str = "Bees live together and each one has a job."):
    return client.post(
        "/responses", json={"session_id": session_id, "section_id": section_id, "response_text": text}
    )


def test_new_session_starts_at_the_first_section(session, document):
    assert session["current_section_number"] == 1
    assert session["status"] == "in_progress"
    assert session["total_sections"] == document["section_count"]
    assert session["sections_completed"] == 0


def test_current_section_shows_position_and_text(client, session):
    section = current(client, session["session_id"])
    assert section["section_number"] == 1
    assert section["total_sections"] == session["total_sections"]
    assert "Honeybees live in large groups" in section["section_text"]
    assert section["latest_attempt"] is None


def test_submitting_a_response_returns_four_part_feedback(client, session, evaluator):
    section = current(client, session["session_id"])
    response = answer(client, session["session_id"], section["section_id"], "  Bees live in big groups.  ")
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body["feedback"]) == {"praise", "understood", "corrections", "missed_details", "next_step", "ready_for_next"}
    assert body["suggested_next"] == "next_section"
    # The evaluator received the source section and the (trimmed) response (FR-AI-1).
    assert evaluator.calls == [(section["section_text"], "Bees live in big groups.")]
    # No grade or score anywhere in the response (FR-AI-6).
    assert "score" not in response.text.lower() and "grade" not in response.text.lower()


def test_empty_response_is_rejected_without_calling_the_ai(client, session, evaluator):
    section = current(client, session["session_id"])
    response = answer(client, session["session_id"], section["section_id"], "   ")
    assert response.status_code == 422
    assert evaluator.calls == []


def test_feedback_survives_a_page_refresh(client, session):
    section = current(client, session["session_id"])
    answer(client, session["session_id"], section["section_id"], "My answer")
    attempt = current(client, session["session_id"])["latest_attempt"]
    assert attempt["response_text"] == "My answer"
    assert attempt["input_type"] == "typed"
    assert attempt["feedback"]["praise"] == "You explained the main idea clearly!"


def test_try_again_is_suggested_when_the_main_idea_was_missed(client, session, evaluator):
    evaluator.feedback = evaluator.feedback.model_copy(update={"ready_for_next": False})
    section = current(client, session["session_id"])
    assert answer(client, session["session_id"], section["section_id"]).json()["suggested_next"] == "try_again"


def test_cannot_move_on_before_explaining_the_section(client, session):
    response = client.post(f"/sessions/{session['session_id']}/advance")
    assert response.status_code == 409
    assert "own words" in response.json()["detail"]


def test_reading_every_section_to_the_end(client, session):
    session_id = session["session_id"]
    total = session["total_sections"]
    for number in range(1, total + 1):
        section = current(client, session_id)
        assert section["section_number"] == number
        result = answer(client, session_id, section["section_id"]).json()
        assert result["suggested_next"] == ("finish" if number == total else "next_section")
        progress = client.post(f"/sessions/{session_id}/advance").json()
        assert progress["sections_completed"] == number

    assert progress["status"] == "completed"
    assert progress["completed_at"] is not None
    assert progress["responses_submitted"] == total
    assert client.post(f"/sessions/{session_id}/advance").status_code == 409
    finished = answer(client, session_id, section["section_id"])
    assert finished.status_code == 409


def test_answering_the_wrong_section_is_rejected(client, session, document):
    sections = client.get(f"/documents/{document['document_id']}/sections").json()
    response = answer(client, session["session_id"], sections[1]["section_id"])
    assert response.status_code == 409


def test_ai_failure_returns_a_friendly_error_and_saves_nothing(client, session, evaluator):
    evaluator.error = EvaluationError("ReadSmart couldn't check your answer right now. Please try again in a moment.")
    section = current(client, session["session_id"])
    response = answer(client, session["session_id"], section["section_id"])
    assert response.status_code == 502
    assert "try again" in response.json()["detail"]
    assert client.get(f"/sessions/{session['session_id']}/progress").json()["responses_submitted"] == 0


def test_ai_not_configured_returns_503(client, settings, session):
    app = create_app(settings, evaluator=None, transcriber=None)
    with TestClient(app, headers=client.headers) as unconfigured:
        section = current(unconfigured, session["session_id"])
        response = answer(unconfigured, session["session_id"], section["section_id"])
    assert response.status_code == 503
    assert "OPENAI_API_KEY" in response.json()["detail"]


def test_progress_is_saved_and_a_session_can_be_resumed_later(client, settings, evaluator, session):
    section = current(client, session["session_id"])
    answer(client, session["session_id"], section["section_id"])
    client.post(f"/sessions/{session['session_id']}/advance")

    # A brand-new app using the same database file, like restarting ReadSmart.
    with TestClient(create_app(settings, evaluator=evaluator, transcriber=None), headers=client.headers) as restarted:
        sessions = restarted.get("/sessions").json()
        assert [s["session_id"] for s in sessions] == [session["session_id"]]
        assert sessions[0]["current_section_number"] == 2
        assert current(restarted, session["session_id"])["section_number"] == 2


def test_spoken_responses_are_recorded_as_spoken(client, session):
    section = current(client, session["session_id"])
    client.post(
        "/responses",
        json={
            "session_id": session["session_id"],
            "section_id": section["section_id"],
            "response_text": "the bees do a dance",
            "input_type": "spoken",
        },
    )
    assert current(client, session["session_id"])["latest_attempt"]["input_type"] == "spoken"


def test_evaluate_endpoint_checks_any_text_without_saving(client, evaluator):
    response = client.post("/evaluate", json={"section_text": "Bees make honey.", "response_text": "Bees make honey."})
    assert response.status_code == 200
    assert response.json()["praise"] == evaluator.feedback.praise
    assert client.get("/sessions").json() == []


def test_unknown_ids_return_404(client):
    assert client.get("/sessions/999/current-section").status_code == 404
    assert client.post("/sessions", json={"document_id": 999}).status_code == 404
    assert answer(client, 999, 1).status_code == 404
