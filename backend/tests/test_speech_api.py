"""Speech-to-text: FR-RE-3, FR-RE-4, FR-RE-6."""

from types import SimpleNamespace

import httpx
import openai
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.speech import OpenAITranscriber, TranscriptionError

AUDIO = b"\x1aE\xdf\xa3fake-webm-audio"


def test_recording_is_transcribed(client, transcriber):
    response = client.post("/speech/transcribe", files={"audio": ("answer.webm", AUDIO, "audio/webm;codecs=opus")})
    assert response.status_code == 200, response.text
    assert response.json() == {"transcript": "the bees do a dance to show where the flowers are"}
    assert transcriber.calls == [("answer.webm", AUDIO, "audio/webm")]


def test_file_name_gets_an_extension_the_api_understands(client, transcriber):
    client.post("/speech/transcribe", files={"audio": ("blob", AUDIO, "audio/mp4")})
    assert transcriber.calls[0][0] == "recording.mp4"


def test_non_audio_upload_is_rejected(client):
    response = client.post("/speech/transcribe", files={"audio": ("notes.txt", b"hello", "text/plain")})
    assert response.status_code == 400


def test_empty_recording_is_rejected(client):
    response = client.post("/speech/transcribe", files={"audio": ("answer.webm", b"", "audio/webm")})
    assert response.status_code == 400


def test_silence_asks_the_student_to_try_again_or_type(client, transcriber):
    transcriber.transcript = ""
    response = client.post("/speech/transcribe", files={"audio": ("answer.webm", AUDIO, "audio/webm")})
    assert response.status_code == 422
    assert "type your answer" in response.json()["detail"]


def test_transcription_failure_offers_typing_instead(client, transcriber):
    transcriber.error = TranscriptionError("We couldn't turn your recording into text. ... type your answer instead.")
    response = client.post("/speech/transcribe", files={"audio": ("answer.webm", AUDIO, "audio/webm")})
    assert response.status_code == 502
    assert "type your answer" in response.json()["detail"]


def test_speech_unavailable_without_a_key(settings):
    with TestClient(create_app(settings, evaluator=None, transcriber=None)) as client:
        response = client.post("/speech/transcribe", files={"audio": ("a.webm", AUDIO, "audio/webm")})
    assert response.status_code == 503
    assert "type your answer" in response.json()["detail"]


class StubTranscriptions:
    def __init__(self, error=None):
        self.error = error
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return SimpleNamespace(text="  bees dance  ")


def test_openai_transcriber_sends_the_audio_file():
    stub = StubTranscriptions()
    transcriber = OpenAITranscriber(SimpleNamespace(audio=SimpleNamespace(transcriptions=stub)), model="test-stt")
    assert transcriber.transcribe("a.webm", AUDIO, "audio/webm") == "bees dance"
    assert stub.kwargs == {"model": "test-stt", "file": ("a.webm", AUDIO, "audio/webm"), "language": "en"}


def test_openai_transcriber_errors_are_friendly():
    request = httpx.Request("POST", "https://api.openai.com/v1/audio/transcriptions")
    stub = StubTranscriptions(error=openai.APIConnectionError(request=request))
    transcriber = OpenAITranscriber(SimpleNamespace(audio=SimpleNamespace(transcriptions=stub)), model="m")
    with pytest.raises(TranscriptionError, match="type your answer"):
        transcriber.transcribe("a.webm", AUDIO, "audio/webm")
