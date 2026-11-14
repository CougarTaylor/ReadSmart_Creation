"""Turn a recorded spoken response into text (FR-RE-4)."""

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.deps import get_transcriber
from app.schemas import TranscriptOut
from app.services.speech import Transcriber, TranscriptionError

router = APIRouter(prefix="/speech", tags=["speech"])

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # about 10 minutes of compressed speech
# The transcription API works out the audio format from the file extension.
_EXTENSIONS = {"webm": ".webm", "ogg": ".ogg", "mp4": ".mp4", "m4a": ".m4a", "mpeg": ".mp3", "mp3": ".mp3", "wav": ".wav"}
_KNOWN_EXTENSIONS = set(_EXTENSIONS.values()) | {".mpga", ".flac"}


@router.post("/transcribe", response_model=TranscriptOut)
def transcribe(
    audio: UploadFile = File(description="A short recording, such as audio/webm from the browser"),
    transcriber: Transcriber = Depends(get_transcriber),
):
    content_type = (audio.content_type or "").split(";")[0].strip().lower()
    if not (content_type.startswith(("audio/", "video/")) or content_type == "application/octet-stream"):
        raise HTTPException(400, "Please send an audio recording.")
    data = audio.file.read(MAX_AUDIO_BYTES + 1)
    if not data:
        raise HTTPException(400, "The recording was empty. Try recording again.")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "That recording is too long. Please keep your answer under a few minutes.")

    filename = Path(audio.filename or "recording").name
    if Path(filename).suffix.lower() not in _KNOWN_EXTENSIONS:
        subtype = content_type.split("/")[-1]
        filename = "recording" + _EXTENSIONS.get(subtype, ".webm")

    try:
        transcript = transcriber.transcribe(filename, data, content_type or "audio/webm")
    except TranscriptionError as exc:
        raise HTTPException(502, str(exc)) from exc
    if not transcript:
        raise HTTPException(422, "We couldn't hear any words. Try again a little closer to the microphone, or type your answer.")
    return TranscriptOut(transcript=transcript)
