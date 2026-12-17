"""Configuration from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path | None = None) -> None:
    path = path or REPO_ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    mock_mode: bool = True
    meta_access_token: str = ""
    meta_app_secret: str = ""
    meta_verify_token: str = ""
    ig_user_id: str = ""
    fb_page_id: str = ""
    graph_version: str = "v21.0"
    public_base_url: str = "http://localhost:8080"
    db_path: Path = REPO_ROOT / "data" / "funnel.db"
    campaigns_path: Path = REPO_ROOT / "campaigns.json"
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        return cls(
            mock_mode=_bool("MOCK_MODE", True),
            meta_access_token=os.environ.get("META_ACCESS_TOKEN", ""),
            meta_app_secret=os.environ.get("META_APP_SECRET", ""),
            meta_verify_token=os.environ.get("META_VERIFY_TOKEN", ""),
            ig_user_id=os.environ.get("IG_USER_ID", ""),
            fb_page_id=os.environ.get("FB_PAGE_ID", ""),
            graph_version=os.environ.get("GRAPH_VERSION") or "v21.0",
            public_base_url=(os.environ.get("PUBLIC_BASE_URL") or "http://localhost:8080").rstrip("/"),
            db_path=Path(os.environ.get("DB_PATH") or REPO_ROOT / "data" / "funnel.db"),
            campaigns_path=Path(os.environ.get("CAMPAIGNS_PATH") or REPO_ROOT / "campaigns.json"),
            log_level=os.environ.get("LOG_LEVEL", "INFO"),
        )
