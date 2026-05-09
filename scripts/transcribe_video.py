"""Batch transcription utility for Lecture-Seek."""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
from pathlib import Path
from typing import Any

import imageio_ffmpeg
import oracledb
import whisper
from dotenv import load_dotenv

load_dotenv()


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _dsn() -> str:
    host = os.getenv("ORACLE_HOST", "localhost")
    port = int(os.getenv("ORACLE_PORT", "1521"))
    sid = os.getenv("ORACLE_SID", "").strip()
    if sid:
        return oracledb.makedsn(host=host, port=port, sid=sid)

    service_name = os.getenv("ORACLE_SERVICE_NAME", "XEPDB1")
    return oracledb.makedsn(host=host, port=port, service_name=service_name)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Transcribe a lecture video and store transcript segments.")
    parser.add_argument("--lecture-id", type=int, required=True, help="Target lecture ID from LECTURE table.")
    parser.add_argument("--video-path", type=str, required=True, help="Path to local .mp4 file.")
    parser.add_argument(
        "--model",
        type=str,
        default="base",
        help="Whisper model size (tiny, base, small, medium, large).",
    )
    return parser.parse_args()


def transcribe_video(video_path: Path, model_name: str) -> dict[str, Any]:
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")
    if video_path.suffix.lower() != ".mp4":
        raise ValueError("Only .mp4 files are accepted for this script.")

    ffmpeg_exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
    shim_dir = Path(".ffmpeg-bin")
    shim_dir.mkdir(parents=True, exist_ok=True)
    shim_exe = shim_dir / "ffmpeg.exe"
    if not shim_exe.exists():
        shutil.copy2(ffmpeg_exe, shim_exe)
    ffmpeg_dir = str(shim_dir.resolve())
    current_path = os.environ.get("PATH", "")
    if ffmpeg_dir not in current_path.split(os.pathsep):
        os.environ["PATH"] = f"{ffmpeg_dir}{os.pathsep}{current_path}"

    model = whisper.load_model(model_name)
    return model.transcribe(str(video_path), word_timestamps=False)


def insert_segments(lecture_id: int, segments: list[dict[str, Any]]) -> int:
    connection = oracledb.connect(
        user=_required_env("ORACLE_USER"),
        password=_required_env("ORACLE_PASSWORD"),
        dsn=_dsn(),
    )

    insert_sql = """
        INSERT INTO TRANSCRIPT_SEGMENT (LECTURE_ID, START_TIME, END_TIME, TEXT_CONTENT)
        VALUES (:lecture_id, :start_time, :end_time, :text_content)
    """

    inserted_count = 0
    try:
        with connection.cursor() as cursor:
            for segment in segments:
                text_content = (segment.get("text") or "").strip()
                if not text_content:
                    continue

                cursor.execute(
                    insert_sql,
                    {
                        "lecture_id": lecture_id,
                        "start_time": float(segment["start"]),
                        "end_time": float(segment["end"]),
                        "text_content": text_content,
                    },
                )
                inserted_count += 1

        connection.commit()
        return inserted_count
    finally:
        connection.close()


async def main() -> None:
    args = parse_args()
    video_path = Path(args.video_path)

    result = await asyncio.to_thread(transcribe_video, video_path, args.model)
    segments = result.get("segments", [])

    inserted = await asyncio.to_thread(insert_segments, args.lecture_id, segments)
    print(f"Transcription complete. Processed segments: {len(segments)}, attempted inserts: {inserted}")


if __name__ == "__main__":
    asyncio.run(main())
