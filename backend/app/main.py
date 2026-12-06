"""HTTP API. Shapes follow docs/api_and_json_data_contract.md.

Run: uvicorn app.main:create_app --factory --port 8000
"""

from __future__ import annotations

import hmac
import json
import logging
import time
from collections import defaultdict, deque
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from . import queries
from .config import Settings, iso
from .db import STAGE_KEYS, Database, hash_pin
from .github import handle_event, verify_signature

log = logging.getLogger("hackathon")

# Wrong-PIN throttle: 4-digit PINs would otherwise be guessable in seconds.
PIN_MAX_FAILURES = 5
PIN_WINDOW_S = 60


class StageFlags(BaseModel):
    ideaDefined: bool | None = None
    repoCreated: bool | None = None
    firstWorkingVersion: bool | None = None
    mainFeatureDone: bool | None = None
    demoReady: bool | None = None
    submitted: bool | None = None


class StagesUpdate(BaseModel):
    pin: str = Field(max_length=32)
    stages: StageFlags


class JuryScoreIn(BaseModel):
    teamId: str
    juryName: str = Field(min_length=1, max_length=60)
    workingProduct: int = Field(ge=0, le=30)
    creativity: int = Field(ge=0, le=25)
    presentation: int = Field(ge=0, le=15)

    @field_validator("juryName")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("juryName must not be empty")
        return v


class AutomatedScore(BaseModel):
    teamId: str
    qualityScore: float | None = Field(default=None, ge=0, le=queries.QUALITY_MAX)
    processScore: float | None = Field(default=None, ge=0, le=queries.PROCESS_MAX)


class AutomatedScoresIn(BaseModel):
    scores: list[AutomatedScore]


class VisibilityIn(BaseModel):
    visible: bool


def create_app(settings: Settings | None = None, clock: Callable[[], datetime] | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    now = clock or (lambda: datetime.now(UTC))
    db = Database(settings.db_path)
    pin_failures: dict[str, deque[float]] = defaultdict(deque)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        db.init()
        n = db.seed_teams(settings.teams_file)
        log.info("Database ready at %s; %d teams loaded from %s", settings.db_path, n, settings.teams_file)
        yield

    app = FastAPI(title="Hackathon Tracker API", lifespan=lifespan)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    # The frontend reads `message` from error bodies.
    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException):
        return JSONResponse({"success": False, "message": exc.detail}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in exc.errors())
        return JSONResponse({"success": False, "message": f"Invalid request. {problems}"}, status_code=422)

    def is_admin(key: str | None) -> bool:
        return bool(key) and hmac.compare_digest(key.encode(), settings.admin_key.encode())

    def require_admin(key: str | None) -> None:
        if not is_admin(key):
            raise HTTPException(401, "Invalid admin key.")

    def team_exists(conn, team_id: str) -> bool:
        return conn.execute("SELECT 1 FROM teams WHERE id = ?", (team_id,)).fetchone() is not None

    @app.get("/api/health")
    def health():
        return {"ok": True, "serverTime": iso(now())}

    @app.get("/api/board")
    def get_board():
        with db.connect() as conn:
            return queries.board(conn, settings, now())

    @app.patch("/api/teams/{team_id}/stages")
    def update_stages(team_id: str, body: StagesUpdate):
        failures = pin_failures[team_id]
        t = time.monotonic()
        while failures and t - failures[0] > PIN_WINDOW_S:
            failures.popleft()
        if len(failures) >= PIN_MAX_FAILURES:
            raise HTTPException(429, "Too many wrong PIN attempts. Wait a minute and try again.")

        with db.connect() as conn:
            row = conn.execute("SELECT pin_hash FROM teams WHERE id = ?", (team_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Team not found.")
            if not hmac.compare_digest(row["pin_hash"], hash_pin(team_id, body.pin.strip())):
                failures.append(t)
                raise HTTPException(401, "Invalid team PIN code.")
            stamp = iso(now())
            for key in STAGE_KEYS:
                value = getattr(body.stages, key)
                if value is not None:
                    conn.execute(
                        """
                        INSERT INTO stages (team_id, stage, done, updated_at) VALUES (?, ?, ?, ?)
                        ON CONFLICT (team_id, stage) DO UPDATE SET done = excluded.done, updated_at = excluded.updated_at
                        """,
                        (team_id, key, int(value), stamp),
                    )
        failures.clear()
        return {"success": True, "message": "Team stages updated successfully."}

    @app.post("/api/jury/scores", status_code=201)
    def submit_jury_score(body: JuryScoreIn):
        with db.connect() as conn:
            if not team_exists(conn, body.teamId):
                raise HTTPException(404, "Team not found.")
            # One score per jury member per team; resubmitting corrects it.
            conn.execute(
                """
                INSERT INTO jury_scores (team_id, jury_name, working_product, creativity, presentation, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (team_id, jury_name) DO UPDATE SET
                    working_product = excluded.working_product, creativity = excluded.creativity,
                    presentation = excluded.presentation, updated_at = excluded.updated_at
                """,
                (body.teamId, body.juryName, body.workingProduct, body.creativity, body.presentation, iso(now())),
            )
        return {"success": True, "message": "Jury score recorded successfully."}

    @app.get("/api/leaderboard")
    def get_leaderboard(x_admin_key: str | None = Header(default=None)):
        if x_admin_key and not is_admin(x_admin_key):
            raise HTTPException(401, "Invalid admin key.")
        with db.connect() as conn:
            visible = queries.leaderboard_visible(conn) or is_admin(x_admin_key)
            # While hidden, send no rankings at all so the lock isn't just cosmetic.
            return {"isVisible": visible, "rankings": queries.rankings(conn) if visible else []}

    @app.put("/api/admin/leaderboard")
    def set_leaderboard_visibility(body: VisibilityIn, x_admin_key: str | None = Header(default=None)):
        require_admin(x_admin_key)
        with db.connect() as conn:
            queries.set_leaderboard_visible(conn, body.visible)
        return {"success": True, "message": f"Leaderboard is now {'public' if body.visible else 'hidden'}."}

    @app.get("/api/cutoff-commits")
    def get_cutoff_commits():
        with db.connect() as conn:
            return queries.cutoff_commits(conn, settings, now())

    @app.post("/api/scores/automated")
    def submit_automated_scores(body: AutomatedScoresIn, x_admin_key: str | None = Header(default=None)):
        require_admin(x_admin_key)
        with db.connect() as conn:
            unknown = [s.teamId for s in body.scores if not team_exists(conn, s.teamId)]
            if unknown:
                raise HTTPException(404, f"Unknown team ids: {', '.join(unknown)}")
            for s in body.scores:
                # Quality and process arrive from different tools; a missing field keeps its stored value.
                conn.execute(
                    """
                    INSERT INTO automated_scores (team_id, quality_score, process_score, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT (team_id) DO UPDATE SET
                        quality_score = COALESCE(excluded.quality_score, automated_scores.quality_score),
                        process_score = COALESCE(excluded.process_score, automated_scores.process_score),
                        updated_at = excluded.updated_at
                    """,
                    (s.teamId, s.qualityScore, s.processScore, iso(now())),
                )
        return {"success": True, "message": f"Automated scores updated for {len(body.scores)} team(s)."}

    @app.post("/api/github/webhook")
    async def github_webhook(
        request: Request,
        x_github_event: str = Header(default=""),
        x_github_delivery: str = Header(default=""),
        x_hub_signature_256: str | None = Header(default=None),
    ):
        body = await request.body()
        if not verify_signature(body, settings.webhook_secret, x_hub_signature_256):
            raise HTTPException(401, "Invalid webhook signature.")
        try:
            payload = json.loads(body)
        except ValueError:
            raise HTTPException(400, "Webhook body must be JSON.") from None
        with db.connect() as conn:
            result = handle_event(conn, x_github_event, payload, x_github_delivery, settings.github_org, now())
        log.info("webhook %s (%s): %s", x_github_event, x_github_delivery, result)
        return {"success": True, "message": result}

    return app
