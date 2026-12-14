"""Capability-based relay rail for the Android companion."""
import hashlib
import json
import secrets
import time
from contextlib import closing
from typing import Literal

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

RETENTION = 30 * 86400


class Alert(BaseModel):
    event_id: str | None = Field(default=None, pattern=r"^[a-f0-9-]{36}$")
    model_config = ConfigDict(extra="forbid")
    preview: str | None = Field(default=None, min_length=1, max_length=240)
    sealed: str | None = Field(default=None, max_length=3500, pattern=r"^[A-Za-z0-9_-]{16}\.[A-Za-z0-9_-]{22,}$")
    contact: str | None = Field(default=None, min_length=1, max_length=100)
    app: Literal["WhatsApp", "Discord", "Test", "Help request"]
    indicators: list[Literal["Secrecy language", "Private channel request", "Boundary pressure"]] = Field(max_length=3)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def mobile_router(connect):
    router = APIRouter(prefix="/mobile")

    def record_check_in(db, pair_id, now):
        db.execute("""INSERT INTO child_checkins VALUES (?, ?) ON CONFLICT(pair_id)
                      DO UPDATE SET checked_at=excluded.checked_at""", (pair_id, now))

    def authenticate(db, authorization, role):
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not 40 <= len(token) <= 64:
            raise HTTPException(401, "Pairing token required.")
        column = "parent_key" if role == "parent" else "child_key"
        row = db.execute(f"SELECT id FROM mobile_pairs WHERE {column} = ? AND expires > ?",
                         (digest(token), int(time.time()))).fetchone()
        if not row:
            raise HTTPException(401, "Pairing revoked or expired.")
        return row[0]

    @router.post("/pair", status_code=201)
    def pair():
        now = int(time.time())
        parent, child = (secrets.token_urlsafe(32) for _ in range(2))
        with closing(connect()) as db, db:
            db.execute("DELETE FROM mobile_alerts WHERE created <= ?", (now - RETENTION,))
            db.execute("DELETE FROM mobile_pairs WHERE expires <= ?", (now,))
            db.execute("INSERT INTO mobile_pairs(parent_key, child_key, expires) VALUES (?, ?, ?)",
                       (digest(parent), digest(child), now + RETENTION))
        return {"parent_token": parent, "child_token": child}

    @router.post("/alerts", status_code=201)
    def submit(alert: Alert, authorization: str | None = Header(default=None)):
        if alert.app == "Help request":
            if not (alert.sealed or (alert.preview and alert.preview.strip())) or alert.indicators or alert.contact:
                raise HTTPException(422, "A help request requires only the text chosen by the child.")
        elif len(alert.indicators) < 2:
            raise HTTPException(422, "At least two indicators are required.")
        if alert.sealed and (alert.preview or alert.contact):
            raise HTTPException(422, "Private alerts cannot include plaintext details.")
        if len(set(alert.indicators)) != len(alert.indicators):
            raise HTTPException(422, "Indicators must be distinct.")
        if alert.contact and not alert.preview:
            raise HTTPException(422, "Contact details require a flagged preview.")
        now = int(time.time())
        with closing(connect()) as db, db:
            pair_id = authenticate(db, authorization, "child")
            db.execute("DELETE FROM mobile_alerts WHERE created <= ?", (now - RETENTION,))
            db.execute("""INSERT INTO mobile_alerts(pair_id, created, app, indicators, preview, contact, event_id, sealed)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(pair_id,event_id) DO NOTHING""",
                       (pair_id, now, alert.app, json.dumps(alert.indicators), alert.preview, alert.contact, alert.event_id, alert.sealed))
            record_check_in(db, pair_id, now)
        return {"accepted": True}

    @router.get("/alerts")
    def list_alerts(authorization: str | None = Header(default=None)):
        with closing(connect()) as db:
            pair_id = authenticate(db, authorization, "parent")
            rows = db.execute("""SELECT id, created, app, indicators, preview, contact, sealed FROM mobile_alerts
                                 WHERE pair_id = ? AND created > ? ORDER BY id DESC LIMIT 100""",
                              (pair_id, int(time.time()) - RETENTION))
            return {"alerts": [{"id": row[0], "created": row[1], "app": row[2],
                                "indicators": json.loads(row[3]), "preview": row[4], "contact": row[5], "sealed": row[6]} for row in rows]}

    @router.post("/check-in", status_code=204)
    def check_in(authorization: str | None = Header(default=None)):
        with closing(connect()) as db, db:
            pair_id = authenticate(db, authorization, "child")
            record_check_in(db, pair_id, int(time.time()))
        return Response(status_code=204)

    @router.get("/status")
    def status(authorization: str | None = Header(default=None)):
        with closing(connect()) as db:
            pair_id = authenticate(db, authorization, "parent")
            row = db.execute("SELECT checked_at FROM child_checkins WHERE pair_id = ?", (pair_id,)).fetchone()
            return {"last_connected": row[0] if row else None}

    @router.delete("/pair", status_code=204)
    def revoke(authorization: str | None = Header(default=None)):
        with closing(connect()) as db, db:
            pair_id = authenticate(db, authorization, "parent")
            db.execute("DELETE FROM mobile_pairs WHERE id = ?", (pair_id,))
        return Response(status_code=204)

    return router
