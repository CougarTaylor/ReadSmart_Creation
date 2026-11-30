"""Reader profiles saved on this computer (FR-PR-4): each reader's work is kept separate."""

import sqlite3

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import PASSAGE, as_reader


def add_reader(client, name: str) -> int:
    response = client.post("/users", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["user_id"]


def test_add_and_list_readers(client):
    maya = client.post("/users", json={"name": "  Maya   Lopez "}).json()
    assert maya["name"] == "Maya Lopez"
    assert maya["reading_count"] == 0
    names = [u["name"] for u in client.get("/users").json()]
    assert names == ["Maya Lopez", "Test Reader"]


def test_reader_names_must_be_unique_ignoring_capitals(client):
    response = client.post("/users", json={"name": "test READER"})
    assert response.status_code == 409
    assert "already a reader" in response.json()["detail"]


def test_reader_names_cannot_be_blank_or_too_long(client):
    assert client.post("/users", json={"name": "   "}).status_code == 422
    assert client.post("/users", json={"name": "x" * 41}).status_code == 422


def test_unknown_reader_is_refused(client):
    unknown = client.get("/sessions", headers=as_reader(999))
    assert unknown.status_code == 401
    assert "Choose who's reading" in unknown.json()["detail"]


def test_missing_reader_header_is_refused(settings, evaluator, transcriber):
    with TestClient(create_app(settings, evaluator=evaluator, transcriber=transcriber)) as anonymous:
        response = anonymous.get("/documents")
    assert response.status_code == 401
    assert response.json()["detail"] == "Choose who's reading first."


def test_readers_only_see_their_own_readings(client, document, session):
    other = as_reader(add_reader(client, "Sam"))
    section = client.get(f"/sessions/{session['session_id']}/current-section").json()

    assert client.get("/documents", headers=other).json() == []
    assert client.get("/sessions", headers=other).json() == []
    assert client.get("/work-on", headers=other).json() == []
    assert client.get(f"/documents/{document['document_id']}", headers=other).status_code == 404
    assert client.get(f"/documents/{document['document_id']}/sections", headers=other).status_code == 404
    assert client.get(f"/sessions/{session['session_id']}/current-section", headers=other).status_code == 404
    assert client.get(f"/sessions/{session['session_id']}/history", headers=other).status_code == 404
    assert client.post(f"/sessions/{session['session_id']}/advance", headers=other).status_code == 404
    assert client.post("/sessions", json={"document_id": document["document_id"]}, headers=other).status_code == 404
    answer = {"session_id": session["session_id"], "section_id": section["section_id"], "response_text": "Hi"}
    assert client.post("/responses", json=answer, headers=other).status_code == 404
    assert client.delete(f"/documents/{document['document_id']}", headers=other).status_code == 404

    # The owner still has everything.
    assert [d["document_id"] for d in client.get("/documents").json()] == [document["document_id"]]


def test_reading_count_is_shown_for_each_reader(client, document):
    readers = {u["name"]: u for u in client.get("/users").json()}
    assert readers["Test Reader"]["reading_count"] == 1


def test_removing_a_reader_removes_only_their_work(client, document, session):
    sam = add_reader(client, "Sam")
    sams_doc = client.post("/documents", json={"text": PASSAGE}, headers=as_reader(sam)).json()
    client.post("/sessions", json={"document_id": sams_doc["document_id"]}, headers=as_reader(sam))

    assert client.delete(f"/users/{sam}").status_code == 204
    assert client.get("/documents", headers=as_reader(sam)).status_code == 401
    assert [u["name"] for u in client.get("/users").json()] == ["Test Reader"]
    assert [d["document_id"] for d in client.get("/documents").json()] == [document["document_id"]]
    assert client.delete(f"/users/{sam}").status_code == 404


def test_first_reader_keeps_readings_saved_before_profiles_existed(tmp_path, settings, evaluator):
    # A database made by the earlier version of ReadSmart, which had no reader profiles.
    old_db = sqlite3.connect(settings.database_path)
    old_db.executescript(
        """
        CREATE TABLE documents (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL, source_type TEXT NOT NULL, original_filename TEXT,
            extracted_text TEXT NOT NULL, word_count INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE sections (
            id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            section_number INTEGER NOT NULL, section_text TEXT NOT NULL, word_count INTEGER NOT NULL,
            UNIQUE (document_id, section_number)
        );
        INSERT INTO documents (title, source_type, extracted_text, word_count)
            VALUES ('My old reading', 'text', 'Bees make honey in the summer.', 6);
        INSERT INTO sections (document_id, section_number, section_text, word_count)
            VALUES (1, 1, 'Bees make honey in the summer.', 6);
        """
    )
    old_db.close()

    with TestClient(create_app(settings, evaluator=evaluator, transcriber=None)) as client:
        first = add_reader(client, "Cougar")
        second = add_reader(client, "Sam")
        assert [d["title"] for d in client.get("/documents", headers=as_reader(first)).json()] == ["My old reading"]
        assert client.get("/documents", headers=as_reader(second)).json() == []
        started = client.post("/sessions", json={"document_id": 1}, headers=as_reader(first))
        assert started.status_code == 201
