"""Grade levels 4-8: higher grades get longer reading sections (FR-SE-8)."""

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.sectioning import GRADES, split_into_sections, target_words_for_grade
from tests.conftest import as_reader

LONG_TEXT = "\n\n".join(
    " ".join(f"Bees in group {p} visit flower number {i} and carry pollen home." for i in range(4)) for p in range(12)
)  # 12 paragraphs of 44 words


@pytest.fixture
def long_document(client) -> dict:
    response = client.post("/documents", json={"text": LONG_TEXT, "title": "Bee groups"})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def long_session(client, long_document) -> dict:
    return client.post("/sessions", json={"document_id": long_document["document_id"]}).json()


def test_section_size_grows_with_grade():
    assert [target_words_for_grade(g) for g in GRADES] == [100, 125, 150, 175, 200]
    counts = [len(split_into_sections(LONG_TEXT, target_words_for_grade(g))) for g in GRADES]
    assert counts == sorted(counts, reverse=True)  # more, shorter sections for younger students
    assert counts[0] > counts[-1]


def test_new_reader_gets_a_grade(client):
    maya = client.post("/users", json={"name": "Maya", "grade": 4}).json()
    assert maya["grade"] == 4
    assert client.post("/users", json={"name": "Sam"}).json()["grade"] == 6  # the default
    assert client.post("/users", json={"name": "Too Young", "grade": 3}).status_code == 422
    assert client.post("/users", json={"name": "Too Old", "grade": 9}).status_code == 422


def test_grade_can_be_changed_any_time(client):
    reader = int(client.headers["X-ReadSmart-User"])
    response = client.patch(f"/users/{reader}", json={"grade": 8})
    assert response.status_code == 200
    assert response.json()["grade"] == 8
    assert client.patch(f"/users/{reader}", json={"grade": 2}).status_code == 422
    assert client.patch("/users/999", json={"grade": 5}).status_code == 404


def test_new_readings_are_split_at_the_readers_grade(client):
    grade4 = client.post("/users", json={"name": "Fourth", "grade": 4}).json()["user_id"]
    grade8 = client.post("/users", json={"name": "Eighth", "grade": 8}).json()["user_id"]
    small = client.post("/documents", json={"text": LONG_TEXT}, headers=as_reader(grade4)).json()
    large = client.post("/documents", json={"text": LONG_TEXT}, headers=as_reader(grade8)).json()
    assert (small["grade"], large["grade"]) == (4, 8)
    assert small["section_count"] > large["section_count"]

    session = client.post("/sessions", json={"document_id": small["document_id"]}, headers=as_reader(grade4)).json()
    assert session["grade"] == 4
    assert session["total_sections"] == small["section_count"]


def test_sections_can_be_listed_for_any_grade(client, long_document):
    url = f"/documents/{long_document['document_id']}/sections"
    grade4, grade8 = client.get(url, params={"grade": 4}).json(), client.get(url, params={"grade": 8}).json()
    assert len(grade4) > len(grade8)
    assert " ".join(" ".join(s["section_text"].split()) for s in grade4) == " ".join(
        " ".join(s["section_text"].split()) for s in grade8
    )  # same words, split differently
    assert client.get(url, params={"grade": 10}).status_code == 422


def test_unstarted_reading_switches_to_the_new_grade(client, long_session):
    reader = int(client.headers["X-ReadSmart-User"])
    before = client.get(f"/sessions/{long_session['session_id']}/current-section").json()
    assert before["grade"] == 6

    client.patch(f"/users/{reader}", json={"grade": 4})
    after = client.get(f"/sessions/{long_session['session_id']}/current-section").json()
    assert after["grade"] == 4
    assert after["section_number"] == 1
    assert after["total_sections"] > before["total_sections"]


def test_started_reading_keeps_its_grade_and_read_again_uses_the_new_one(client, long_session, long_document):
    reader = int(client.headers["X-ReadSmart-User"])
    session_id = long_session["session_id"]
    section = client.get(f"/sessions/{session_id}/current-section").json()
    answer = {"session_id": session_id, "section_id": section["section_id"], "response_text": "Bees work together."}
    client.post("/responses", json=answer)

    client.patch(f"/users/{reader}", json={"grade": 4})
    kept = client.get(f"/sessions/{session_id}/current-section").json()
    assert kept["grade"] == 6
    assert kept["total_sections"] == long_session["total_sections"]
    history = client.get(f"/sessions/{session_id}/history").json()
    assert history["sections"][0]["attempts"][0]["response_text"] == "Bees work together."

    again = client.post("/sessions", json={"document_id": long_document["document_id"]}).json()
    assert again["grade"] == 4
    assert again["total_sections"] > long_session["total_sections"]


def test_things_to_work_on_follow_the_newest_pass_through_a_reading(client, long_document, evaluator):
    reader = int(client.headers["X-ReadSmart-User"])
    first = client.post("/sessions", json={"document_id": long_document["document_id"]}).json()
    section = client.get(f"/sessions/{first['session_id']}/current-section").json()
    client.post("/responses", json={"session_id": first["session_id"], "section_id": section["section_id"], "response_text": "Bees."})
    assert [i["section_id"] for i in client.get("/work-on").json()] == [section["section_id"]]

    # Read it again at another grade: the old item stays until the new pass has an answer.
    client.patch(f"/users/{reader}", json={"grade": 4})
    second = client.post("/sessions", json={"document_id": long_document["document_id"]}).json()
    assert [i["section_id"] for i in client.get("/work-on").json()] == [section["section_id"]]

    evaluator.feedback = evaluator.feedback.model_copy(update={"corrections": [], "missed_details": []})
    new_section = client.get(f"/sessions/{second['session_id']}/current-section").json()
    client.post("/responses", json={"session_id": second["session_id"], "section_id": new_section["section_id"], "response_text": "Bees in groups visit flowers."})
    assert client.get("/work-on").json() == []


def test_upgrading_a_database_from_before_grades_keeps_every_answer(settings, evaluator):
    # The database layout used before grade levels were added, with one answered section.
    old = sqlite3.connect(settings.database_path)
    old.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE documents (id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL, source_type TEXT NOT NULL, original_filename TEXT, extracted_text TEXT NOT NULL,
            word_count INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE sections (id INTEGER PRIMARY KEY,
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            section_number INTEGER NOT NULL, section_text TEXT NOT NULL, word_count INTEGER NOT NULL,
            UNIQUE (document_id, section_number));
        CREATE TABLE reading_sessions (id INTEGER PRIMARY KEY,
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            current_section_number INTEGER NOT NULL DEFAULT 1, status TEXT NOT NULL DEFAULT 'in_progress',
            started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            completed_at TEXT);
        CREATE TABLE responses (id INTEGER PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES reading_sessions(id) ON DELETE CASCADE,
            section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
            response_text TEXT NOT NULL, input_type TEXT NOT NULL, submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE feedback (id INTEGER PRIMARY KEY,
            response_id INTEGER NOT NULL UNIQUE REFERENCES responses(id) ON DELETE CASCADE,
            praise TEXT NOT NULL, understood TEXT NOT NULL, corrections TEXT NOT NULL, missed_details TEXT NOT NULL,
            next_step TEXT NOT NULL, ready_for_next INTEGER NOT NULL, evaluator TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        INSERT INTO users (name) VALUES ('Cougar');
        INSERT INTO documents (user_id, title, source_type, extracted_text, word_count)
            VALUES (1, 'Bees', 'text', 'Bees make honey. They live in hives.' || char(10) || char(10) || 'The queen lays eggs.', 13);
        INSERT INTO sections (document_id, section_number, section_text, word_count)
            VALUES (1, 1, 'Bees make honey. They live in hives.', 7), (1, 2, 'The queen lays eggs.', 4);
        INSERT INTO reading_sessions (document_id, current_section_number) VALUES (1, 2);
        INSERT INTO responses (session_id, section_id, response_text, input_type) VALUES (1, 1, 'Bees make honey.', 'typed');
        """
    )
    feedback = ("Nice!", json.dumps(["Bees make honey"]), "[]", json.dumps(["They live in hives"]), "Keep going.", 1, "demo")
    old.execute(
        "INSERT INTO feedback (response_id, praise, understood, corrections, missed_details, next_step, "
        "ready_for_next, evaluator) VALUES (1, ?, ?, ?, ?, ?, ?, ?)",
        feedback,
    )
    old.commit()
    old.close()

    with TestClient(create_app(settings, evaluator=evaluator, transcriber=None), headers=as_reader(1)) as client:
        reader = client.get("/users").json()[0]
        assert reader["grade"] == 6
        session = client.get("/sessions").json()[0]
        assert (session["grade"], session["total_sections"], session["current_section_number"]) == (6, 2, 2)
        history = client.get("/sessions/1/history").json()
        assert history["sections"][0]["attempts"][0]["response_text"] == "Bees make honey."
        assert history["sections"][0]["attempts"][0]["feedback"]["praise"] == "Nice!"
        assert [item["section_number"] for item in client.get("/work-on").json()] == [1]
        # The upgraded database works normally afterwards.
        assert client.patch("/users/1", json={"grade": 4}).json()["grade"] == 4
        assert client.post("/sessions", json={"document_id": 1}).json()["grade"] == 4

    check = sqlite3.connect(settings.database_path)
    assert check.execute("PRAGMA foreign_key_check").fetchall() == []
    assert check.execute("SELECT COUNT(*) FROM responses").fetchone()[0] == 1
    check.close()
