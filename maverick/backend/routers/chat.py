"""
chatbot/chat.py — Maverick Chat Router
=======================================
Handles text chat via the Anthropic API (Claude).
Also runs the command parser to detect tool intents
and routes to the correct backend function.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import AsyncGenerator

import anthropic
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

router = APIRouter()

# Load personality
_PERSONALITY_FILE = Path(__file__).parent.parent.parent / "personality" / "personality.json"
with open(_PERSONALITY_FILE) as f:
    _PERSONALITY = json.load(f)

SYSTEM_PROMPT = _PERSONALITY["system_prompt"]

# Anthropic client — key from env
_client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class ChatMessage(BaseModel):
    role: str          # "user" | "assistant"
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage]


# ---------------------------------------------------------------------------
# Intent / command detection
# ---------------------------------------------------------------------------

_INTENT_PATTERNS = [
    (r"(generate|create|draw|make).*(image|picture|photo|illustration)", "image_generate"),
    (r"(search|look up|find|google|browse)\s+(?:the web|web|internet|online)?\s*for", "web_search"),
    (r"(show|display|open)\s+(map|radar|aircraft|flights?|planes?)", "radar_open"),
    (r"(filter|show only|display only).*(military|drone|jet|iriaf|usaf|raf)", "radar_filter"),
    (r"(clip|cut|trim|highlight|generate clips?|create shorts?)", "clipping"),
    (r"(upload|post|publish).*(youtube|shorts?|video)", "youtube_upload"),
    (r"(what is|explain|tell me about|identify)\s+(this\s+)?aircraft", "aircraft_explain"),
]


def detect_intent(text: str) -> str | None:
    """Return tool intent string if a command pattern matches, else None."""
    lower = text.lower()
    for pattern, intent in _INTENT_PATTERNS:
        if re.search(pattern, lower):
            return intent
    return None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/")
async def chat_endpoint(req: ChatRequest):
    """
    Main chat endpoint.
    Streams Maverick's reply using Anthropic's messages API.
    Also returns detected intent so the frontend can trigger tools.
    """
    if not _client.api_key:
        raise HTTPException(status_code=500, detail="ANTHROPIC_API_KEY not set")

    messages = [{"role": m.role, "content": m.content} for m in req.messages]

    # Detect intent from the last user message
    last_user = next(
        (m.content for m in reversed(req.messages) if m.role == "user"), ""
    )
    intent = detect_intent(last_user)

    async def stream_response() -> AsyncGenerator[str, None]:
        # First, yield the detected intent as metadata so the frontend can act on it
        if intent:
            yield f"data: {{\"type\":\"intent\",\"intent\":\"{intent}\"}}\n\n"

        # Stream the LLM response
        with _client.messages.stream(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            messages=messages,
        ) as stream:
            for text in stream.text_stream:
                payload = json.dumps({"type": "text", "delta": text})
                yield f"data: {payload}\n\n"

        yield "data: {\"type\":\"done\"}\n\n"

    return StreamingResponse(stream_response(), media_type="text/event-stream")
