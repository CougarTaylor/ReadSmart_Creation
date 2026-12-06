"""Application settings, read from environment variables or backend/.env.

Copy backend/.env.example to backend/.env and fill in your own values.
The .env file is git-ignored so your API key never ends up on GitHub.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
FRONTEND_DIR = PROJECT_DIR / "frontend"


@dataclass(frozen=True)
class Settings:
    openai_api_key: str | None = None
    # "openai" uses the real AI. "demo" uses simulated feedback so the app can be
    # tried without an API key. The default picks "openai" when a key is set.
    ai_mode: str = "demo"
    openai_model: str = "gpt-4.1-mini"
    openai_transcribe_model: str = "gpt-4o-mini-transcribe"
    database_path: Path = BACKEND_DIR / "data" / "readsmart.db"
    max_upload_mb: int = 10
    section_target_words: int = 150  # at grade 6; see sectioning.target_words_for_grade

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


def load_settings() -> Settings:
    load_dotenv(BACKEND_DIR / ".env")
    api_key = os.getenv("OPENAI_API_KEY") or None
    ai_mode = os.getenv("READSMART_AI_MODE") or ("openai" if api_key else "demo")
    if ai_mode not in ("openai", "demo"):
        raise ValueError("READSMART_AI_MODE must be 'openai' or 'demo'")
    defaults = Settings()
    return Settings(
        openai_api_key=api_key,
        ai_mode=ai_mode,
        openai_model=os.getenv("OPENAI_MODEL") or defaults.openai_model,
        openai_transcribe_model=os.getenv("OPENAI_TRANSCRIBE_MODEL") or defaults.openai_transcribe_model,
        database_path=_resolve(os.getenv("READSMART_DB_PATH")) or defaults.database_path,
        max_upload_mb=int(os.getenv("READSMART_MAX_UPLOAD_MB") or defaults.max_upload_mb),
        section_target_words=int(os.getenv("READSMART_SECTION_WORDS") or defaults.section_target_words),
    )


def _resolve(path: str | None) -> Path | None:
    """Relative paths in settings are relative to the backend/ folder."""
    if not path:
        return None
    resolved = Path(path)
    return resolved if resolved.is_absolute() else BACKEND_DIR / resolved
