# ReadSmart: An AI-Powered Reading Comprehension Tutor

CSE 499 Senior Project by Cougar Taylor.

ReadSmart helps students in grades 4–8 practice active reading. A student adds a reading
(pasted text, a PDF, or a Word file), reads it one short section at a time, and explains
each section in their own words by typing or speaking. AI compares the explanation with
the section and gives encouraging feedback in four parts: what they did well, what to fix,
details they missed, and a next step. It never shows a grade or score.

Each student picks their name on a **Who's reading?** screen, so several students can share
one computer. ReadSmart saves each reader's progress, every answer, and every piece of
feedback on the computer. Students can review their answers for any reading, and the
**Things to work on** page collects the ideas their feedback said to practice. A
**Study guide** for any reading puts together the "What you did well" and "Details you
missed" points from the student's newest answer to each section, ready to print or to
download as a Word document. The **Your readings** and **Things to work on** cards on the
home page fold up, and ReadSmart remembers each reader's choice.

Each reader also has a **grade** (4 to 8), which they can change at any time from the home
page. The grade sets the section length: about 100 words at grade 4, 125 at grade 5, 150 at
grade 6, 175 at grade 7, and 200 at grade 8. New readings, readings with no answers yet, and
**Read again** use the current grade. Readings the student has already answered keep their
sections, so saved answers still match the text they were about.

## Quick start

You need **Python 3.10 or newer**. Run these commands from the `backend/` folder.

**1. Install (one time)**

```bash
cd backend
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements-dev.txt
```

**2. Add your OpenAI API key (one time)**

Copy `backend/.env.example` to `backend/.env`, then put your key after `OPENAI_API_KEY=`:

```
OPENAI_API_KEY=sk-proj-...
```

`backend/.env` is listed in `.gitignore`, so the key stays on your computer. Never put the
key in code, in a commit, or in a chat. Without a key, ReadSmart runs in **demo mode**:
the feedback is simulated (and labeled that way), and recording is turned off.

**3. Run**

```bash
uvicorn app.main:app --reload
```

Open **http://127.0.0.1:8000** in Chrome or Edge. The interactive API documentation is at
http://127.0.0.1:8000/docs.

**4. Try it**

Add a reader on the **Who's reading?** screen, then use the sample files in
[`samples/`](samples/): `honeybees.pdf`, `water-cycle.docx`, and `volcanoes.txt`. Two files are
broken on purpose to show the error messages: `error-scanned-page.pdf` and
`error-not-really-a.pdf`.

Readings saved before reader profiles were added aren't lost: the first reader you add
takes them over.

## Running the tests

```bash
cd backend
pytest
```

All 106 tests use a temporary database and fake AI, so they are free and work offline.

To check the **real AI** on 10 representative student answers (strong, partial, wrong,
off-topic, copied, "idk", a messy speech transcript, a prompt-injection attempt, and more):

```bash
python scripts/run_ai_eval.py --report ../docs/ai-evaluation-results.md
```

Each run costs well under one cent. The latest results are in
[docs/ai-evaluation-results.md](docs/ai-evaluation-results.md).

## Project structure

```
backend/
  app/
    main.py              Creates the FastAPI app, picks real AI or demo mode, serves the web page
    config.py            Settings from backend/.env
    db.py, schema.sql    SQLite database file and tables
    repository.py        Every SQL query in one place
    schemas.py           JSON shapes for requests and responses
    routers/             API endpoints: users, documents, sessions, responses, review, study_guide, speech
    services/
      extraction.py      Text from pasted text, PDF, Word, and .txt files
      sectioning.py      Splits text into ~150-word sections, never mid-sentence
      evaluator.py       AI feedback (OpenAI) and demo feedback
      speech.py          Speech-to-text (OpenAI)
      study_guide.py     Builds the study guide's Word document
  tests/                 pytest tests
  scripts/               Sample-file generator and the live AI evaluation
frontend/                The web interface: index.html, styles.css, app.js
samples/                 Sample readings for demos and testing
docs/                    Week 3 design, how it works, requirements, limitations, AI results
database/                Week 3 schema draft
```

## API endpoints

Endpoints marked with \* belong to one reader. The web page sends the reader's id in an
`X-ReadSmart-User` header with every request. In the `/docs` page, fill in that header to
try them.

| Method and path | What it does |
| --- | --- |
| `GET /health` | Whether the server is running and AI and speech are ready |
| `GET /users` | Reader profiles on this computer, with each one's grade |
| `POST /users` | Add a reader (JSON: `name`, `grade`) |
| `PATCH /users/{id}` | Change a reader's grade (JSON: `grade`, 4 to 8) |
| `DELETE /users/{id}` | Remove a reader and everything saved for them |
| `POST /documents` \* | Add pasted text (JSON: `text`, optional `title`) |
| `POST /documents/upload` \* | Upload a `.pdf`, `.docx`, or `.txt` file (form field `file`, optional `title`) |
| `GET /documents` \* | List readings |
| `GET /documents/{id}` \* | One reading |
| `GET /documents/{id}/sections` \* | The reading's sections at the reader's grade (or `?grade=4` to `8`) |
| `DELETE /documents/{id}` \* | Delete a reading and everything saved with it |
| `POST /sessions` \* | Start reading a document (JSON: `document_id`) |
| `GET /sessions` \* | The reader's sessions, most recent first |
| `GET /sessions/{id}/current-section` \* | The section to read now, plus the latest attempt and its feedback |
| `POST /sessions/{id}/advance` \* | Go to the next section (only after explaining this one) |
| `GET /sessions/{id}/progress` \* | Sections completed out of the total |
| `GET /sessions/{id}/history` \* | Every section reached, with all answers and their feedback |
| `POST /responses` \* | Submit an explanation. AI evaluates it and both are saved |
| `GET /work-on` \* | The newest feedback for each section that still has something to practice |
| `GET /documents/{id}/study-guide` \* | A study guide for one reading: the "What you did well" and "Details you missed" points from the newest answer to each section |
| `GET /documents/{id}/study-guide.docx` \* | The same study guide as a Word document to download |
| `POST /evaluate` | Evaluate any section and response without saving (for testing prompts) |
| `POST /speech/transcribe` | Turn a recording (form field `audio`) into text |

## Settings

All settings go in `backend/.env`. Only the key is required.

| Setting | Default | Meaning |
| --- | --- | --- |
| `OPENAI_API_KEY` | (none) | Your OpenAI API key. Without it, ReadSmart runs in demo mode |
| `OPENAI_MODEL` | `gpt-4.1-mini` | Model used for feedback |
| `OPENAI_TRANSCRIBE_MODEL` | `gpt-4o-mini-transcribe` | Model used for speech-to-text |
| `READSMART_AI_MODE` | `openai` if a key is set, else `demo` | Set to `demo` to use simulated feedback even with a key |
| `READSMART_SECTION_WORDS` | `150` | Target words per section at grade 6. Other grades scale from it: grade 4 gets 2/3 as many words, grade 8 gets 4/3 |
| `READSMART_MAX_UPLOAD_MB` | `10` | Largest file a user can upload |
| `READSMART_DB_PATH` | `data/readsmart.db` | Database file, relative to `backend/` |

## Cost

Using gpt-4.1-mini, one piece of feedback costs a small fraction of a cent, and speech-to-text
costs well under a cent per minute. Normal development and testing should cost a few dollars
for the whole semester. Set a monthly budget on platform.openai.com as a safety net. OpenAI
changes prices from time to time, so check its pricing page for current rates.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Yellow "Demo mode" banner | `OPENAI_API_KEY` isn't set. Check `backend/.env`, then restart the server |
| "The OpenAI API key was rejected" | The key is wrong or was deleted. Create a new one and update `backend/.env` |
| "Out of credit or hit its spending limit" | Add credit or raise the budget on platform.openai.com |
| Record button is missing or the microphone is blocked | Use Chrome or Edge, open the app at `127.0.0.1` or `localhost` (browsers only allow microphones there or on https), and allow microphone access |
| "We couldn't find any text in this PDF" | The PDF is a scanned image. Copy and paste the text instead |
| `ModuleNotFoundError` | Activate the virtual environment and run commands from `backend/` |
| My readings are missing | Check the name at the top right. Each reader only sees their own readings. Click **Switch reader** to pick your name |

## More documentation

- [How ReadSmart works](docs/how-it-works.md): a walkthrough of the code, for explaining the project
- [Final Requirements Specification](docs/ReadSmart_Final_Requirements_Specification.docx) (Word): the CSE 499 requirements document
- [Requirements traceability](docs/requirements-traceability.md): each functional requirement, where it is implemented, and how it is tested
- [Known limitations](docs/known-limitations.md): what ReadSmart can't do yet, and stretch goals
- [AI evaluation results](docs/ai-evaluation-results.md)
- [Week 3 design](docs/week3/README.md): architecture, database model, and API plan
