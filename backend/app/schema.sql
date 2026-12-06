-- ReadSmart database schema (SQLite).
-- Based on the Week 3 draft in database/schema_draft.sql.
-- Every statement uses IF NOT EXISTS, so running it again is safe.

-- A reader profile. Everything a reader adds or answers belongs to them.
-- Only a display name is stored: no passwords, emails, or other personal data.
-- grade (4 to 8) sets how long the reader's sections are.
CREATE TABLE IF NOT EXISTS users (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE COLLATE NOCASE,  -- "Maya" and "maya" count as the same name
    grade      INTEGER NOT NULL DEFAULT 6 CHECK (grade BETWEEN 4 AND 8),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Reading material supplied by a reader (pasted text or an uploaded file).
-- user_id is added by db.py for databases created before reader profiles existed.
CREATE TABLE IF NOT EXISTS documents (
    id                INTEGER PRIMARY KEY,
    user_id           INTEGER REFERENCES users(id) ON DELETE CASCADE,
    title             TEXT NOT NULL,
    source_type       TEXT NOT NULL CHECK (source_type IN ('text', 'pdf', 'docx', 'txt')),
    original_filename TEXT,                -- NULL for pasted text
    extracted_text    TEXT NOT NULL,
    word_count        INTEGER NOT NULL,
    created_at        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Smaller pieces of a document that the student reads one at a time.
-- A document is split separately for each grade it is read at, because
-- higher grades get longer sections.
CREATE TABLE IF NOT EXISTS sections (
    id             INTEGER PRIMARY KEY,
    document_id    INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    grade          INTEGER NOT NULL CHECK (grade BETWEEN 4 AND 8),
    section_number INTEGER NOT NULL,       -- 1, 2, 3 ... order within the document
    section_text   TEXT NOT NULL,
    word_count     INTEGER NOT NULL,
    UNIQUE (document_id, grade, section_number)
);

-- One student's attempt to work through a document, at one grade's section size.
CREATE TABLE IF NOT EXISTS reading_sessions (
    id                     INTEGER PRIMARY KEY,
    document_id            INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    grade                  INTEGER NOT NULL DEFAULT 6 CHECK (grade BETWEEN 4 AND 8),
    current_section_number INTEGER NOT NULL DEFAULT 1,
    status                 TEXT NOT NULL DEFAULT 'in_progress'
                           CHECK (status IN ('in_progress', 'completed')),
    started_at             TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at             TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at           TEXT
);

-- What the student typed or said after reading a section.
CREATE TABLE IF NOT EXISTS responses (
    id            INTEGER PRIMARY KEY,
    session_id    INTEGER NOT NULL REFERENCES reading_sessions(id) ON DELETE CASCADE,
    section_id    INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    response_text TEXT NOT NULL,           -- typed text, or the speech-to-text transcript
    input_type    TEXT NOT NULL CHECK (input_type IN ('typed', 'spoken')),
    submitted_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- The AI evaluation returned for one response.
-- There is no score or pass/fail column on purpose (requirement FR-AI-6).
-- List fields are stored as JSON text.
CREATE TABLE IF NOT EXISTS feedback (
    id             INTEGER PRIMARY KEY,
    response_id    INTEGER NOT NULL UNIQUE REFERENCES responses(id) ON DELETE CASCADE,
    praise         TEXT NOT NULL,
    understood     TEXT NOT NULL,          -- JSON list of ideas the student got
    corrections    TEXT NOT NULL,          -- JSON list of {student_said, correct_idea}
    missed_details TEXT NOT NULL,          -- JSON list of important ideas left out
    next_step      TEXT NOT NULL,
    ready_for_next INTEGER NOT NULL,       -- 1/0: only decides which button is highlighted
    evaluator      TEXT NOT NULL,          -- e.g. 'openai:gpt-4.1-mini' or 'demo'
    created_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_sessions_document ON reading_sessions(document_id);
CREATE INDEX IF NOT EXISTS idx_responses_session ON responses(session_id, section_id);
CREATE INDEX IF NOT EXISTS idx_responses_section ON responses(section_id);
