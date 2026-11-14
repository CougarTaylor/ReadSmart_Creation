"""Health check and the web interface files."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health_reports_ai_and_speech_status(client):
    assert client.get("/health").json() == {"status": "ok", "ai_mode": "openai", "ai_ready": True, "speech_ready": True}


def test_demo_mode_has_simulated_feedback_and_no_speech(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "demo.db", ai_mode="demo"))) as client:
        assert client.get("/health").json() == {"status": "ok", "ai_mode": "demo", "ai_ready": True, "speech_ready": False}


def test_web_interface_is_served(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "ReadSmart" in page.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/styles.css").status_code == 200
