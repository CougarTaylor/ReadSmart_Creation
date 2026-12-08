# Requirements Traceability

This table maps each functional requirement to the code that implements it and the test
that verifies it. Test names are in `backend/tests/`. "Manual" means a browser check, listed
at the end. The requirements match the
[Final Requirements Specification](ReadSmart_Final_Requirements_Specification.docx): 31
must-have requirements (sections 1 to 5, the same IDs as the initial requirements) and 6
stretch requirements (FR-PR-4 to FR-PR-7, FR-UI-1, FR-UI-2). FR-SE-8 (grade-based section
size), FR-PR-8 (study guide), and FR-UI-3 (folding home page cards) were added after the
specification and are marked below.

Status: all 40 functional requirements are implemented. 106 automated tests pass, and the AI
and speech features were also verified live with the OpenAI API.

## 1. Reading material input

| ID | Requirement | Implemented in | Verified by |
| --- | --- | --- | --- |
| FR-IN-1 | Enter reading material by pasting or typing text | `routers/documents.py` `create_from_text`, `extraction.extract_from_text` | `test_paste_text_creates_a_document_with_sections`, `test_pasted_text_is_cleaned_but_words_are_kept` |
| FR-IN-2 | Upload a PDF and extract its text | `extraction._read_pdf`, `reflow_pdf_page` | `test_upload_pdf`, `test_pdf_text_is_extracted_and_rejoined_into_paragraphs`, `test_multi_page_pdf_includes_every_page` |
| FR-IN-3 | Upload a Word (.docx) file and extract its text | `extraction._read_docx` | `test_upload_word_document_with_a_title`, `test_word_document_paragraphs_and_tables_are_extracted` |
| FR-IN-4 | Give the reading a title | `documents.clean_title`, `title_from_heading`, `title_from_filename` | `test_upload_word_document_with_a_title`, `test_upload_uses_the_documents_own_title_line`, `test_title_defaults_to_*` |
| FR-IN-5 | Reject unsupported file types and list supported types | `extraction.extract_from_file`, `SUPPORTED_FILES` | `test_upload_unsupported_type_lists_supported_types`, `test_unsupported_or_broken_files_get_friendly_errors` |
| FR-IN-6 | Clear error when a document has no usable text (scanned PDF) | `extraction._finish` | `test_upload_scanned_pdf_explains_the_problem`, `test_scanned_pdf_without_text_gets_a_clear_error` |
| FR-IN-7 | Reject uploads over the size limit and state the limit | `documents.create_from_file` (10 MB, `READSMART_MAX_UPLOAD_MB`) | `test_upload_over_the_size_limit_is_rejected` |

## 2. Sectioning and reading sessions

| ID | Requirement | Implemented in | Verified by |
| --- | --- | --- | --- |
| FR-SE-1 | Divide text into ordered sections of manageable length | `sectioning.split_into_sections` (target 150 words) | `test_sections_stay_near_the_target_length`, `test_paste_text_creates_a_document_with_sections` |
| FR-SE-2 | Split at paragraph or sentence boundaries, never mid-sentence | `sectioning.split_paragraphs`, `split_sentences`, `_pack` | `test_every_section_ends_at_a_sentence_boundary`, `test_paragraph_cut_by_a_page_break_is_rejoined`, `test_sentence_splitter_handles_abbreviations_quotes_and_initials` |
| FR-SE-3 | Start a reading session for a document | `routers/sessions.py` `start_session` | `test_new_session_starts_at_the_first_section` |
| FR-SE-4 | Display one section at a time, starting with the first | `sessions.current_section`, `app.js` `renderSection` | `test_current_section_shows_position_and_text`, manual check 1 |
| FR-SE-5 | Show the student's position ("Section 2 of 6") | `CurrentSectionOut.total_sections`, `app.js` progress bar | `test_current_section_shows_position_and_text`, manual check 1 |
| FR-SE-6 | Move to the next section after receiving feedback | `sessions.advance` (refuses before feedback) | `test_cannot_move_on_before_explaining_the_section`, `test_reading_every_section_to_the_end` |
| FR-SE-7 | Tell the student when they finish the last section | `repository.advance_session`, `app.js` `showDone` | `test_reading_every_section_to_the_end`, manual check 1 |
| FR-SE-8 (added after the specification) | Let the reader choose a grade from 4 to 8 at any time, and size sections by grade: about 100 words at grade 4 up to about 200 at grade 8. New readings, unanswered readings, and Read again use the current grade; answered readings keep theirs | `sectioning.target_words_for_grade`, `PATCH /users/{id}`, `repository.ensure_sections`, `sections.grade`, `reading_sessions.grade`, home-page grade picker | `test_grades.py` (9 tests, including upgrading a database from before grades), manual check 6 |

## 3. Student responses

| ID | Requirement | Implemented in | Verified by |
| --- | --- | --- | --- |
| FR-RE-1 | Type a response explaining the section | `routers/responses.py` `submit_response`, `app.js` `submitResponse` | `test_submitting_a_response_returns_four_part_feedback` |
| FR-RE-2 | Don't accept an empty response | `schemas.ResponseIn` validator, `app.js` check | `test_empty_response_is_rejected_without_calling_the_ai` |
| FR-RE-3 | Record a spoken response with a microphone | `app.js` `toggleRecording` (MediaRecorder) | Manual check 2 (done live with a simulated microphone) |
| FR-RE-4 | Convert speech to text | `routers/speech.py`, `services/speech.py` | `test_recording_is_transcribed`, `test_openai_transcriber_sends_the_audio_file`, manual check 2 |
| FR-RE-5 | Show the transcript for review and editing before submitting | `app.js` `sendRecording` fills the text box | Manual check 2 |
| FR-RE-6 | Fall back to typing if recording or transcription fails | Error messages in `speech.py` and `app.js` | `test_transcription_failure_offers_typing_instead`, `test_speech_unavailable_without_a_key`, `test_silence_asks_the_student_to_try_again_or_type` |

## 4. AI evaluation and feedback

| ID | Requirement | Implemented in | Verified by |
| --- | --- | --- | --- |
| FR-AI-1 | Send the section and response to an AI service | `evaluator.OpenAIEvaluator.evaluate` | `test_sends_the_section_and_response_with_structured_output`, `test_submitting_a_response_returns_four_part_feedback` |
| FR-AI-2 | Identify important ideas the student understood | `Feedback.understood` | `ai-evaluation-results.md` (strong-summary, speech-transcript) |
| FR-AI-3 | Identify important ideas or details the student missed | `Feedback.missed_details` | `ai-evaluation-results.md` (main-idea-only) |
| FR-AI-4 | Identify misunderstandings and explain the correct idea simply | `Feedback.corrections` | `ai-evaluation-results.md` (misunderstanding, science-misconception) |
| FR-AI-5 | Show feedback in four parts | `index.html` feedback cards, `app.js` `showFeedback` | `test_submitting_a_response_returns_four_part_feedback`, manual check 1 |
| FR-AI-6 | No pass/fail grade or numerical score | No score field in `Feedback`; prompt rule | `test_feedback_model_has_no_score_field`, score check in every case of `run_ai_eval.py` |
| FR-AI-7 | Friendly retry message if the AI is unavailable | `EvaluationError`, `502` in `responses.py` | `test_ai_failure_returns_a_friendly_error_and_saves_nothing`, `test_network_problem_becomes_a_friendly_error`, `test_setup_problems_are_named_in_the_error` |
| FR-AI-8 | Say that AI feedback is practice help, not a grade | Disclaimer in `index.html` | Manual check 1 |

## 5. Progress tracking

| ID | Requirement | Implemented in | Verified by |
| --- | --- | --- | --- |
| FR-PR-1 | Save each response and its feedback | `repository.save_response_with_feedback` | `test_feedback_survives_a_page_refresh`, `test_spoken_responses_are_recorded_as_spoken` |
| FR-PR-2 | Resume a session after closing the page | `reading_sessions.current_section_number`, `GET /sessions` | `test_progress_is_saved_and_a_session_can_be_resumed_later`, manual check 1 |
| FR-PR-3 | Show basic progress (sections completed out of total) | `GET /sessions/{id}/progress`, home page list | `test_reading_every_section_to_the_end` |
| FR-PR-4 | Save each reader's readings and progress under their own local profile, kept separate from other readers | `users` table, `documents.user_id`, `deps.get_current_user`, `routers/users.py`, Who's reading? page | `test_readers_only_see_their_own_readings`, `test_add_and_list_readers`, `test_removing_a_reader_removes_only_their_work`, `test_first_reader_keeps_readings_saved_before_profiles_existed`, manual check 5 |
| FR-PR-5 | Let the reader review every answer they gave and the feedback for it | `GET /sessions/{id}/history`, Review answers page | `test_history_shows_every_answer_and_its_feedback_in_order`, `test_history_grows_as_the_student_moves_on`, manual check 5 |
| FR-PR-6 | Show a list of things to work on, drawn from the latest feedback on each section | `GET /work-on`, Things to work on page and home card | `test_work_on_lists_what_to_practice`, `test_a_better_answer_takes_the_section_off_the_list`, `test_reading_again_and_answering_well_also_clears_it`, manual check 5 |
| FR-PR-7 | Delete a reading, or remove a reader, with every answer and piece of feedback saved for it | `DELETE /documents/{id}`, `DELETE /users/{id}`, `ON DELETE CASCADE` in `schema.sql` | `test_list_get_and_delete_documents`, `test_removing_a_reader_removes_only_their_work` |
| FR-PR-8 (added after the specification) | Make a study guide for a chosen reading that puts together the "What you did well" and "Details you missed" points from the newest answer to each section, and let the reader print it or download it as a Word document | `routers/study_guide.py`, `services/study_guide.py`, `repository.latest_answer_per_section`, Study guide page | `test_study_guide.py` (9 tests, including newest answers, reading again, another grade, other readers, and the Word file), manual check 7 |

## 6. User interface (stretch)

| ID | Requirement | Implemented in | Verified by |
| --- | --- | --- | --- |
| FR-UI-1 | Switch to a dark color theme when the device or browser is set to dark mode | `prefers-color-scheme: dark` in `frontend/styles.css` | Browser test in dark mode (every page) |
| FR-UI-2 | Work on a screen 390 pixels wide without sideways scrolling | Responsive rules in `frontend/styles.css` | Browser test at 390 × 844 that measures the page width of every page |
| FR-UI-3 (added after the specification) | Let the reader fold up and open the Your readings and Things to work on cards on the home page, and remember the choice for each reader | `.collapsible` cards in `index.html`, `toggleCard` and `restoreCollapsed` in `app.js` | Manual check 7 |

FR-PR-4 to FR-PR-7, FR-UI-1, and FR-UI-2 are the stretch requirements.

## Future work (not requirements)

OCR for scanned PDFs, a teacher or parent dashboard, public hosting, and other languages.
They were stretch goals in the initial requirements and were moved to future work in the
final specification. See [known-limitations.md](known-limitations.md).

## Manual checks

These were run in a real Chromium browser (desktop and phone sizes, light and dark mode)
using an automated script. Repeat them by hand before the final demo.

1. **Typed reading flow:** paste a reading, read each section, see "Section X of Y", submit
   an empty answer (error shown), submit an answer, see four feedback cards and the
   disclaimer, refresh the page (feedback is still there), try again, go through every
   section, see "You finished!", and see the reading in "Your readings".
2. **Spoken answer:** upload `samples/honeybees.pdf`, press Record, speak, press Stop, see
   the transcript in the box with a note to check it, edit it, submit, and get feedback.
3. **Errors:** upload `samples/error-scanned-page.pdf` and `samples/error-not-really-a.pdf`
   and read the messages. Block the microphone and press Record: a message suggests typing.
4. **Demo mode:** remove the key from `.env`, restart, and see the yellow demo banner and
   no Record button.
5. **Readers and review:** add two readers. As the first, answer a section twice and move on,
   then open **Review answers** (both answers and their feedback show) and **Things to work
   on**. Switch to the second reader: their readings list is empty. Refresh the page: the
   chosen reader is remembered. Remove the second reader.
6. **Grades:** add a reader at grade 4 and upload `samples/honeybees.pdf` (4 sections). Change
   the grade to 8 on the home page: the unanswered reading becomes 2 sections. Answer section
   1, change the grade to 5: the reading keeps grade 8, and the reading page explains why.
   Finish it and press Read again: it uses grade 5 sections.
7. **Study guide and folding cards:** finish a reading and press **Make a study guide**. Each
   section shows "What you did well" and "Details you missed" from the newest answer. Press
   **Download as a Word document** and open the file, then press **Print** and check that the
   preview has no menus or buttons. Open the study guide of a half-read reading: it says how
   many sections are left. On the home page, fold up **Your readings** and **Things to work
   on**, refresh the page (they stay folded), and switch to another reader (their cards are
   open). Fold and open a card with the keyboard (Tab, then Enter).
