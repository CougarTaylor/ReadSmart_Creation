"""Looking back at saved answers and feedback (FR-PR-5) and things to work on (FR-PR-6)."""

from app.services.evaluator import Feedback

CLEAN = Feedback(
    praise="Excellent explanation!",
    understood=["Bees live in colonies", "Each bee has a job"],
    corrections=[],
    missed_details=[],
    next_step="Go on to the next section.",
    ready_for_next=True,
)


def current(client, session_id: int) -> dict:
    return client.get(f"/sessions/{session_id}/current-section").json()


def answer(client, session_id: int, text: str, input_type: str = "typed") -> dict:
    section = current(client, session_id)
    response = client.post(
        "/responses",
        json={"session_id": session_id, "section_id": section["section_id"], "response_text": text, "input_type": input_type},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_history_shows_every_answer_and_its_feedback_in_order(client, session, evaluator):
    session_id = session["session_id"]
    evaluator.feedback = evaluator.feedback.model_copy(update={"ready_for_next": False})
    answer(client, session_id, "Bees are bugs.")
    evaluator.feedback = CLEAN
    answer(client, session_id, "Bees live in colonies and each one has a job.", input_type="spoken")

    history = client.get(f"/sessions/{session_id}/history").json()
    assert history["session"]["session_id"] == session_id
    assert [s["section_number"] for s in history["sections"]] == [1]  # only sections reached so far
    attempts = history["sections"][0]["attempts"]
    assert [a["response_text"] for a in attempts] == ["Bees are bugs.", "Bees live in colonies and each one has a job."]
    assert [a["input_type"] for a in attempts] == ["typed", "spoken"]
    assert attempts[0]["feedback"]["ready_for_next"] is False
    assert attempts[0]["feedback"]["corrections"][0]["correct_idea"] == "Bees live in big groups."
    assert attempts[1]["feedback"]["praise"] == "Excellent explanation!"
    assert all(a["submitted_at"] for a in attempts)
    assert "Honeybees live in large groups" in history["sections"][0]["section_text"]


def test_history_grows_as_the_student_moves_on(client, session):
    session_id = session["session_id"]
    answer(client, session_id, "First answer")
    client.post(f"/sessions/{session_id}/advance")
    sections = client.get(f"/sessions/{session_id}/history").json()["sections"]
    assert [s["section_number"] for s in sections] == [1, 2]
    assert len(sections[0]["attempts"]) == 1
    assert sections[1]["attempts"] == []


def test_history_of_a_finished_reading_has_every_section(client, session):
    session_id = session["session_id"]
    for _ in range(session["total_sections"]):
        answer(client, session_id, "An answer")
        client.post(f"/sessions/{session_id}/advance")
    history = client.get(f"/sessions/{session_id}/history").json()
    assert history["session"]["status"] == "completed"
    assert len(history["sections"]) == session["total_sections"]
    assert all(len(s["attempts"]) == 1 for s in history["sections"])


def test_work_on_lists_what_to_practice(client, session, document):
    answer(client, session["session_id"], "Bees live alone.")
    items = client.get("/work-on").json()
    assert len(items) == 1
    item = items[0]
    assert item["document_title"] == document["title"]
    assert item["section_number"] == 1
    assert item["total_sections"] == document["section_count"]
    assert item["session_id"] == session["session_id"]
    assert item["response_text"] == "Bees live alone."
    assert item["corrections"] == [{"student_said": "bees live alone", "correct_idea": "Bees live in big groups."}]
    assert item["missed_details"] == ["Each bee has a job"]
    assert item["next_step"] == "Keep going to the next section."


def test_a_better_answer_takes_the_section_off_the_list(client, session, evaluator):
    answer(client, session["session_id"], "Bees live alone.")
    evaluator.feedback = CLEAN
    answer(client, session["session_id"], "Bees live in colonies and each one has a job.")
    assert client.get("/work-on").json() == []


def test_reading_again_and_answering_well_also_clears_it(client, session, document, evaluator):
    answer(client, session["session_id"], "Bees live alone.")
    second = client.post("/sessions", json={"document_id": document["document_id"]}).json()
    evaluator.feedback = CLEAN
    answer(client, second["session_id"], "Bees live in colonies and each one has a job.")
    assert client.get("/work-on").json() == []


def test_try_again_alone_counts_as_something_to_work_on(client, session, evaluator):
    evaluator.feedback = CLEAN.model_copy(update={"ready_for_next": False})
    answer(client, session["session_id"], "Something")
    items = client.get("/work-on").json()
    assert len(items) == 1 and items[0]["ready_for_next"] is False


def test_work_on_is_newest_first_and_can_be_limited(client, session):
    session_id = session["session_id"]
    answer(client, session_id, "Section one answer")
    client.post(f"/sessions/{session_id}/advance")
    answer(client, session_id, "Section two answer")
    items = client.get("/work-on").json()
    assert [i["section_number"] for i in items] == [2, 1]
    assert [i["section_number"] for i in client.get("/work-on?limit=1").json()] == [2]
