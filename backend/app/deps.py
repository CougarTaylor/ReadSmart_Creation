"""Shared FastAPI dependencies: database connection, settings, and AI services.

Routers ask for these with Depends(...). Keeping them on app.state (set up in
main.create_app) lets the tests swap in a temporary database and fake AI.
"""

from collections.abc import Iterator
import sqlite3

from fastapi import HTTPException, Request

from app.config import Settings
from app.db import connect
from app.services.evaluator import Evaluator
from app.services.speech import Transcriber


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    conn = connect(request.app.state.settings.database_path)
    try:
        yield conn
    finally:
        conn.close()


def get_evaluator(request: Request) -> Evaluator:
    evaluator = request.app.state.evaluator
    if evaluator is None:
        raise HTTPException(
            503, "AI feedback isn't set up yet. Add OPENAI_API_KEY to backend/.env and restart ReadSmart."
        )
    return evaluator


def get_transcriber(request: Request) -> Transcriber:
    transcriber = request.app.state.transcriber
    if transcriber is None:
        raise HTTPException(503, "Speech-to-text needs an OpenAI API key. You can type your answer instead.")
    return transcriber
