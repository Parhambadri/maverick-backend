"""
voice/voice_engine.py — Maverick Voice Engine
================================================
Provides:
  1. Wake word detection: "Hey Maverick" using pvporcupine (free tier)
     Fallback: simple energy-based detection + Whisper keyword search
  2. Speech-to-Text (STT) via OpenAI Whisper (runs locally, free)
  3. Text-to-Speech (TTS) via pyttsx3 (offline) or edge-tts (online, free)

Usage (standalone):
  python voice_engine.py

The voice engine sends transcribed commands to the Maverick backend
via HTTP POST to /api/chat/.

Requirements:
  pip install openai-whisper sounddevice numpy pyttsx3 edge-tts pvporcupine requests
  System: portaudio (apt install portaudio19-dev)
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import queue
import threading
import time
from pathlib import Path

import numpy as np
import requests
import sounddevice as sd

logger = logging.getLogger("maverick.voice")

SAMPLE_RATE  = 16000
CHANNELS     = 1
CHUNK        = 1024
BACKEND_URL  = "http://localhost:8000/api/chat/"

# ---------------------------------------------------------------------------
# Wake Word Detection
# ---------------------------------------------------------------------------

def _detect_wake_word_energy(audio_chunk: np.ndarray, threshold: float = 0.02) -> bool:
    """Simple energy-based voice activity detection (no API key needed)."""
    return float(np.sqrt(np.mean(audio_chunk**2))) > threshold


def listen_for_wake_word() -> bool:
    """
    Listen in the background and return True when wake phrase is detected.
    Uses Whisper to transcribe a short buffer, then checks for 'maverick'.
    """
    import whisper
    model = whisper.load_model("tiny.en")  # tiny = fast, ~40ms on CPU

    buffer: list[np.ndarray] = []
    LISTEN_SECONDS = 3  # Check every 3 seconds

    def callback(indata, frames, time_info, status):
        buffer.append(indata.copy().flatten())

    print("🎧 Listening for 'Hey Maverick'...")
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=CHANNELS,
                        dtype="float32", blocksize=CHUNK, callback=callback):
        while True:
            time.sleep(LISTEN_SECONDS)
            if not buffer:
                continue
            audio = np.concatenate(buffer[-int(SAMPLE_RATE * LISTEN_SECONDS / CHUNK):])
            buffer.clear()

            # Skip if no voice activity
            if not _detect_wake_word_energy(audio):
                continue

            # Transcribe with Whisper
            try:
                result = model.transcribe(audio, language="en", fp16=False)
                text = result["text"].lower()
                if "maverick" in text:
                    print(f"✅ Wake word detected! Heard: {text}")
                    return True
            except Exception as e:
                logger.debug(f"STT error: {e}")


# ---------------------------------------------------------------------------
# Speech-to-Text (Whisper)
# ---------------------------------------------------------------------------

def record_command(max_seconds: int = 10) -> np.ndarray:
    """
    Record audio until silence is detected, up to max_seconds.
    Returns numpy array of float32 audio.
    """
    logger.info("🎙️ Recording command...")
    frames: list[np.ndarray] = []
    silence_count = 0
    SILENCE_THRESHOLD = 0.01
    SILENCE_FRAMES = int(SAMPLE_RATE / CHUNK * 1.5)  # 1.5 seconds of silence

    def callback(indata, frame_count, time_info, status):
        frames.append(indata.copy().flatten())
        if _detect_wake_word_energy(indata.flatten(), SILENCE_THRESHOLD):
            nonlocal silence_count
            silence_count = 0
        else:
            silence_count += 1

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=CHANNELS,
                        dtype="float32", blocksize=CHUNK, callback=callback):
        start = time.time()
        while (time.time() - start) < max_seconds and silence_count < SILENCE_FRAMES:
            time.sleep(0.1)

    return np.concatenate(frames) if frames else np.zeros(SAMPLE_RATE)


def transcribe(audio: np.ndarray, language: str = "auto") -> str:
    """
    Transcribe audio using Whisper locally.
    language: "en" | "fa" | "auto"
    """
    import whisper
    model = whisper.load_model("base")  # base: good accuracy, ~150MB
    lang = None if language == "auto" else language
    result = model.transcribe(audio, language=lang, fp16=False)
    return result["text"].strip()


# ---------------------------------------------------------------------------
# Text-to-Speech
# ---------------------------------------------------------------------------

async def speak_edge_tts(text: str, voice: str = "en-US-GuyNeural"):
    """
    Speak text using edge-tts (Microsoft TTS, free, no API key).
    en-US-GuyNeural = deep, smooth male voice.
    fa-IR-FaridNeural = Farsi male voice.
    """
    try:
        import edge_tts
        import tempfile
        import subprocess

        out = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(out.name)
        subprocess.Popen(["mpg123", "-q", out.name])
    except Exception as e:
        logger.error(f"TTS failed: {e}")
        _speak_fallback(text)


def _speak_fallback(text: str):
    """Offline TTS fallback using pyttsx3."""
    try:
        import pyttsx3
        engine = pyttsx3.init()
        voices = engine.getProperty("voices")
        # Pick a lower-pitched voice if available
        for v in voices:
            if "male" in v.name.lower() or "david" in v.name.lower():
                engine.setProperty("voice", v.id)
                break
        engine.setProperty("rate", 165)
        engine.say(text)
        engine.runAndWait()
    except Exception as e:
        logger.error(f"Fallback TTS also failed: {e}")


def detect_language(text: str) -> str:
    """Simple heuristic: if text has Farsi characters, return 'fa'."""
    farsi_range = range(0x0600, 0x06FF)
    for ch in text:
        if ord(ch) in farsi_range:
            return "fa"
    return "en"


def get_tts_voice(lang: str) -> str:
    """Return the best edge-tts voice for the given language."""
    return {
        "fa": "fa-IR-FaridNeural",
        "en": "en-US-GuyNeural",
    }.get(lang, "en-US-GuyNeural")


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def send_to_backend(text: str) -> str:
    """Send command text to Maverick backend and return response."""
    try:
        resp = requests.post(
            BACKEND_URL,
            json={"messages": [{"role": "user", "content": text}]},
            stream=True,
            timeout=30,
        )
        full_text = ""
        for line in resp.iter_lines():
            if line and line.startswith(b"data: "):
                data = json.loads(line[6:])
                if data.get("type") == "text":
                    full_text += data.get("delta", "")
        return full_text.strip()
    except Exception as e:
        return f"Error contacting Maverick: {e}"


async def run_voice_loop():
    """Main voice assistant loop."""
    print("🤖 Maverick Voice Engine started. Say 'Hey Maverick' to activate.")
    while True:
        # Wait for wake word
        if listen_for_wake_word():
            # Record and transcribe command
            audio = record_command()
            command = transcribe(audio)
            print(f"📝 Command: {command}")

            if not command:
                continue

            # Send to backend
            response = send_to_backend(command)
            print(f"🤖 Maverick: {response}")

            # Speak response
            lang = detect_language(response)
            voice = get_tts_voice(lang)
            await speak_edge_tts(response, voice)


if __name__ == "__main__":
    asyncio.run(run_voice_loop())
