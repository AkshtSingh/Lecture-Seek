# Normalization Notes for Lecture-Seek

Schema reference: `scripts/create_schema.sql`.

## Relations

- `LECTURE(LECTURE_ID, COURSE_ID, LECTURE_TITLE, MEDIA_URL, UPLOAD_DATE)`
- `TRANSCRIPT_SEGMENT(SEGMENT_ID, LECTURE_ID, START_TIME, END_TIME, TEXT_CONTENT)`
- `TRANSCRIPTION_JOB(LECTURE_ID, STATUS, ERROR_MESSAGE, SEGMENT_COUNT, UPDATED_AT)`
- `VIEW_HISTORY(STUDENT_ID, LECTURE_ID, VIEW_DATE, COMPLETION_PCT)`

## Functional Dependencies

1. `LECTURE_ID -> COURSE_ID, LECTURE_TITLE, MEDIA_URL, UPLOAD_DATE`
2. `SEGMENT_ID -> LECTURE_ID, START_TIME, END_TIME, TEXT_CONTENT`
3. `LECTURE_ID -> STATUS, ERROR_MESSAGE, SEGMENT_COUNT, UPDATED_AT`
4. `(STUDENT_ID, LECTURE_ID) -> VIEW_DATE, COMPLETION_PCT`

## Normal Form Analysis

## 1NF

All attributes are atomic in usage; no repeating groups.

## 2NF

- `LECTURE`, `TRANSCRIPT_SEGMENT`, and `TRANSCRIPTION_JOB` have single-column keys.
- `VIEW_HISTORY` uses `(STUDENT_ID, LECTURE_ID)` and non-key columns depend on the full key.

## 3NF / BCNF

- Non-key attributes depend on candidate keys.
- No transitive dependencies are introduced.
- Under these assumptions, tables satisfy BCNF.

## Constraints Supporting Integrity

- Foreign keys link all dependent records to `LECTURE`.
- Cascade deletes prevent orphan transcript/status/history rows.
- Check constraints ensure:
  - `END_TIME >= START_TIME`
  - `START_TIME >= 0`
  - `COMPLETION_PCT` in `[0, 100]`

## Index Rationale

- `(LECTURE_ID, START_TIME)` speeds ordered segment retrieval per lecture.
- `LECTURE(COURSE_ID)` speeds course-wise listing and reporting.
- `VIEW_HISTORY(LECTURE_ID)` supports lecture-level engagement analytics.
