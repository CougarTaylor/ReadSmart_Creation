"""Convert a recorded spoken response into text with OpenAI's transcription API."""

import logging
from typing import Protocol

import openai

log = logging.getLogger("readsmart.speech")


class TranscriptionError(Exception):
    """The recording could not be turned into text. The message is safe to show the user."""


class Transcriber(Protocol):
    def transcribe(self, filename: str, audio: bytes, content_type: str) -> str: ...


class OpenAITranscriber:
    def __init__(self, client: openai.OpenAI, model: str, language: str = "en"):
        self._client = client
        self._model = model
        self._language = language

    def transcribe(self, filename: str, audio: bytes, content_type: str) -> str:
        try:
            result = self._client.audio.transcriptions.create(
                model=self._model,
                file=(filename, audio, content_type),
                language=self._language,
            )
        except openai.AuthenticationError as exc:
            log.error("OpenAI rejected the API key: %s", exc)
            raise TranscriptionError(
                "Speech-to-text isn't working right now (the OpenAI API key was rejected). "
                "You can type your answer instead."
            ) from exc
        except openai.OpenAIError as exc:
            log.error("Transcription failed: %s", exc)
            raise TranscriptionError(
                "We couldn't turn your recording into text. Try recording again, or type your answer instead."
            ) from exc
        return (result.text or "").strip()
