"""
images/images.py — Image Generation Router
============================================
Supports two backends:
  1. Pollinations.ai — free, no API key required, generates via diffusion models
  2. Stability AI (optional) — requires STABILITY_API_KEY env var

Pollinations is the default: completely free, original AI-generated images,
no web-scraping, no copyright issues.
"""

from __future__ import annotations

import os
import urllib.parse

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

router = APIRouter()


class ImageRequest(BaseModel):
    prompt: str
    width: int = 1024
    height: int = 1024
    model: str = "flux"        # Pollinations model: "flux" | "turbo" | "stable-diffusion"
    seed: int | None = None


@router.post("/generate")
async def generate_image(req: ImageRequest):
    """
    Generate an original AI image using Pollinations.ai (free, no key needed).
    Returns the image as a streaming JPEG response.
    """
    encoded_prompt = urllib.parse.quote(req.prompt)
    seed_part = f"&seed={req.seed}" if req.seed is not None else ""
    url = (
        f"https://image.pollinations.ai/prompt/{encoded_prompt}"
        f"?width={req.width}&height={req.height}&model={req.model}{seed_part}&nologo=true"
    )

    async with httpx.AsyncClient(timeout=60) as client:
        try:
            resp = await client.get(url)
            resp.raise_for_status()
        except httpx.HTTPError as e:
            raise HTTPException(status_code=502, detail=f"Image generation failed: {e}")

    return StreamingResponse(
        iter([resp.content]),
        media_type=resp.headers.get("content-type", "image/jpeg"),
        headers={"X-Image-Model": req.model, "X-Prompt": req.prompt[:100]},
    )


@router.get("/url")
async def get_image_url(prompt: str, width: int = 1024, height: int = 1024, model: str = "flux"):
    """
    Returns a direct URL for the frontend to display (faster, avoids proxy).
    """
    encoded = urllib.parse.quote(prompt)
    url = (
        f"https://image.pollinations.ai/prompt/{encoded}"
        f"?width={width}&height={height}&model={model}&nologo=true"
    )
    return {"url": url, "prompt": prompt}
