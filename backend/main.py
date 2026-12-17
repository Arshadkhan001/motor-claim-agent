"""FastAPI app: serves the API under /api and the website from ../frontend."""
import json
import re
import uuid
import logging
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response, JSONResponse
from postgrest.exceptions import APIError
from fastapi.staticfiles import StaticFiles

import agent
import db
from config import (ALLOWED_MIME, MAX_FILE_BYTES, MAX_FILES, SUPABASE_ANON_KEY, SUPABASE_URL)
from schemas import ReviewIn

app = FastAPI(title="Motor Claim Agent")
FRONTEND = Path(__file__).resolve().parent.parent / "frontend"


@app.exception_handler(APIError)
async def database_error(_request, exc):
    logging.getLogger(__name__).error("Database request failed, code=%s", exc.code)
    detail = ("Database permissions are missing. Run supabase/repair_permissions.sql in the Supabase SQL Editor."
              if exc.code == "42501" else "Database request failed. Check the backend logs and database setup.")
    return JSONResponse(status_code=503, content={"detail": detail})


@app.get("/api/health")
def health():
    return {"status": "ok"}


# --- auth: the browser sends the Supabase access token; we verify it ----------
def current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Please log in.")
    try:
        user = db.user_from_token(authorization.removeprefix("Bearer "))
    except Exception:
        raise HTTPException(401, "Session expired. Please log in again.")
    if not user or getattr(user, "is_anonymous", False):
        raise HTTPException(401, "Please log in.")
    return {"id": user.id, "email": user.email, "role": db.get_role(user.id)}


def reviewer_only(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "reviewer":
        raise HTTPException(403, "Reviewers only.")
    return user


# --- routes ---------------------------------------------------------------------
@app.get("/config.js")
def config_js():
    """Public settings for the browser (the anon key is safe to expose)."""
    body = "window.APP_CONFIG = " + json.dumps(
        {"SUPABASE_URL": SUPABASE_URL, "SUPABASE_ANON_KEY": SUPABASE_ANON_KEY})
    return Response(body, media_type="application/javascript")


@app.get("/api/me")
def me(user: dict = Depends(current_user)):
    return user


@app.post("/api/claims")
def submit_claim(
    description: str = Form(...),
    files: list[UploadFile] = File(default=[]),
    user: dict = Depends(current_user),
):
    description = description.strip()
    if len(description) < 20 or len(description) > 10000:
        raise HTTPException(400, "Please describe what happened in at least 20 characters.")
    if not files or len(files) > MAX_FILES:
        raise HTTPException(400, f"Upload between 1 and {MAX_FILES} files.")

    loaded = []
    for f in files:
        data = f.file.read(MAX_FILE_BYTES + 1)
        if f.content_type not in ALLOWED_MIME:
            raise HTTPException(400, f"{f.filename}: only PDF, JPG, PNG or WEBP allowed.")
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(400, f"{f.filename}: file is larger than 5 MB.")
        if not data:
            raise HTTPException(400, "Proof files must not be empty.")
        loaded.append((f.filename or "file", f.content_type, data))

    claim_id = db.create_claim(user["id"], description)
    try:
        for name, mime, data in loaded:
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)[:180]
            db.save_document(claim_id, user["id"], f"{uuid.uuid4().hex}_{safe}", mime, data)
        db.log_event(claim_id, "submitted", {"files": [n for n, _, _ in loaded]})
    except Exception:
        db.update_claim(claim_id, {"status": "needs_review", "ai_reason": "Proof upload was incomplete. A reviewer must check the documents."})
        raise HTTPException(503, "Claim saved for review, but proof upload was incomplete. Check My claims before submitting again.") from None

    result = agent.process_claim(claim_id, description, [(d, m) for _, m, d in loaded])
    return {"id": claim_id, **result}


@app.get("/api/claims")
def my_claims(user: dict = Depends(current_user)):
    return db.list_claims(user["id"])


@app.get("/api/claims/{claim_id}")
def claim_detail(claim_id: uuid.UUID, user: dict = Depends(current_user)):
    claim = db.get_claim(str(claim_id))
    if not claim or (claim["user_id"] != user["id"] and user["role"] != "reviewer"):
        raise HTTPException(404, "Claim not found.")
    return db.get_claim_full(str(claim_id))


@app.get("/api/review/queue")
def queue(_: dict = Depends(reviewer_only)):
    return [db.get_claim_full(c["id"]) for c in db.review_queue()]


@app.post("/api/review/{claim_id}")
def review(claim_id: uuid.UUID, body: ReviewIn, user: dict = Depends(reviewer_only)):
    claim_id = str(claim_id)
    claim = db.get_claim(claim_id)
    if not claim or claim["status"] != "needs_review":
        raise HTTPException(404, "This claim is not waiting for review.")
    amount = (claim.get("extracted") or {}).get("estimated_amount")
    if body.decision == "approved" and (amount is None or amount <= 0):
        raise HTTPException(400, "Cannot approve without a positive assessed amount. Request a corrected claim.")
    updated = db.review_claim(claim_id, {
        "status": body.decision, "reviewer_id": user["id"], "reviewer_note": body.note,
        "approved_amount": amount if body.decision == "approved" else None})
    if not updated:
        raise HTTPException(409, "Another reviewer already decided this claim. Refresh the queue.")
    db.log_event(claim_id, "human_review", {"decision": body.decision, "note": body.note})
    return {"ok": True}


# Must be last: serves index.html, style.css, app.js
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="web")
