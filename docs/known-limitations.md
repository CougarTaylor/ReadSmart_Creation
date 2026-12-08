# Known Limitations

ReadSmart is a working prototype. These limits are known and should be stated in the final
demonstration, as the proposal asks.

## AI feedback

- **The AI can be wrong.** It may miss an idea the student did explain, or count a
  paraphrase as missing. The page says so, and the feedback is practice help, not an
  assessment.
- **Judgment varies slightly between runs.** The same answer can get slightly different
  wording, or occasionally a different "try again" suggestion.
- **It depends on OpenAI.** Without internet access or credit, feedback isn't available.
  Demo mode can still show the workflow.
- **Short or very long sections are harder.** Feedback works best on sections of about
  80–200 words.
- **English only.** The prompt, the interface, and speech-to-text (`language="en"`) assume
  English.

## Documents

- **Scanned PDFs aren't supported.** Pictures of text have no text layer. ReadSmart detects
  this and asks for pasted text instead. OCR is a stretch goal.
- **Complex layouts may extract out of order.** Multi-column pages, sidebars, captions,
  and footnotes in PDFs can come out mixed up. Simple single-column documents work best.
- **Paragraph detection in PDFs is a guess.** It is based on line lengths. Now and then two
  paragraphs are joined or one is split. Sections still end at sentence ends, with one rare
  exception: a sentence split across a PDF page break, where the next page starts with a
  capitalized word, can be cut at the page break.
- **A word broken by a hyphen at a line end is rejoined.** This is right for "pol-len" but
  turns a real hyphenated word like "well-known" into "wellknown" when it falls at a line
  break.
- **Older Word files (.doc), images, and slides aren't supported.** Only .pdf, .docx, and .txt.
- **Limits:** 10 MB per file and 30,000 words per reading.

## Speech

- **Transcription can mishear,** especially with background noise, quiet speech, or strong
  accents. The student sees the transcript and can fix it before submitting.
- **Recording was tested in Chromium (Chrome and Edge).** Firefox and Safari also support
  recording, and the code handles their audio formats, but they weren't tested. The page
  must be opened at `localhost`, `127.0.0.1`, or over https.
- **Recordings stop after 3 minutes.**

## Accounts, privacy, and deployment

- **Reader profiles have no passwords.** Anyone using the computer can pick any reader's
  name and see their answers. Profiles keep readers' work organized, not secret. A PIN
  wouldn't add real protection either, since the database is an ordinary file on the
  computer. This is fine for a family computer, but not for a shared classroom server.
- **A grade change doesn't re-split readings that already have answers.** Those readings keep
  the section size they were started with, so saved answers still match their text. To read
  one at the new size, finish it and press Read again, or add it again.
- **The study guide uses only the newest answer to each section.** Earlier answers are still
  on the Review answers page. It lists what the AI wrote, so it can repeat the AI's mistakes,
  and it leaves out corrections ("Let's fix this"), which stay on the Review answers and
  Things to work on pages.
- **Folded home page cards are remembered by the browser,** not the database, so another
  browser on the same computer starts with them open.
- **The grade only changes section length.** The AI writes feedback for grades 4–8 in
  general; it doesn't yet adjust its wording to the reader's exact grade.
- **Profiles stay on one computer.** They live in `backend/data/readsmart.db`, so a student
  can't continue on another computer. Copying that file moves everything.
- **Local only.** ReadSmart runs on the developer's computer. Public deployment would need
  accounts, https, and a hosted database.
- **Student text goes to OpenAI.** Explanations and section text are sent to OpenAI for
  evaluation (with `store=False`). Use test material, not real student data, without
  permission.

## Stretch goals not built

- OCR for scanned PDFs (FR-ST-1)
- Teacher or parent dashboard (FR-ST-2)
- Multi-session analytics (FR-ST-3)
- Public deployment
