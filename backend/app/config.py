from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str
    session_secret: str
    storage_dir: Path = Path("storage")
    synthetic_dir: Path = Path(__file__).resolve().parents[2] / "data" / "synthetic"
    llm_mode: Literal["anthropic", "fake"] = "anthropic"
    model: str = "claude-opus-5-6"
    effort: str = "medium"
    cookie_secure: bool = False
