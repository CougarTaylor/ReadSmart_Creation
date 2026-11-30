"""Shared test setup.

Tests use a temporary database and fake AI services, so they never touch
your real data or spend money on the OpenAI API.
"""

import os
import tempfile
from pathlib import Path

# Must happen before app.main is imported, because importing it builds the default app.
os.environ["READSMART_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "import.db")
os.environ["READSMART_AI_MODE"] = "demo"

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.evaluator import Correction, Feedback

READER_HEADER = "X-ReadSmart-User"

PASSAGE = """How Honeybees Work Together

Honeybees live in large groups called colonies. A single colony can have more than 50,000 bees, \
but each bee has a job to do. Some bees clean the hive, some guard the entrance, and others fly out to find food.

The queen is the only bee in the colony that lays eggs. She can lay up to 2,000 eggs in one day \
during the summer. Worker bees feed her and keep her safe.

When a worker bee finds flowers full of nectar, she flies back to the hive and does a waggle dance. \
The dance tells the other bees which way to fly and how far to go."""


class FakeEvaluator:
    name = "fake"

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.error: Exception | None = None
        self.feedback = Feedback(
            praise="You explained the main idea clearly!",
            understood=["Bees live in colonies"],
            corrections=[Correction(student_said="bees live alone", correct_idea="Bees live in big groups.")],
            missed_details=["Each bee has a job"],
            next_step="Keep going to the next section.",
            ready_for_next=True,
        )

    def evaluate(self, section_text: str, response_text: str) -> Feedback:
        self.calls.append((section_text, response_text))
        if self.error:
            raise self.error
        return self.feedback


class FakeTranscriber:
    def __init__(self):
        self.calls: list[tuple[str, bytes, str]] = []
        self.transcript = "the bees do a dance to show where the flowers are"
        self.error: Exception | None = None

    def transcribe(self, filename: str, audio: bytes, content_type: str) -> str:
        self.calls.append((filename, audio, content_type))
        if self.error:
            raise self.error
        return self.transcript


@pytest.fixture
def settings(tmp_path) -> Settings:
    # A small section size makes the test passage split into several sections.
    return Settings(database_path=tmp_path / "test.db", ai_mode="openai", openai_api_key="test", section_target_words=40)


@pytest.fixture
def evaluator() -> FakeEvaluator:
    return FakeEvaluator()


@pytest.fixture
def transcriber() -> FakeTranscriber:
    return FakeTranscriber()


@pytest.fixture
def client(settings, evaluator, transcriber):
    """A test client that acts as the reader "Test Reader" unless a test says otherwise."""
    app = create_app(settings, evaluator=evaluator, transcriber=transcriber)
    with TestClient(app) as test_client:
        reader = test_client.post("/users", json={"name": "Test Reader"}).json()
        test_client.headers[READER_HEADER] = str(reader["user_id"])
        yield test_client


def as_reader(user_id: int) -> dict:
    """Headers for one request made as a different reader."""
    return {READER_HEADER: str(user_id)}


@pytest.fixture
def document(client) -> dict:
    response = client.post("/documents", json={"text": PASSAGE})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def session(client, document) -> dict:
    response = client.post("/sessions", json={"document_id": document["document_id"]})
    assert response.status_code == 201, response.text
    return response.json()
