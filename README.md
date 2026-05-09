# Lecture-Seek

Lecture-Seek lets users upload lecture videos, transcribe audio with Whisper, store transcript segments in Oracle, and search by keyword with timestamp jump.

## Stack

- Backend: FastAPI
- Frontend: Vanilla JS + Tailwind CDN
- Database: Oracle (`python-oracledb`)
- Transcription: `openai-whisper` + `imageio-ffmpeg`

## Project Layout

- `app/main.py`: API routes and background transcription
- `app/database.py`: Oracle pool and DB helpers
- `static/index.html`: UI
- `static/app.js`: upload, search, status polling, delete
- `scripts/create_schema.sql`: schema + indexes
- `scripts/sample_data.sql`: sample records
- `scripts/sample_queries.sql`: reporting/search queries
- `docs/normalization.md`: normalization notes

## Requirements

- Python 3.10+
- Oracle DB (XE/21c works)

## Setup

1) Create schema

```bash
sqlplus your_user/your_password@localhost:1521/XEPDB1 @scripts/create_schema.sql
```

2) Configure env

- Copy `.env.example` to `.env`
- Set `ORACLE_USER`, `ORACLE_PASSWORD`, `ORACLE_HOST`, `ORACLE_PORT`
- Set either `ORACLE_SERVICE_NAME` or `ORACLE_SID`

3) Install deps

```bash
python -m pip install -r requirements.txt
```

4) Optional sample data

```bash
sqlplus your_user/your_password@localhost:1521/XEPDB1 @scripts/sample_data.sql
```

## Run

```bash
python -m app.main
```

Open: `http://127.0.0.1:8000/`

## API Endpoints

- `GET /`
- `GET /api/health`
- `GET /api/lectures`
- `POST /api/upload-lecture`
- `DELETE /api/lectures/{lecture_id}`
- `GET /api/search`
- `GET /api/transcription-status/{lecture_id}`
- `POST /api/log-view`


