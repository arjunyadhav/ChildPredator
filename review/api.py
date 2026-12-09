import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .mobile import mobile_router
from .manglish import translate_turns
from .core import MAX_BYTES, Demo, analyze, parse

ROOT = Path(__file__).resolve().parents[1]
COOKIE = "review_session"
SESSION_SECONDS = 8 * 3600
RETENTION = 30 * 86400


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


def create_app(db_path=None, users=None, model=None, secure_cookie=None):
    db_path = Path(db_path or os.getenv("REVIEW_DB", "data/review.sqlite"))
    users = users if users is not None else json.loads(os.getenv("REVIEW_USERS_JSON") or "{}")
    secure_cookie = secure_cookie if secure_cookie is not None else os.getenv("REVIEW_SECURE_COOKIE") == "1"
    demo = Demo()

    def connect():
        db = sqlite3.connect(db_path, timeout=10)
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @asynccontextmanager
    async def lifespan(app):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY, owner TEXT NOT NULL, expires INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS analyses (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, created INTEGER NOT NULL, result TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS mobile_pairs (
                    id INTEGER PRIMARY KEY, parent_key TEXT UNIQUE NOT NULL,
                    child_key TEXT UNIQUE NOT NULL, expires INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS mobile_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, pair_id INTEGER NOT NULL
                    REFERENCES mobile_pairs(id) ON DELETE CASCADE,
                    created INTEGER NOT NULL, app TEXT NOT NULL, indicators TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS mobile_pair_alerts ON mobile_alerts(pair_id, id);
                CREATE INDEX IF NOT EXISTS analysis_owner ON analyses(owner, created);
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(mobile_alerts)")}
            if "preview" not in columns:
                db.execute("ALTER TABLE mobile_alerts ADD COLUMN preview TEXT")
            if "contact" not in columns:
                db.execute("ALTER TABLE mobile_alerts ADD COLUMN contact TEXT")
            if "event_id" not in columns:
                db.execute("ALTER TABLE mobile_alerts ADD COLUMN event_id TEXT")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS mobile_event ON mobile_alerts(pair_id,event_id)")
        checkpoint = os.getenv("REVIEW_CHECKPOINT")
        app.state.model = model
        if checkpoint and model is None:
            from .ml import Predictor
            app.state.model = Predictor(checkpoint)
        yield

    app = FastAPI(title="Conversation Review", lifespan=lifespan)

    app.include_router(mobile_router(connect))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        return JSONResponse({"detail": "Request fields are missing or invalid."}, status_code=422)

    def token_key(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def access(request: Request):
        token = request.cookies.get(COOKIE)
        if not token:
            raise HTTPException(401, "Sign in to continue.")
        now = int(time.time())
        with closing(connect()) as db, db:
            db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
            db.execute("DELETE FROM analyses WHERE created <= ?", (now - RETENTION,))
            session = db.execute("SELECT owner FROM sessions WHERE token = ?", (token_key(token),)).fetchone()
        if not session or session[0] not in users:
            raise HTTPException(401, "Sign in to continue.")
        return session[0]

    @app.middleware("http")
    async def request_limits(request, call_next):
        if request.url.path.startswith("/api/") and request.method in {"POST", "DELETE"}:
            if request.headers.get("sec-fetch-site") == "cross-site":
                return Response(status_code=403)
            if request.method == "POST":
                length = request.headers.get("content-length", "")
                if not length.isdecimal() or len(length) > 10:
                    return Response(status_code=411)
                if int(length) > MAX_BYTES + 16384:
                    return Response(status_code=413)
        if request.url.path == "/mobile/alerts" and request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or len(length) > 10:
                return Response(status_code=411)
            if int(length) > 4096:
                return Response(status_code=413)
        response = await call_next(request)
        if request.url.path.startswith(("/api/", "/mobile/")):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/health")
    def health():
        return {"status": "ok", "checkpoint_loaded": app.state.model is not None}

    @app.post("/api/login")
    def login(body: Login, response: Response, request: Request):
        expected = users.get(body.username, "")
        if not hmac.compare_digest(body.password.encode(), expected.encode()) or not expected:
            raise HTTPException(401, "Invalid username or password.")
        token = secrets.token_urlsafe(32)
        old = request.cookies.get(COOKIE)
        with closing(connect()) as db, db:
            if old:
                db.execute("DELETE FROM sessions WHERE token = ?", (token_key(old),))
            db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token_key(token), body.username, int(time.time()) + SESSION_SECONDS))
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict", secure=secure_cookie)
        return {"username": body.username}

    @app.get("/api/session")
    def session(owner=Depends(access)):
        return {"username": owner, "checkpoint_loaded": app.state.model is not None}

    @app.post("/api/logout")
    def logout(response: Response, request: Request):
        token = request.cookies.get(COOKIE)
        if token:
            with closing(connect()) as db, db:
                db.execute("DELETE FROM sessions WHERE token = ?", (token_key(token),))
        response.delete_cookie(COOKIE, secure=secure_cookie, httponly=True, samesite="strict")
        return {"signed_out": True}

    def reviewed(file, engine, owner):
        try:
            turns = parse(file.filename or "", file.file.read(MAX_BYTES + 1))
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        try:
            rendered = translate_turns(turns)
        except ValueError as error:
            raise HTTPException(503, str(error)) from None
        result = analyze(rendered, engine)
        for turn, translated, entry in zip(turns, rendered, result["timeline"], strict=True):
            if entry["alert"]:
                entry["message"] = turn.text
                if translated.text != turn.text:
                    entry["english"] = translated.text
        now = datetime.now(timezone.utc)
        result.update(id=secrets.token_urlsafe(18), analyzed_at=now.isoformat())
        with closing(connect()) as db, db:
            db.execute("INSERT INTO analyses VALUES (?, ?, ?, ?)",
                       (result["id"], owner, int(now.timestamp()), json.dumps(result)))
        for original, translated, entry in zip(turns, rendered, result["timeline"], strict=True):
            if original.text != translated.text:
                entry.update(message=original.text, english=translated.text)
        return result

    @app.get("/api/demo/fixture")
    def fixture(owner=Depends(access)):
        return FileResponse(ROOT / "fixtures/demo.txt", media_type="text/plain")

    @app.post("/api/demo/analyses", status_code=201)
    def demo_upload(file: UploadFile = File(...), owner=Depends(access)):
        return reviewed(file, demo, owner)

    @app.post("/api/model/analyses", status_code=201)
    def model_upload(file: UploadFile = File(...), owner=Depends(access)):
        if app.state.model is None:
            raise HTTPException(503, "No trained checkpoint is installed.")
        return reviewed(file, app.state.model, owner)

    @app.post("/api/model/explanations/{turn}")
    def explanation(turn: int, file: UploadFile = File(...), owner=Depends(access)):
        engine = app.state.model
        if engine is None:
            raise HTTPException(503, "No trained checkpoint is installed.")
        try:
            turns = parse(file.filename or "", file.file.read(MAX_BYTES + 1))
            if not 1 <= turn <= len(turns):
                raise ValueError("Turn is outside the upload.")
            return {"turn": turn, "tokens": engine.explain(translate_turns(turns[:turn]))}
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except TimeoutError:
            raise HTTPException(504, "Explanation exceeded the time budget.") from None

    @app.get("/api/analyses")
    def history(include_flags: bool = False, owner=Depends(access)):
        with closing(connect()) as db:
            rows = db.execute("SELECT result FROM analyses WHERE owner = ? ORDER BY created DESC, rowid DESC LIMIT 100", (owner,))
            summaries = []
            for row in rows:
                summary = json.loads(row[0])
                timeline = summary.pop("timeline", [])
                if include_flags:
                    summary["flags"] = [turn for turn in timeline if turn["alert"]]
                summaries.append(summary)
            return summaries

    @app.get("/api/analyses/{analysis_id}")
    def detail(analysis_id: str, owner=Depends(access)):
        with closing(connect()) as db:
            row = db.execute("SELECT result FROM analyses WHERE id = ? AND owner = ?", (analysis_id, owner)).fetchone()
        if row is None:
            raise HTTPException(404, "Analysis not found.")
        return json.loads(row[0])

    @app.delete("/api/analyses/{analysis_id}", status_code=204)
    def delete(analysis_id: str, owner=Depends(access)):
        with closing(connect()) as db, db:
            if not db.execute("DELETE FROM analyses WHERE id = ? AND owner = ?", (analysis_id, owner)).rowcount:
                raise HTTPException(404, "Analysis not found.")
        return Response(status_code=204)

    dist = ROOT / "frontend/dist"
    if dist.is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/")
        def dashboard():
            return FileResponse(dist / "index.html")

    return app


app = create_app()
