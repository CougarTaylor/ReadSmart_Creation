"""ReadSmart: an AI-powered reading comprehension tutor.

Run from the backend/ folder:
    uvicorn app.main:app --reload

Then open http://127.0.0.1:8000 for the app, or http://127.0.0.1:8000/docs
for the interactive API documentation.
"""

import logging

import openai
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import FRONTEND_DIR, Settings, load_settings
from app.db import init_db
from app.routers import documents, responses, review, sessions, speech, study_guide, users
from app.schemas import HealthOut
from app.services.evaluator import DemoEvaluator, Evaluator, OpenAIEvaluator
from app.services.speech import OpenAITranscriber, Transcriber

log = logging.getLogger("readsmart")
_BUILD = object()  # "build the normal service from settings"


def build_ai_services(settings: Settings) -> tuple[Evaluator | None, Transcriber | None]:
    if settings.ai_mode == "demo":
        log.warning("ReadSmart is in DEMO mode: feedback is simulated and speech-to-text is off.")
        return DemoEvaluator(), None
    if not settings.openai_api_key:
        log.error("READSMART_AI_MODE is 'openai' but OPENAI_API_KEY is not set.")
        return None, None
    client = openai.OpenAI(api_key=settings.openai_api_key, timeout=45.0, max_retries=2)
    log.info("ReadSmart AI: %s for feedback, %s for speech.", settings.openai_model, settings.openai_transcribe_model)
    return OpenAIEvaluator(client, settings.openai_model), OpenAITranscriber(client, settings.openai_transcribe_model)


def create_app(
    settings: Settings | None = None,
    *,
    evaluator: Evaluator | None = _BUILD,
    transcriber: Transcriber | None = _BUILD,
) -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s - %(message)s")
    settings = settings or load_settings()
    init_db(settings.database_path)
    if evaluator is _BUILD or transcriber is _BUILD:
        built_evaluator, built_transcriber = build_ai_services(settings)
        evaluator = built_evaluator if evaluator is _BUILD else evaluator
        transcriber = built_transcriber if transcriber is _BUILD else transcriber

    app = FastAPI(
        title="ReadSmart API",
        description="Backend for ReadSmart, an AI-powered reading comprehension tutor for grades 4-8.",
        version="1.0.0",
    )
    app.state.settings = settings
    app.state.evaluator = evaluator
    app.state.transcriber = transcriber

    @app.get("/health", response_model=HealthOut, tags=["health"])
    def health(request: Request) -> HealthOut:
        state = request.app.state
        return HealthOut(
            status="ok",
            ai_mode=state.settings.ai_mode,
            ai_ready=state.evaluator is not None,
            speech_ready=state.transcriber is not None,
        )

    app.include_router(users.router)
    app.include_router(documents.router)
    app.include_router(sessions.router)
    app.include_router(responses.router)
    app.include_router(review.router)
    app.include_router(study_guide.router)
    app.include_router(speech.router)

    # The web interface: plain HTML, CSS, and JavaScript files in frontend/.
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html")

    return app


app = create_app()
