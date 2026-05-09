-- Sample queries for Lecture-Seek (Oracle)
-- These queries are designed for:
-- - transcript search
-- - analytics (popular lectures, completion stats)
-- - progress reports (per student)

-- =============================================================================
-- 1) Transcript search (similar to application behavior)
-- =============================================================================

-- Search for a keyword within transcript segments (case-insensitive).
-- Bind example: :q = 'key'
SELECT
    l.LECTURE_ID,
    l.COURSE_ID,
    l.LECTURE_TITLE,
    ts.START_TIME,
    ts.END_TIME,
    DBMS_LOB.SUBSTR(ts.TEXT_CONTENT, 200, 1) AS SNIPPET
FROM TRANSCRIPT_SEGMENT ts
JOIN LECTURE l
  ON l.LECTURE_ID = ts.LECTURE_ID
WHERE LOWER(ts.TEXT_CONTENT) LIKE '%' || LOWER(:q) || '%'
ORDER BY l.LECTURE_ID, ts.START_TIME
FETCH FIRST 50 ROWS ONLY;

-- Search restricted to a single lecture.
-- Bind: :lecture_id = 1, :q = 'normal'
SELECT
    ts.SEGMENT_ID,
    ts.START_TIME,
    ts.END_TIME,
    DBMS_LOB.SUBSTR(ts.TEXT_CONTENT, 300, 1) AS SNIPPET
FROM TRANSCRIPT_SEGMENT ts
WHERE ts.LECTURE_ID = :lecture_id
  AND LOWER(ts.TEXT_CONTENT) LIKE '%' || LOWER(:q) || '%'
ORDER BY ts.START_TIME;

-- =============================================================================
-- 2) Operational / monitoring queries
-- =============================================================================

-- Show transcription status for all lectures.
SELECT
    l.LECTURE_ID,
    l.LECTURE_TITLE,
    NVL(tj.STATUS, 'not_started') AS STATUS,
    tj.SEGMENT_COUNT,
    tj.UPDATED_AT,
    tj.ERROR_MESSAGE
FROM LECTURE l
LEFT JOIN TRANSCRIPTION_JOB tj
  ON tj.LECTURE_ID = l.LECTURE_ID
ORDER BY l.UPLOAD_DATE DESC;

-- Count segments per lecture (ground truth from TRANSCRIPT_SEGMENT).
SELECT
    l.LECTURE_ID,
    l.LECTURE_TITLE,
    COUNT(*) AS SEGMENT_COUNT
FROM LECTURE l
JOIN TRANSCRIPT_SEGMENT ts
  ON ts.LECTURE_ID = l.LECTURE_ID
GROUP BY l.LECTURE_ID, l.LECTURE_TITLE
ORDER BY SEGMENT_COUNT DESC;

-- =============================================================================
-- 3) Analytics (popular lectures, engagement, completion)
-- =============================================================================

-- Most-viewed lectures (by number of distinct students with a view_history row).
SELECT
    l.LECTURE_ID,
    l.COURSE_ID,
    l.LECTURE_TITLE,
    COUNT(vh.STUDENT_ID) AS UNIQUE_VIEWERS,
    ROUND(AVG(vh.COMPLETION_PCT), 2) AS AVG_COMPLETION_PCT
FROM LECTURE l
LEFT JOIN VIEW_HISTORY vh
  ON vh.LECTURE_ID = l.LECTURE_ID
GROUP BY l.LECTURE_ID, l.COURSE_ID, l.LECTURE_TITLE
ORDER BY UNIQUE_VIEWERS DESC, AVG_COMPLETION_PCT DESC;

-- Course-level engagement summary.
SELECT
    l.COURSE_ID,
    COUNT(DISTINCT l.LECTURE_ID) AS LECTURE_COUNT,
    COUNT(vh.STUDENT_ID) AS VIEW_ROWS,
    COUNT(DISTINCT vh.STUDENT_ID) AS UNIQUE_STUDENTS,
    ROUND(AVG(vh.COMPLETION_PCT), 2) AS AVG_COMPLETION_PCT
FROM LECTURE l
LEFT JOIN VIEW_HISTORY vh
  ON vh.LECTURE_ID = l.LECTURE_ID
GROUP BY l.COURSE_ID
ORDER BY l.COURSE_ID;

-- Students at risk (low completion across watched lectures).
-- Tune threshold as needed (here: < 40% average completion).
SELECT
    vh.STUDENT_ID,
    COUNT(*) AS LECTURES_TOUCHED,
    ROUND(AVG(vh.COMPLETION_PCT), 2) AS AVG_COMPLETION_PCT
FROM VIEW_HISTORY vh
GROUP BY vh.STUDENT_ID
HAVING AVG(vh.COMPLETION_PCT) < 40
ORDER BY AVG_COMPLETION_PCT ASC;

-- =============================================================================
-- 4) Progress reports (per student)
-- =============================================================================

-- Student progress report across all lectures (latest snapshot per lecture).
-- Bind: :student_id = 1
SELECT
    vh.STUDENT_ID,
    l.COURSE_ID,
    l.LECTURE_ID,
    l.LECTURE_TITLE,
    vh.COMPLETION_PCT,
    vh.VIEW_DATE
FROM VIEW_HISTORY vh
JOIN LECTURE l
  ON l.LECTURE_ID = vh.LECTURE_ID
WHERE vh.STUDENT_ID = :student_id
ORDER BY l.COURSE_ID, l.LECTURE_ID;

-- Completion distribution for a course (bucketed).
-- Bind: :course_id = 101
SELECT
    CASE
      WHEN vh.COMPLETION_PCT >= 90 THEN '90-100'
      WHEN vh.COMPLETION_PCT >= 70 THEN '70-89'
      WHEN vh.COMPLETION_PCT >= 40 THEN '40-69'
      ELSE '0-39'
    END AS COMPLETION_BUCKET,
    COUNT(*) AS COUNT_ROWS
FROM VIEW_HISTORY vh
JOIN LECTURE l
  ON l.LECTURE_ID = vh.LECTURE_ID
WHERE l.COURSE_ID = :course_id
GROUP BY
    CASE
      WHEN vh.COMPLETION_PCT >= 90 THEN '90-100'
      WHEN vh.COMPLETION_PCT >= 70 THEN '70-89'
      WHEN vh.COMPLETION_PCT >= 40 THEN '40-69'
      ELSE '0-39'
    END
ORDER BY COMPLETION_BUCKET;

