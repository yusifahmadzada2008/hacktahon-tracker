"""Settings, read from environment variables (and backend/.env if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent


def parse_time(value: str) -> datetime:
    """Parse an ISO 8601 timestamp; naive values are treated as UTC."""
    dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def iso(dt: datetime) -> str:
    """UTC ISO string with a Z suffix. Fixed width, so strings compare like times."""
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Settings:
    event_start: datetime
    event_end: datetime
    webhook_secret: str
    admin_key: str
    github_org: str = ""
    github_token: str = ""
    db_path: str = "hackathon.db"
    teams_file: str = "teams.json"
    cors_origins: list[str] = field(default_factory=list)

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv(BACKEND_DIR / ".env")

        def resolve(path: str) -> str:
            p = Path(path)
            return str(p if p.is_absolute() else BACKEND_DIR / p)

        missing = [k for k in ("EVENT_START", "EVENT_END", "GITHUB_WEBHOOK_SECRET", "ADMIN_KEY") if not os.getenv(k)]
        if missing:
            raise RuntimeError(f"Missing required settings: {', '.join(missing)} (see backend/.env.example)")

        settings = cls(
            event_start=parse_time(os.environ["EVENT_START"]),
            event_end=parse_time(os.environ["EVENT_END"]),
            webhook_secret=os.environ["GITHUB_WEBHOOK_SECRET"],
            admin_key=os.environ["ADMIN_KEY"],
            github_org=os.getenv("GITHUB_ORG", "").strip(),
            github_token=os.getenv("GITHUB_TOKEN", "").strip(),
            db_path=resolve(os.getenv("DATABASE_PATH", "hackathon.db")),
            teams_file=resolve(os.getenv("TEAMS_FILE", "teams.json")),
            cors_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()],
        )
        if settings.event_end <= settings.event_start:
            raise RuntimeError("EVENT_END must be after EVENT_START")
        return settings
