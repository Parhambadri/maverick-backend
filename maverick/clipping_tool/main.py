"""
clipping_tool/main.py — Maverick Clipping Tool (Standalone CLI)
================================================================
Use this to generate video clips from the command line without
running the full backend server.

Usage:
  python main.py --video /path/to/video.mp4 --output ./clips
  python main.py --url https://youtube.com/watch?v=... --min 30 --max 60
  python main.py --url https://twitch.tv/... --no-subtitles --horizontal

All clip generation uses multiprocessing for speed.
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import sys
from pathlib import Path

# Add backend to path so we can reuse the clipping router logic
sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from routers.clipping import (
    _download_video,
    _detect_highlights_audio,
    _generate_clip,
    _process_job,
)


def parse_args():
    p = argparse.ArgumentParser(description="Maverick Video Clipping Tool")
    p.add_argument("--video", help="Path to local video file")
    p.add_argument("--url",   help="URL of video to download and clip (YouTube, Twitch, etc.)")
    p.add_argument("--output", default="./clips", help="Output directory")
    p.add_argument("--min",  type=int, default=30, help="Minimum clip length (seconds)")
    p.add_argument("--max",  type=int, default=60, help="Maximum clip length (seconds)")
    p.add_argument("--no-subtitles", action="store_true", help="Skip auto-subtitle generation")
    p.add_argument("--horizontal", action="store_true", help="Output horizontal (16:9) instead of vertical (9:16)")
    p.add_argument("--workers", type=int, default=mp.cpu_count(), help="Number of parallel workers")
    return p.parse_args()


def main():
    args = parse_args()
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Get video path
    if args.url:
        print(f"📥 Downloading video from: {args.url}")
        video_path = _download_video(args.url, output_dir)
    elif args.video:
        video_path = Path(args.video)
        if not video_path.exists():
            print(f"❌ Video not found: {args.video}")
            sys.exit(1)
    else:
        print("❌ Provide --video or --url")
        sys.exit(1)

    print(f"✅ Video ready: {video_path}")

    # Detect highlights
    print(f"🔍 Detecting highlights (min={args.min}s, max={args.max}s)...")
    segments = _detect_highlights_audio(video_path, args.min, args.max)
    print(f"📊 Found {len(segments)} highlight segments")

    if not segments:
        print("⚠️  No highlights found. Check the video has audio.")
        sys.exit(0)

    # Generate clips in parallel
    fmt = "horizontal" if args.horizontal else "vertical"
    add_subs = not args.no_subtitles

    def clip_worker(args_tuple):
        i, (start, end) = args_tuple
        out = output_dir / f"clip_{i+1:03}.mp4"
        print(f"🎬 Clipping {i+1}/{len(segments)}: {start:.1f}s → {end:.1f}s")
        _generate_clip(video_path, start, end, out, fmt, add_subs)
        return str(out)

    with mp.Pool(processes=min(args.workers, len(segments))) as pool:
        results = pool.map(clip_worker, list(enumerate(segments)))

    print(f"\n✅ Done! {len(results)} clips saved to {output_dir}/")
    for r in results:
        print(f"   📹 {r}")


if __name__ == "__main__":
    main()
