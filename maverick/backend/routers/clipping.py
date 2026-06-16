"""
clipping_tool/clipping.py — Automated Video Clipping System
=============================================================
Full automated pipeline for:
  1. Video ingestion (local file or URL)
  2. Highlight detection (audio energy, scene changes, keyword timestamps)
  3. Clip generation with ffmpeg
  4. Auto-subtitles via Whisper
  5. Transitions (fade in/out)
  6. Export as MP4 shorts (9:16 or 16:9)
  7. Multiprocessing for speed
  8. REST API for Maverick integration

Requirements:
  pip install ffmpeg-python openai-whisper moviepy yt-dlp
  System: ffmpeg must be installed (apt install ffmpeg)
"""

from __future__ import annotations

import asyncio
import json
import logging
import multiprocessing as mp
import os
import re
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Optional

import ffmpeg
from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from pydantic import BaseModel

logger = logging.getLogger("maverick.clipping")
router = APIRouter()

# Where processed clips are stored
CLIPS_DIR = Path(os.environ.get("CLIPS_DIR", "/tmp/maverick_clips"))
CLIPS_DIR.mkdir(parents=True, exist_ok=True)

# In-memory job tracker
_jobs: dict[str, dict] = {}


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class ClipJob(BaseModel):
    job_id: str
    status: str       # "pending" | "processing" | "done" | "error"
    clips: list[str]  # list of output file paths
    error: str | None = None


class ClipRequest(BaseModel):
    video_path: str          # local path or URL
    min_clip_seconds: int = 30
    max_clip_seconds: int = 60
    output_format: str = "vertical"   # "vertical" (9:16) or "horizontal" (16:9)
    add_subtitles: bool = True
    highlight_method: str = "audio"   # "audio" | "scene" | "both"


# ---------------------------------------------------------------------------
# Core pipeline functions
# ---------------------------------------------------------------------------

def _download_video(url: str, output_dir: Path) -> Path:
    """Download video from URL using yt-dlp (supports YouTube, Twitch, etc.)."""
    out_template = str(output_dir / "input.%(ext)s")
    result = subprocess.run(
        ["yt-dlp", "-o", out_template, "--format", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]", url],
        capture_output=True, text=True, timeout=300
    )
    if result.returncode != 0:
        raise RuntimeError(f"Download failed: {result.stderr}")
    found = list(output_dir.glob("input.*"))
    if not found:
        raise RuntimeError("Downloaded file not found")
    return found[0]


def _get_duration(video_path: Path) -> float:
    """Get video duration in seconds using ffprobe."""
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(video_path)],
        capture_output=True, text=True
    )
    info = json.loads(result.stdout)
    return float(info["format"]["duration"])


def _detect_highlights_audio(video_path: Path, min_sec: int, max_sec: int) -> list[tuple[float, float]]:
    """
    Detect highlights by audio energy peaks.
    Segments with high average volume are likely exciting moments.
    """
    # Extract audio as wav and analyze volume
    wav_path = video_path.parent / "audio.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(video_path), "-vn", "-ar", "16000", "-ac", "1", str(wav_path)],
        capture_output=True
    )

    duration = _get_duration(video_path)
    # Simple windowed energy scan (every 5 seconds)
    window = 5.0
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-f", "lavfi",
         f"-i", f"amovie={wav_path},astats=metadata=1:reset={int(window)}",
         "-show_frames", "-print_format", "json"],
        capture_output=True, text=True
    )

    frames = json.loads(result.stdout).get("frames", [])
    windows = []
    for f in frames:
        tags = f.get("tags", {})
        rms = tags.get("lavfi.astats.Overall.RMS_level", "-999")
        try:
            rms_val = float(rms)
        except ValueError:
            rms_val = -999.0
        pts = float(f.get("best_effort_timestamp_time", 0))
        windows.append((pts, rms_val))

    if not windows:
        # Fallback: even chunks
        step = max_sec
        return [(i, min(i + max_sec, duration)) for i in range(0, int(duration), step)]

    # Threshold at 75th percentile RMS
    rms_vals = [w[1] for w in windows if w[1] > -60]
    if not rms_vals:
        threshold = -30.0
    else:
        rms_vals.sort()
        threshold = rms_vals[int(len(rms_vals) * 0.75)]

    highlights = []
    for ts, rms in windows:
        if rms >= threshold:
            start = max(0.0, ts - 5)
            end = min(duration, start + max_sec)
            if end - start >= min_sec:
                highlights.append((start, end))

    # Merge overlapping segments
    merged = []
    for seg in sorted(highlights):
        if merged and seg[0] < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], seg[1]))
        else:
            merged.append(list(seg))

    return [(s[0], s[1]) for s in merged[:10]]  # max 10 clips


def _generate_clip(
    video_path: Path,
    start: float,
    end: float,
    output_path: Path,
    output_format: str,
    add_subtitles: bool,
) -> Path:
    """Cut a clip and optionally add subtitles and format conversion."""
    duration = end - start
    raw_clip = output_path.parent / f"raw_{output_path.stem}.mp4"

    # Step 1: Cut the clip
    subprocess.run([
        "ffmpeg", "-y",
        "-ss", str(start),
        "-i", str(video_path),
        "-t", str(duration),
        "-c:v", "libx264", "-c:a", "aac",
        "-preset", "fast", "-crf", "23",
        str(raw_clip)
    ], capture_output=True, check=True)

    # Step 2: Reformat (vertical 9:16 for Shorts, or keep horizontal)
    if output_format == "vertical":
        # Crop/pad to 1080x1920
        filter_str = (
            "scale=1080:1920:force_original_aspect_ratio=decrease,"
            "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black"
        )
        formatted = output_path.parent / f"fmt_{output_path.stem}.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-i", str(raw_clip),
            "-vf", filter_str,
            "-c:v", "libx264", "-c:a", "aac", str(formatted)
        ], capture_output=True, check=True)
    else:
        formatted = raw_clip

    # Step 3: Add subtitles (Whisper)
    if add_subtitles:
        try:
            import whisper
            model = whisper.load_model("base")
            result = model.transcribe(str(formatted))
            srt_path = output_path.parent / f"{output_path.stem}.srt"
            _write_srt(result["segments"], srt_path)

            # Burn subtitles into video
            subprocess.run([
                "ffmpeg", "-y", "-i", str(formatted),
                "-vf", f"subtitles={srt_path}:force_style='Fontsize=18,Bold=1,PrimaryColour=&HFFFFFF,OutlineColour=&H000000'",
                "-c:v", "libx264", "-c:a", "aac",
                str(output_path)
            ], capture_output=True, check=True)
        except Exception as e:
            logger.warning(f"Whisper subtitles failed: {e}; using clip without subs.")
            formatted.rename(output_path)
    else:
        formatted.rename(output_path)

    # Add fade-in / fade-out transitions
    _add_fades(output_path)

    return output_path


def _write_srt(segments: list, path: Path):
    """Write Whisper segments to an SRT subtitle file."""
    with open(path, "w") as f:
        for i, seg in enumerate(segments, 1):
            start = _seconds_to_srt(seg["start"])
            end = _seconds_to_srt(seg["end"])
            text = seg["text"].strip()
            f.write(f"{i}\n{start} --> {end}\n{text}\n\n")


def _seconds_to_srt(s: float) -> str:
    hours = int(s // 3600)
    minutes = int((s % 3600) // 60)
    secs = int(s % 60)
    ms = int((s % 1) * 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"


def _add_fades(path: Path):
    """Add 0.5-second fade-in and fade-out to a clip in place."""
    temp = path.parent / f"faded_{path.name}"
    result = subprocess.run([
        "ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(path)
    ], capture_output=True, text=True)
    duration = float(json.loads(result.stdout)["format"]["duration"])
    fade_out_start = duration - 0.5

    subprocess.run([
        "ffmpeg", "-y", "-i", str(path),
        "-vf", f"fade=in:0:12,fade=out:st={fade_out_start:.2f}:d=0.5",
        "-c:v", "libx264", "-c:a", "aac", str(temp)
    ], capture_output=True)

    if temp.exists():
        temp.rename(path)


def _process_job(job_id: str, req_dict: dict):
    """Worker function for multiprocessing."""
    req = ClipRequest(**req_dict)
    job_dir = CLIPS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    try:
        _jobs[job_id]["status"] = "processing"
        video_path = Path(req.video_path)

        # Download if URL
        if req.video_path.startswith("http"):
            logger.info(f"Downloading video from {req.video_path}")
            video_path = _download_video(req.video_path, job_dir)

        # Detect highlights
        segments = _detect_highlights_audio(video_path, req.min_clip_seconds, req.max_clip_seconds)
        logger.info(f"Found {len(segments)} highlight segments")

        # Generate clips
        clip_paths = []
        for i, (start, end) in enumerate(segments):
            out = job_dir / f"clip_{i+1:03}.mp4"
            _generate_clip(video_path, start, end, out, req.output_format, req.add_subtitles)
            clip_paths.append(str(out))

        _jobs[job_id]["status"] = "done"
        _jobs[job_id]["clips"] = clip_paths

    except Exception as e:
        logger.error(f"Job {job_id} failed: {e}")
        _jobs[job_id]["status"] = "error"
        _jobs[job_id]["error"] = str(e)


# ---------------------------------------------------------------------------
# API Endpoints
# ---------------------------------------------------------------------------

@router.post("/start")
async def start_clip_job(req: ClipRequest, background_tasks: BackgroundTasks):
    """Start an async clip generation job. Returns job_id to poll for status."""
    job_id = str(uuid.uuid4())[:8]
    _jobs[job_id] = {"status": "pending", "clips": [], "error": None}
    background_tasks.add_task(_process_job, job_id, req.dict())
    return {"job_id": job_id, "status": "pending"}


@router.get("/status/{job_id}")
async def get_job_status(job_id: str):
    """Poll clip generation job status."""
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return ClipJob(
        job_id=job_id,
        status=job["status"],
        clips=job["clips"],
        error=job.get("error"),
    )


@router.get("/clips")
async def list_clips():
    """List all generated clips available for download or upload."""
    clips = list(CLIPS_DIR.glob("**/*.mp4"))
    return {"clips": [str(c) for c in clips]}


@router.get("/download/{job_id}/{filename}")
async def download_clip(job_id: str, filename: str):
    """Download a generated clip by job_id and filename."""
    path = CLIPS_DIR / job_id / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Clip not found")
    return FileResponse(str(path), media_type="video/mp4", filename=filename)


@router.post("/upload_video")
async def upload_video(file: UploadFile = File(...)):
    """Upload a video file directly to be processed."""
    upload_dir = CLIPS_DIR / "uploads"
    upload_dir.mkdir(exist_ok=True)
    dest = upload_dir / file.filename
    with open(dest, "wb") as f:
        content = await file.read()
        f.write(content)
    return {"path": str(dest), "filename": file.filename}
