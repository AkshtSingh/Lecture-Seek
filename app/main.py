"""FastAPI entrypoint for Lecture-Seek."""

from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import imageio_ffmpeg
import oracledb
import whisper
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.database import close_pool, get_connection, get_settings, init_pool, pool_initialized

app = FastAPI(title="Lecture-Seek API", version="1.0.0")
MEDIA_DIR = Path("media")
ALLOWED_VIDEO_EXTENSIONS = {".mp4"}
MEDIA_DIR.mkdir(parents=True, exist_ok=True)
DEFAULT_WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")
DEFAULT_APP_HOST = os.getenv("APP_HOST", "0.0.0.0")
DEFAULT_APP_PORT = int(os.getenv("APP_PORT", "8000"))

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ViewLogPayload(BaseModel):
    student_id: int = Field(..., gt=0)
    lecture_id: int = Field(..., gt=0)
    completion_pct: float = Field(..., ge=0, le=100)


def _ensure_ffmpeg_available() -> None:
    """Ensure ffmpeg is available in PATH."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    source_path = Path(ffmpeg_exe)
    shim_dir = Path(".ffmpeg-bin")
    shim_dir.mkdir(parents=True, exist_ok=True)
    shim_exe = shim_dir / "ffmpeg.exe"
    if not shim_exe.exists():
        shutil.copy2(source_path, shim_exe)

    ffmpeg_dir = str(shim_dir.resolve())
    current_path = os.environ.get("PATH", "")
    if ffmpeg_dir not in current_path.split(os.pathsep):
        os.environ["PATH"] = f"{ffmpeg_dir}{os.pathsep}{current_path}"


def _browser_host(host: str) -> str:
    if host in {"0.0.0.0", "::", ""}:
        return "127.0.0.1"
    return host


def _ensure_transcription_table() -> None:
    create_sql = """
        CREATE TABLE TRANSCRIPTION_JOB (
            LECTURE_ID NUMBER PRIMARY KEY,
            STATUS VARCHAR2(20 CHAR) NOT NULL,
            ERROR_MESSAGE VARCHAR2(4000 CHAR),
            SEGMENT_COUNT NUMBER DEFAULT 0 NOT NULL,
            UPDATED_AT TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
            CONSTRAINT FK_TRANSCRIPTION_JOB_LECTURE
                FOREIGN KEY (LECTURE_ID) REFERENCES LECTURE (LECTURE_ID)
                ON DELETE CASCADE
        )
    """
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(create_sql)
            connection.commit()
    except oracledb.DatabaseError as exc:
        error_obj = exc.args[0]
        if getattr(error_obj, "code", None) != 955:
            raise


def _transcribe_and_store_segments(lecture_id: int, video_path: str, model_name: str) -> None:
    """Transcribe a lecture and store transcript segments."""
    try:
        if not pool_initialized():
            init_pool()
        _ensure_ffmpeg_available()

        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    MERGE INTO TRANSCRIPTION_JOB tj
                    USING (SELECT :lecture_id AS LECTURE_ID FROM dual) src
                    ON (tj.LECTURE_ID = src.LECTURE_ID)
                    WHEN MATCHED THEN
                        UPDATE SET STATUS = :status, ERROR_MESSAGE = NULL, UPDATED_AT = :updated_at
                    WHEN NOT MATCHED THEN
                        INSERT (LECTURE_ID, STATUS, ERROR_MESSAGE, SEGMENT_COUNT, UPDATED_AT)
                        VALUES (:lecture_id, :status, NULL, 0, :updated_at)
                    """,
                    {
                        "lecture_id": lecture_id,
                        "status": "processing",
                        "updated_at": datetime.utcnow(),
                    },
                )
            connection.commit()

        model = whisper.load_model(model_name)
        transcription = model.transcribe(video_path, word_timestamps=False)
        segments = transcription.get("segments", [])

        delete_sql = "DELETE FROM TRANSCRIPT_SEGMENT WHERE LECTURE_ID = :lecture_id"
        insert_sql = """
            INSERT INTO TRANSCRIPT_SEGMENT (LECTURE_ID, START_TIME, END_TIME, TEXT_CONTENT)
            VALUES (:lecture_id, :start_time, :end_time, :text_content)
        """

        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(delete_sql, {"lecture_id": lecture_id})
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
                cursor.execute(
                    """
                    UPDATE TRANSCRIPTION_JOB
                       SET STATUS = :status,
                           ERROR_MESSAGE = NULL,
                           SEGMENT_COUNT = :segment_count,
                           UPDATED_AT = :updated_at
                     WHERE LECTURE_ID = :lecture_id
                    """,
                    {
                        "status": "done",
                        "segment_count": len(segments),
                        "updated_at": datetime.utcnow(),
                        "lecture_id": lecture_id,
                    },
                )
            connection.commit()
        print(f"[transcription] Completed lecture_id={lecture_id}, segments={len(segments)}")
    except Exception as exc:
        if pool_initialized():
            with get_connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        MERGE INTO TRANSCRIPTION_JOB tj
                        USING (SELECT :lecture_id AS LECTURE_ID FROM dual) src
                        ON (tj.LECTURE_ID = src.LECTURE_ID)
                        WHEN MATCHED THEN
                            UPDATE SET STATUS = :status, ERROR_MESSAGE = :error_message, UPDATED_AT = :updated_at
                        WHEN NOT MATCHED THEN
                            INSERT (LECTURE_ID, STATUS, ERROR_MESSAGE, SEGMENT_COUNT, UPDATED_AT)
                            VALUES (:lecture_id, :status, :error_message, 0, :updated_at)
                        """,
                        {
                            "lecture_id": lecture_id,
                            "status": "failed",
                            "error_message": str(exc)[:4000],
                            "updated_at": datetime.utcnow(),
                        },
                    )
                connection.commit()
        print(f"[transcription] Failed for lecture_id={lecture_id}: {exc}")


@app.on_event("startup")
def on_startup() -> None:
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        init_pool()
        _ensure_transcription_table()
    except Exception as exc:
        print(f"[startup] Oracle pool init skipped: {exc}")

    reachable_host = _browser_host(DEFAULT_APP_HOST)
    print(f"[startup] Open the UI at http://{reachable_host}:{DEFAULT_APP_PORT}/")


@app.on_event("shutdown")
def on_shutdown() -> None:
    close_pool()


@app.get("/")
async def serve_index() -> FileResponse:
    return FileResponse("static/index.html")


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "db_pool_initialized": pool_initialized(),
        "db_target": get_settings(),
    }


@app.get("/api/search")
async def search_lectures(q: str = Query(..., min_length=1, max_length=200)) -> dict[str, Any]:
    """Search transcript segments."""
    sql = """
        SELECT
            l.LECTURE_ID,
            l.LECTURE_TITLE,
            l.MEDIA_URL,
            ts.START_TIME,
            ts.END_TIME,
            ts.TEXT_CONTENT
        FROM TRANSCRIPT_SEGMENT ts
        JOIN LECTURE l ON l.LECTURE_ID = ts.LECTURE_ID
        WHERE LOWER(ts.TEXT_CONTENT) LIKE '%' || LOWER(:query) || '%'
        ORDER BY l.LECTURE_ID, ts.START_TIME
    """

    try:
        if not pool_initialized():
            init_pool()
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql, {"query": q.strip()})
                rows = cursor.fetchall()

        results = [
            {
                "lecture_id": row[0],
                "lecture_title": row[1],
                "media_url": row[2],
                "start_time": float(row[3]),
                "end_time": float(row[4]),
                "text_content": row[5],
            }
            for row in rows
        ]
        return {"query": q, "count": len(results), "results": results}
    except oracledb.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error while searching: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected server error: {exc}") from exc


@app.get("/api/lectures")
async def list_lectures(limit: int = Query(50, ge=1, le=500)) -> dict[str, Any]:
    """List recently uploaded lectures."""
    sql = """
        SELECT lecture_id,
               course_id,
               lecture_title,
               media_url,
               upload_date,
               lecture_no
          FROM (
                SELECT LECTURE_ID AS lecture_id,
                       COURSE_ID AS course_id,
                       LECTURE_TITLE AS lecture_title,
                       MEDIA_URL AS media_url,
                       UPLOAD_DATE AS upload_date,
                       ROW_NUMBER() OVER (ORDER BY UPLOAD_DATE ASC, LECTURE_ID ASC) AS lecture_no
                  FROM LECTURE
               )
         ORDER BY upload_date DESC
         FETCH FIRST :limit ROWS ONLY
    """
    try:
        if not pool_initialized():
            init_pool()
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql, {"limit": limit})
                rows = cursor.fetchall()

        lectures = [
            {
                "lecture_id": int(row[0]),
                "course_id": int(row[1]),
                "lecture_title": row[2],
                "media_url": row[3],
                "upload_date": row[4].isoformat() if row[4] else None,
                "lecture_no": int(row[5]),
            }
            for row in rows
        ]
        return {"count": len(lectures), "lectures": lectures}
    except oracledb.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error while listing lectures: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected server error while listing lectures: {exc}") from exc


@app.delete("/api/lectures/{lecture_id}")
async def delete_lecture(lecture_id: int) -> dict[str, Any]:
    """Delete a lecture and related local media file."""
    select_sql = "SELECT MEDIA_URL FROM LECTURE WHERE LECTURE_ID = :lecture_id"
    delete_sql = "DELETE FROM LECTURE WHERE LECTURE_ID = :lecture_id"

    try:
        if not pool_initialized():
            init_pool()

        media_url: str | None = None
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(select_sql, {"lecture_id": lecture_id})
                row = cursor.fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail="Lecture not found.")
                media_url = row[0]

                cursor.execute(delete_sql, {"lecture_id": lecture_id})
            connection.commit()

        if media_url and isinstance(media_url, str) and media_url.startswith("/media/"):
            filename = media_url.removeprefix("/media/").strip()
            candidate = (MEDIA_DIR / filename).resolve()
            media_root = MEDIA_DIR.resolve()
            if str(candidate).startswith(str(media_root)) and candidate.exists():
                candidate.unlink(missing_ok=True)

        return {"status": "ok", "lecture_id": lecture_id}
    except HTTPException:
        raise
    except oracledb.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error while deleting lecture: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected server error while deleting lecture: {exc}") from exc


@app.get("/api/transcription-status/{lecture_id}")
async def transcription_status(lecture_id: int) -> dict[str, Any]:
    """Return transcription status for a lecture."""
    sql = """
        SELECT STATUS, ERROR_MESSAGE, SEGMENT_COUNT, UPDATED_AT
          FROM TRANSCRIPTION_JOB
         WHERE LECTURE_ID = :lecture_id
    """
    count_sql = "SELECT COUNT(*) FROM TRANSCRIPT_SEGMENT WHERE LECTURE_ID = :lecture_id"
    try:
        if not pool_initialized():
            init_pool()
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql, {"lecture_id": lecture_id})
                row = cursor.fetchone()
                if row:
                    status = row[0]
                    progress_map = {
                        "queued": 5,
                        "processing": 60,
                        "done": 100,
                        "failed": 100,
                    }
                    return {
                        "lecture_id": lecture_id,
                        "status": status,
                        "progress_pct": progress_map.get(str(status or "").lower(), 0),
                        "updated_at": row[3].isoformat() if row[3] else None,
                        "error": row[1],
                        "segment_count": int(row[2] or 0),
                    }
                cursor.execute(count_sql, {"lecture_id": lecture_id})
                count = int(cursor.fetchone()[0])

        status = "done" if count > 0 else "not_started"
        return {
            "lecture_id": lecture_id,
            "status": status,
            "progress_pct": 100 if status == "done" else 0,
            "updated_at": datetime.utcnow().isoformat(),
            "error": None,
            "segment_count": count,
        }
    except oracledb.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error while fetching status: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected server error while fetching status: {exc}") from exc


@app.post("/api/upload-lecture")
async def upload_lecture(
    background_tasks: BackgroundTasks,
    course_id: int = Form(..., gt=0),
    lecture_title: str = Form(..., min_length=3, max_length=255),
    video: UploadFile = File(...),
) -> dict[str, Any]:
    """Upload lecture video and queue transcription."""
    if not video.filename:
        raise HTTPException(status_code=400, detail="Missing video filename.")

    extension = Path(video.filename).suffix.lower()
    if extension not in ALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Only .mp4 uploads are allowed.")

    safe_filename = f"{uuid4().hex}{extension}"
    destination = MEDIA_DIR / safe_filename
    media_url = f"/media/{safe_filename}"

    content = await video.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    destination.write_bytes(content)

    insert_sql = """
        INSERT INTO LECTURE (COURSE_ID, LECTURE_TITLE, MEDIA_URL, UPLOAD_DATE)
        VALUES (:course_id, :lecture_title, :media_url, :upload_date)
        RETURNING LECTURE_ID INTO :lecture_id
    """

    try:
        if not pool_initialized():
            init_pool()
        with get_connection() as connection:
            with connection.cursor() as cursor:
                out_lecture_id = cursor.var(oracledb.NUMBER)
                cursor.execute(
                    insert_sql,
                    {
                        "course_id": course_id,
                        "lecture_title": lecture_title.strip(),
                        "media_url": media_url,
                        "upload_date": datetime.utcnow(),
                        "lecture_id": out_lecture_id,
                    },
                )
            connection.commit()

        lecture_id = int(out_lecture_id.getvalue()[0])
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    MERGE INTO TRANSCRIPTION_JOB tj
                    USING (SELECT :lecture_id AS LECTURE_ID FROM dual) src
                    ON (tj.LECTURE_ID = src.LECTURE_ID)
                    WHEN MATCHED THEN
                        UPDATE SET STATUS = :status, ERROR_MESSAGE = NULL, SEGMENT_COUNT = 0, UPDATED_AT = :updated_at
                    WHEN NOT MATCHED THEN
                        INSERT (LECTURE_ID, STATUS, ERROR_MESSAGE, SEGMENT_COUNT, UPDATED_AT)
                        VALUES (:lecture_id, :status, NULL, 0, :updated_at)
                    """,
                    {
                        "lecture_id": lecture_id,
                        "status": "queued",
                        "updated_at": datetime.utcnow(),
                    },
                )
            connection.commit()
        background_tasks.add_task(
            _transcribe_and_store_segments,
            lecture_id,
            str(destination),
            DEFAULT_WHISPER_MODEL,
        )
        return {
            "status": "ok",
            "lecture_id": lecture_id,
            "lecture_title": lecture_title.strip(),
            "media_url": media_url,
            "transcription_status": "started",
        }
    except oracledb.Error as exc:
        if destination.exists():
            destination.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Database error while uploading lecture: {exc}") from exc
    except Exception as exc:
        if destination.exists():
            destination.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Unexpected server error while uploading lecture: {exc}") from exc
    finally:
        await video.close()


@app.post("/api/log-view")
async def log_view(payload: ViewLogPayload) -> dict[str, str]:
    """Insert or update view progress."""
    update_sql = """
        UPDATE VIEW_HISTORY
           SET VIEW_DATE = :view_date,
               COMPLETION_PCT = :completion_pct
         WHERE STUDENT_ID = :student_id
           AND LECTURE_ID = :lecture_id
    """
    insert_sql = """
        INSERT INTO VIEW_HISTORY (STUDENT_ID, LECTURE_ID, VIEW_DATE, COMPLETION_PCT)
        VALUES (:student_id, :lecture_id, :view_date, :completion_pct)
    """

    bind_data = {
        "student_id": payload.student_id,
        "lecture_id": payload.lecture_id,
        "view_date": datetime.utcnow(),
        "completion_pct": payload.completion_pct,
    }

    try:
        if not pool_initialized():
            init_pool()
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(update_sql, bind_data)
                if cursor.rowcount == 0:
                    cursor.execute(insert_sql, bind_data)
            connection.commit()

        return {"status": "ok"}
    except oracledb.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error while logging view: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected server error: {exc}") from exc


app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/media", StaticFiles(directory="media"), name="media")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=DEFAULT_APP_HOST,
        port=DEFAULT_APP_PORT,
        reload=os.getenv("APP_ENV", "development").lower() == "development",
    )
