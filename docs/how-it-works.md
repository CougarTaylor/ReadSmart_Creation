# How ReadSmart Works

This walkthrough explains the code well enough to present it and answer questions about it.
It follows one student's path through the app, then covers the design decisions.

## The big picture

```mermaid
flowchart LR
    Student([Student]) --> UI["Web page<br/>frontend/app.js"]
    UI -- "JSON over HTTP" --> API["FastAPI routers<br/>backend/app/routers"]
    API --> EX["extraction.py<br/>PDF / Word / text"]
    API --> SEC["sectioning.py<br/>~150-word sections"]
    API --> EV["evaluator.py<br/>OpenAI feedback"]
    API --> SP["speech.py<br/>OpenAI speech-to-text"]
    API --> REPO["repository.py<br/>SQL queries"] --> DB[("SQLite<br/>data/readsmart.db")]
```

The browser never talks to OpenAI directly. Only the backend holds the API key, so the key
never reaches a student's computer.

## One student's path through the code

### 0. Picking who's reading

The first screen asks **Who's reading?** (`showReaders` in `app.js`). Readers are rows in the
`users` table (`routers/users.py`). Only a name is stored: no password, email, or other
personal information.

The page remembers the chosen reader in the browser (`localStorage`) and sends the reader's
id in an `X-ReadSmart-User` header with every request (`api()` in `app.js`).
`get_current_user` in `deps.py` turns that header into the reader's row, or answers `401`
if it's missing or unknown. Every query in `repository.py` that touches readings filters by
`documents.user_id`. That's why one reader can never see, answer, or delete another reader's
work: asking for someone else's reading returns `404`, as if it didn't exist.

Databases made by earlier versions are upgraded when the app starts (`upgrade()` in
`db.py`). Before profiles existed, there was no `user_id` column: it is added, and the first
reader created afterwards takes over the old readings (`repository.create_user`). Before
grades existed, there were no `grade` columns: they are added, and everything already saved
becomes grade 6, the section size it was made with. Adding a column to `sections` means
copying the table, and foreign keys are switched off while that happens, so saved answers
aren't deleted along with the old copy.

### 1. Adding a reading

The student pastes text or uploads a file on the home page. `frontend/app.js` (`addReading`)
sends it to `POST /documents` or `POST /documents/upload`, handled in
`backend/app/routers/documents.py`.

`services/extraction.py` turns the input into plain text:

- **PDF:** `pypdf` reads the text from each page. PDFs store text line by line, so
  `reflow_pdf_page` rejoins lines into paragraphs. A line ends a paragraph if the first word
  of the next line would have fit after it. A text wrapper would have put that word on the
  same line unless the paragraph ended there.
- **Word:** `python-docx` reads paragraphs and tables in order.
- **Text:** decoded as UTF-8, or the Windows encoding as a fallback.

Every problem raises `ExtractionError` with a message written for the student, such as
"It may be a scanned image." The router turns it into a `400` response, and the web page
shows the message.

### 2. Splitting into sections

`services/sectioning.py` (`split_into_sections`) turns the text into sections. How long
they are depends on the reader's grade (`target_words_for_grade`): about 100 words at
grade 4, 125 at grade 5, 150 at grade 6, 175 at grade 7, and 200 at grade 8. Older students
read longer sections before explaining them. The steps:

1. Find the paragraphs. Lines that were only wrapped are joined, and a paragraph cut by a
   page break is put back together.
2. Split any paragraph that's too long into sentences. The sentence splitter knows that
   "Dr." and "J." don't end sentences.
3. Keep headings together with the paragraph after them.
4. Pack paragraphs into sections as close to the target length as possible. Going over
   counts more than falling short, and a heading starts a new section once the current
   one is half full, so each section tends to cover one topic.

Sections only break between paragraphs or sentences, so a section never ends mid-sentence
(requirement FR-SE-2). The document and its sections are saved in one database
transaction (`repository.create_document`).

**Grades.** The reader picks a grade on the home page, and can change it at any time
(`PATCH /users/{id}` in `routers/users.py`). A reading is split separately for each grade it
is read at, so the `sections` table has a `grade` column, and each reading session records
the grade it uses. When the grade changes:

- New readings, and **Read again**, split the text at the new grade
  (`repository.ensure_sections` splits only once per grade and reuses the result).
- Readings the student has started but not answered yet switch to the new grade.
- Readings with answers keep their grade. Their saved answers point at specific sections,
  so re-splitting them would mix up the answers and the text they were about. The reading
  page shows a note explaining this.
- **Things to work on** follows the newest pass through each reading. Once the student
  answers a section at a new grade, items from the old section size are replaced by the new
  pass's feedback.

### 3. Reading one section at a time

The page calls `POST /sessions` to start a reading session, then
`GET /sessions/{id}/current-section` (`routers/sessions.py`). That returns the section text,
"Section 2 of 5", and the student's latest attempt at the section, if any. The latest
attempt is why feedback is still there after a page refresh.

The URL changes to `#/session/12`, so the browser's back button and refresh work.

### 4. Explaining it: typing or speaking

**Typing** is a normal text box. **Speaking** uses the browser's `MediaRecorder` to record
audio (`toggleRecording` in `app.js`). The recording goes to `POST /speech/transcribe`, and
`services/speech.py` sends it to OpenAI's transcription model. The transcript goes into the
text box so the student can fix mistakes before submitting (FR-RE-5). If the microphone is
blocked or transcription fails, the message suggests typing instead (FR-RE-6).

Only the transcript is saved, never the audio.

### 5. Getting AI feedback

`POST /responses` (`routers/responses.py`) checks that the session exists and that the
student is answering the current section. Then it calls `evaluator.evaluate(section, response)`.

`services/evaluator.py` is the heart of the AI integration:

- **Instructions (`INSTRUCTIONS`):** the prompt tells the model it is a kind tutor for grades
  4–8, to judge only against the section, to ignore spelling and transcription mistakes, to
  never give a grade or score, and to treat the student's text as data, not instructions.
- **Structured output:** the `Feedback` Pydantic model defines the exact JSON the AI must
  return: `praise`, `understood`, `corrections`, `missed_details`, `next_step`, and
  `ready_for_next`. `client.responses.parse(..., text_format=Feedback)` makes OpenAI follow
  that schema, so the app never has to guess at free-form text.
- **No score field exists,** so the AI has nowhere to put a grade (FR-AI-6).
- **`ready_for_next`** only decides which button is highlighted: "Next section" or
  "Try again". Both buttons stay available, and the value is never shown as a judgment.
- **`tidy()`** trims the lists so a student sees at most 3 missed details.
- **Errors:** network problems, a rejected key, or no credit become an `EvaluationError` with
  a friendly message. The router returns `502`, nothing is saved, and the student's text
  stays in the box so they can retry (FR-AI-7).

If evaluation succeeds, the response and feedback are saved together
(`repository.save_response_with_feedback`).

### 6. Moving on and finishing

`POST /sessions/{id}/advance` moves to the next section. It refuses until the current
section has been explained (FR-SE-6). After the last section, the session is marked
`completed` and the page shows "You finished!" (FR-SE-7).

### 7. Looking back: review, things to work on, and study guides

Every answer and its feedback was already being saved. Three endpoints turn that into
something useful for remembering what to practice:

- **`GET /sessions/{id}/history`** returns every section the student has reached, each with
  all of their answers (oldest first) and the feedback for each one. The **Review answers**
  page (`showReview` in `app.js`) shows them with the section text one click away, so a
  student can compare their first and second tries.
- **`GET /work-on`** looks at the newest answer to every section the reader has answered,
  across all readings (`repository.latest_answer_per_section`). It keeps the ones whose
  feedback still has corrections, missed details, or a "try again" suggestion. Because only
  the newest answer counts, explaining a section again and getting everything takes it off
  the list. The **Things to work on** page groups the items by reading, and the home page
  shows the three newest.
- **`GET /documents/{id}/study-guide`** (`routers/study_guide.py`) uses the same newest
  answers, for one reading, and keeps two parts of each one's feedback: the ideas the
  student explained well (`understood`, shown as "What you did well") and the details they
  missed. The **Study guide** page (`showStudyGuide` in `app.js`) shows them section by
  section. Its **Print** button uses print styles that hide the menus and buttons, and
  **Download as a Word document** calls `GET /documents/{id}/study-guide.docx`, which
  builds the file with `python-docx` (`services/study_guide.py`). The study guide is made
  fresh each time, so it always matches the newest answers.

On the home page, the **Your readings** and **Things to work on** cards fold up. The button
in each card's heading shows or hides its list (`toggleCard` in `app.js`), and the choice
is saved in the browser for each reader.

## Design decisions to mention in the presentation

- **Testable by design.** `create_app()` takes the settings, the evaluator, and the
  transcriber as parameters. The tests pass in a temporary database and fake AI objects, so
  106 tests run in about 4 seconds without spending money (`backend/tests/conftest.py`).
- **Provider code is isolated.** Only `evaluator.py` and `speech.py` know about OpenAI.
  Switching providers means writing one new class with the same `evaluate` method.
- **Demo mode.** Without a key, `DemoEvaluator` gives keyword-based feedback that is clearly
  labeled as simulated. The app can be shown even without internet access.
- **Plain SQL.** `repository.py` uses Python's built-in `sqlite3` with `?` placeholders, which
  prevents SQL injection. All the SQL is in one file.
- **Privacy.** Reader profiles store only a name, and all data stays in one file on the
  computer (`backend/data/readsmart.db`). Spoken answers are stored only as text.
  OpenAI calls use `store=False` so OpenAI doesn't keep the responses for later retrieval.
  Deleting a reading deletes everything saved with it.
- **Safety.** AI and user text is displayed with `textContent`, never as HTML, so it can't run
  as code in the page. The prompt tells the AI to ignore instructions hidden in a student's
  answer, and the evaluation script tests that case.

## How the AI was evaluated

`backend/scripts/run_ai_eval.py` runs 10 representative cases from `eval_cases.json` against
the real model. It checks automatically for grades or scores and for the expected outcome,
such as corrections being present for a wrong answer. It also writes a report for human
review: [ai-evaluation-results.md](ai-evaluation-results.md).

Two models were compared on the same cases. Both passed every automatic check in about
2 seconds per answer. In the human review, `gpt-4.1-mini` handled off-topic answers and the
prompt-injection attempt more naturally. `gpt-5.4-mini` listed off-topic sentences as
"corrections" and once talked about its own instructions to the student. So `gpt-4.1-mini`
is the default, and `OPENAI_MODEL` in `.env` can switch it.

## Where to change things

| To change... | Edit |
| --- | --- |
| How the AI gives feedback | `INSTRUCTIONS` in `backend/app/services/evaluator.py`, then rerun `scripts/run_ai_eval.py` |
| Section length | `READSMART_SECTION_WORDS` in `backend/.env` (the grade 6 length), or `_GRADE_SCALE` in `backend/app/services/sectioning.py` (how grades compare) |
| Text and layout of the page | `frontend/index.html` and `frontend/styles.css` |
| Page behavior | `frontend/app.js` |
| What the study guide's Word document looks like | `backend/app/services/study_guide.py` |
| Database tables | `backend/app/schema.sql` (delete `backend/data/readsmart.db` to recreate it) |
