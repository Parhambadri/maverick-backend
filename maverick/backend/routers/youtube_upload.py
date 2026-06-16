"""
social_media/youtube_upload.py — YouTube Shorts Upload via OAuth 2.0
======================================================================
Uses the official YouTube Data API v3.
OAuth tokens are stored in a local JSON file (never hard-coded).
Maverick can:
  - Initiate the OAuth flow to connect your YouTube account
  - Upload MP4 clips as YouTube Shorts
  - Set title, description, tags, visibility
  - Schedule uploads (publishAt)
  - List pending clips and let you choose which to upload

Requirements:
  pip install google-auth google-auth-oauthlib google-api-python-client
  Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in environment.
  Or place credentials.json (from Google Cloud Console) in /backend/
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, BackgroundTasks
from fastapi.responses import RedirectResponse, JSONResponse
from pydantic import BaseModel

router = APIRouter()

# Paths
TOKEN_PATH       = Path(os.environ.get("TOKEN_PATH", "/tmp/maverick_yt_token.json"))
CREDENTIALS_PATH = Path(os.environ.get("CREDENTIALS_PATH", "./credentials.json"))
CLIPS_DIR        = Path(os.environ.get("CLIPS_DIR", "/tmp/maverick_clips"))

# OAuth scopes needed for YouTube upload
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class UploadRequest(BaseModel):
    clip_path: str
    title: str
    description: str = "Uploaded by Maverick AI"
    tags: list[str] = []
    visibility: str = "public"        # "public" | "private" | "unlisted"
    scheduled_time: Optional[str] = None  # ISO 8601, e.g. "2025-12-01T18:00:00Z"


class AutoUploadRequest(BaseModel):
    job_id: str
    title_prefix: str = "Maverick Clip"
    visibility: str = "public"


# ---------------------------------------------------------------------------
# OAuth helpers
# ---------------------------------------------------------------------------

def _get_credentials():
    """Load credentials from token file or raise if not authenticated."""
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request

        if TOKEN_PATH.exists():
            creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
                _save_token(creds)
            if creds and creds.valid:
                return creds
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Auth error: {e}")

    raise HTTPException(
        status_code=401,
        detail="Not authenticated with YouTube. Call /api/youtube/auth to start OAuth."
    )


def _save_token(creds):
    TOKEN_PATH.write_text(creds.to_json())


def _build_youtube(creds):
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=creds)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/auth")
async def start_oauth():
    """
    Step 1 of OAuth: Redirect user to Google's authorization page.
    After authorization, Google redirects to /api/youtube/callback.
    """
    try:
        from google_auth_oauthlib.flow import Flow
    except ImportError:
        raise HTTPException(status_code=500, detail="google-auth-oauthlib not installed")

    if CREDENTIALS_PATH.exists():
        flow = Flow.from_client_secrets_file(
            str(CREDENTIALS_PATH), scopes=SCOPES,
            redirect_uri="http://localhost:8000/api/youtube/callback"
        )
    else:
        # Fallback: build from env vars
        client_id = os.environ.get("GOOGLE_CLIENT_ID")
        client_secret = os.environ.get("GOOGLE_CLIENT_SECRET")
        if not client_id or not client_secret:
            raise HTTPException(
                status_code=500,
                detail="Set GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET env vars or place credentials.json in /backend/"
            )
        flow = Flow.from_client_config(
            {
                "web": {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            },
            scopes=SCOPES,
            redirect_uri="http://localhost:8000/api/youtube/callback"
        )

    auth_url, _ = flow.authorization_url(prompt="consent", access_type="offline")
    return {"auth_url": auth_url, "message": "Visit this URL to connect your YouTube account."}


@router.get("/callback")
async def oauth_callback(code: str, state: str = ""):
    """OAuth callback — exchanges code for tokens and saves them."""
    try:
        from google_auth_oauthlib.flow import Flow

        if CREDENTIALS_PATH.exists():
            flow = Flow.from_client_secrets_file(
                str(CREDENTIALS_PATH), scopes=SCOPES,
                redirect_uri="http://localhost:8000/api/youtube/callback"
            )
        else:
            client_id = os.environ.get("GOOGLE_CLIENT_ID")
            client_secret = os.environ.get("GOOGLE_CLIENT_SECRET")
            flow = Flow.from_client_config(
                {"web": {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }},
                scopes=SCOPES,
                redirect_uri="http://localhost:8000/api/youtube/callback"
            )

        flow.fetch_token(code=code)
        _save_token(flow.credentials)
        return {"status": "success", "message": "YouTube account connected! You can now upload clips."}

    except Exception as e:
        raise HTTPException(status_code=400, detail=f"OAuth failed: {e}")


@router.get("/status")
async def auth_status():
    """Check if YouTube is connected."""
    if TOKEN_PATH.exists():
        return {"connected": True, "token_file": str(TOKEN_PATH)}
    return {"connected": False, "message": "Call /api/youtube/auth to connect."}


@router.post("/upload")
async def upload_clip(req: UploadRequest):
    """
    Upload a single clip to YouTube as a Short.
    Clip path must be an existing MP4 file.
    """
    creds = _get_credentials()
    youtube = _build_youtube(creds)

    clip_path = Path(req.clip_path)
    if not clip_path.exists():
        raise HTTPException(status_code=404, detail=f"Clip not found: {req.clip_path}")

    try:
        from googleapiclient.http import MediaFileUpload

        body = {
            "snippet": {
                "title": req.title,
                "description": req.description,
                "tags": req.tags,
                "categoryId": "22",  # People & Blogs (adjust as needed)
            },
            "status": {
                "privacyStatus": req.visibility,
                "selfDeclaredMadeForKids": False,
            }
        }

        # Schedule if requested
        if req.scheduled_time:
            body["status"]["publishAt"] = req.scheduled_time
            body["status"]["privacyStatus"] = "private"  # Required for scheduling

        media = MediaFileUpload(str(clip_path), mimetype="video/mp4", resumable=True)

        request = youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media
        )

        response = request.execute()
        video_id = response.get("id")
        return {
            "status": "uploaded",
            "video_id": video_id,
            "url": f"https://youtube.com/shorts/{video_id}",
            "title": req.title,
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {e}")


@router.post("/auto_upload/{job_id}")
async def auto_upload_job_clips(job_id: str, visibility: str = "public", title_prefix: str = "Maverick Clip"):
    """
    Auto-upload all clips from a clipping job as YouTube Shorts.
    """
    creds = _get_credentials()
    job_dir = CLIPS_DIR / job_id
    clips = list(job_dir.glob("clip_*.mp4")) if job_dir.exists() else []

    if not clips:
        raise HTTPException(status_code=404, detail=f"No clips found for job {job_id}")

    results = []
    for i, clip in enumerate(sorted(clips), 1):
        try:
            result = await upload_clip(UploadRequest(
                clip_path=str(clip),
                title=f"{title_prefix} #{i}",
                visibility=visibility,
            ))
            results.append(result)
        except Exception as e:
            results.append({"clip": clip.name, "error": str(e)})

    return {"uploaded": len([r for r in results if "video_id" in r]), "results": results}
