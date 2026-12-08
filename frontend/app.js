// ReadSmart web interface. Plain JavaScript that talks to the FastAPI backend.
//
// Pages (switched with the part of the URL after #):
//   #/readers        pick or add a reader profile
//   #/               home: grade picker, saved readings, things to work on, add a reading
//   #/session/12     read session 12 one section at a time
//   #/review/12      every answer and its feedback for session 12 (#/review/12/3 jumps to section 3)
//   #/work-on        ideas to practice from all of the reader's feedback
//   #/study-guide/5  study guide for reading 5: what the reader did well and the details they missed

const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
const MAX_RECORDING_SECONDS = 180;
const READER_HEADER = "X-ReadSmart-User";
const READER_KEY = "readsmart.readerId"; // remembered in this browser so the reader stays picked
const COLLAPSED_KEY = "readsmart.collapsed"; // plus the reader's id: which home cards they folded up

const $ = (selector, root = document) => root.querySelector(selector);

const views = {
  readers: $("#readers-view"),
  home: $("#home-view"),
  reading: $("#reading-view"),
  done: $("#done-view"),
  review: $("#review-view"),
  workOn: $("#work-on-view"),
  guide: $("#guide-view"),
};

const state = {
  health: null,
  reader: null, // { user_id, name, grade, sectionWords }
  addMode: "paste",
  sessionId: null,
  section: null,
  guide: null, // the study guide on screen
  inputType: "typed",
  recorder: null,
  discardRecording: false,
  navigation: 0,
};

// --- Talking to the backend --------------------------------------------------

async function send(path, options = {}) {
  // Makes a request as the current reader. Returns the response, or throws an error with a friendly message.
  const headers = { ...(options.headers || {}) };
  if (state.reader) headers[READER_HEADER] = String(state.reader.user_id);
  let response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch {
    throw new Error("ReadSmart can't reach its server. Check that it is still running, then try again.");
  }
  if (response.status === 401 && state.reader) {
    // The reader profile no longer exists (for example, it was removed in another tab).
    forgetReader();
    location.hash = "#/readers";
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(errorMessage(body, response.status));
  }
  return response;
}

async function api(path, options = {}) {
  const response = await send(path, options);
  if (response.status === 204) return null;
  return response.json().catch(() => null);
}

function postJson(path, data) {
  return api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

function errorMessage(body, status) {
  const detail = body && body.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    return String(detail[0].msg || "").replace(/^Value error, /, "") || "Please check what you entered.";
  }
  return status >= 500
    ? "Something went wrong on the ReadSmart server. Please try again."
    : "Something went wrong. Please try again.";
}

// --- Small helpers -----------------------------------------------------------------

function show(name) {
  for (const [key, view] of Object.entries(views)) view.hidden = key !== name;
  $("#loading").hidden = true;
  const heading = $("h1", views[name]);
  if (heading) heading.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

function showError(root, message) {
  const box = $(".error", root);
  box.textContent = message;
  box.hidden = !message;
}

async function withBusy(button, busyText, work) {
  const label = button.innerHTML;
  button.disabled = true;
  button.textContent = busyText;
  try {
    return await work();
  } finally {
    button.disabled = false;
    button.innerHTML = label;
  }
}

function element(tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text; // textContent keeps AI or user text from running as HTML
  if (className) el.className = className;
  return el;
}

function link(text, href, className) {
  const a = element("a", text, className);
  a.href = href;
  return a;
}

function isHeading(paragraph) {
  return paragraph.split(/\s+/).length <= 10 && !/[.!?…:;,"'”’)\]]$/.test(paragraph);
}

function renderPassage(container, text) {
  container.replaceChildren(
    ...text.split(/\n{2,}/).map((paragraph) => element(isHeading(paragraph) ? "h3" : "p", paragraph)),
  );
}

function formatDate(timestamp) {
  // The database stores UTC times like "2026-11-30 18:05:00". Show them in local time.
  const date = new Date(`${timestamp.replace(" ", "T")}Z`);
  return date.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

const AVATAR_COLORS = ["#2f6fdb", "#2e8b57", "#c2410c", "#7a4fd6", "#be185d", "#0f766e"];

function avatar(name, className = "avatar") {
  // Each reader gets the same color every time, picked from their name.
  const code = [...name].reduce((sum, ch) => sum + ch.codePointAt(0), 0);
  const el = element("span", name.charAt(0).toUpperCase(), className);
  el.style.background = AVATAR_COLORS[code % AVATAR_COLORS.length];
  el.setAttribute("aria-hidden", "true");
  return el;
}

function plural(count, word) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function remember(key, value) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // Private browsing can block storage. The reader is simply asked again next time.
  }
}

function recall(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

// --- Readers -----------------------------------------------------------------------

async function loadReader() {
  const savedId = Number(recall(READER_KEY));
  if (!savedId) return;
  try {
    const readers = await api("/users");
    const reader = readers.find((r) => r.user_id === savedId);
    if (reader) setReader(reader);
    else remember(READER_KEY, null);
  } catch {
    // The server isn't reachable; the readers page will show the error.
  }
}

function setReader(reader) {
  state.reader = { user_id: reader.user_id, name: reader.name, grade: reader.grade, sectionWords: reader.section_words };
  remember(READER_KEY, String(reader.user_id));
  const chip = $("#reader-chip");
  $(".reader-chip-name", chip).textContent = reader.name;
  $(".avatar", chip).replaceWith(avatar(reader.name));
  chip.hidden = false;
}

function forgetReader() {
  state.reader = null;
  remember(READER_KEY, null);
  $("#reader-chip").hidden = true;
}

async function showReaders() {
  show("readers");
  showError(views.readers, "");
  try {
    renderReaders(await api("/users"));
  } catch (error) {
    showError(views.readers, error.message);
  }
  if (!$("#reader-list").children.length) $("#new-reader-name").focus();
}

function renderReaders(readers) {
  const list = $("#reader-list");
  list.replaceChildren();
  for (const reader of readers) {
    const item = element("li");
    const choose = element("button", undefined, "reader-button");
    choose.type = "button";
    const name = element("span", undefined, "reader-text");
    name.append(
      element("strong", reader.name),
      element("span", `Grade ${reader.grade} · ${plural(reader.reading_count, "reading")}`),
    );
    choose.append(avatar(reader.name, "avatar large"), name);
    if (state.reader && state.reader.user_id === reader.user_id) {
      choose.classList.add("current");
      choose.setAttribute("aria-current", "true");
    }
    choose.addEventListener("click", () => chooseReader(reader));

    const remove = element("button", "Remove", "link");
    remove.type = "button";
    remove.setAttribute("aria-label", `Remove ${reader.name}`);
    remove.addEventListener("click", () => removeReader(reader));

    item.append(choose, remove);
    list.append(item);
  }
}

function chooseReader(reader) {
  setReader(reader);
  if (location.hash === "#/" || location.hash === "") route();
  else location.hash = "#/";
}

async function addReader(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const input = $("#new-reader-name");
  const gradeSelect = $("#new-reader-grade");
  const name = input.value.trim();
  showError(form, "");
  if (!name) {
    showError(form, "Please type a name.");
    input.focus();
    return;
  }
  if (!gradeSelect.value) {
    showError(form, "Please choose a grade.");
    gradeSelect.focus();
    return;
  }
  const grade = Number(gradeSelect.value);
  try {
    const reader = await withBusy($("button[type=submit]", form), "Adding...", () => postJson("/users", { name, grade }));
    form.reset();
    chooseReader(reader);
  } catch (error) {
    showError(form, error.message);
  }
}

async function removeReader(reader) {
  const ok = window.confirm(
    `Remove ${reader.name}? This deletes their readings, answers, and feedback from this computer.`,
  );
  if (!ok) return;
  try {
    await api(`/users/${reader.user_id}`, { method: "DELETE" });
    remember(`${COLLAPSED_KEY}.${reader.user_id}`, null);
    if (state.reader && state.reader.user_id === reader.user_id) forgetReader();
    renderReaders(await api("/users"));
  } catch (error) {
    showError(views.readers, error.message);
  }
}

// --- Home ----------------------------------------------------------------------------

async function showHome() {
  restoreCollapsed(); // before the page shows, so folded cards don't animate shut
  show("home");
  $("#home-greeting").textContent = `Hi, ${state.reader.name}!`;
  showError(views.home, "");
  $("#grade-select").value = String(state.reader.grade);
  showGradeHint();
  $("#grade-status").hidden = true;
  try {
    const [sessions, workOn] = await Promise.all([api("/sessions"), api("/work-on")]);
    renderReadings(sessions);
    renderWorkOnPreview(workOn);
  } catch (error) {
    showError(views.home, error.message);
  }
}

function showGradeHint() {
  $("#grade-hint").textContent = `Sections are about ${state.reader.sectionWords} words long.`;
}

async function changeGrade() {
  const select = $("#grade-select");
  const grade = Number(select.value);
  const status = $("#grade-status");
  select.disabled = true;
  showError(views.home, "");
  try {
    const reader = await api(`/users/${state.reader.user_id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ grade }),
    });
    setReader(reader);
    showGradeHint();
    status.textContent =
      `Saved: grade ${grade}. New readings, readings you haven't answered yet, and Read again ` +
      `now use sections of about ${reader.section_words} words. Readings you've already answered keep their sections.`;
    status.hidden = false;
    const [sessions, workOn] = await Promise.all([api("/sessions"), api("/work-on")]);
    renderReadings(sessions);
    renderWorkOnPreview(workOn);
  } catch (error) {
    select.value = String(state.reader.grade);
    showError(views.home, error.message);
  } finally {
    select.disabled = false;
  }
}

function renderReadings(sessions) {
  const list = $("#reading-list");
  list.replaceChildren();
  // A reading with an answer in any of its sessions can have a study guide.
  const answered = new Set(sessions.filter((s) => s.responses_submitted > 0).map((s) => s.document_id));
  // One row per reading: its most recently used session (the list comes newest first).
  const seen = new Set();
  for (const session of sessions) {
    if (seen.has(session.document_id)) continue;
    seen.add(session.document_id);

    const finished = session.status === "completed";
    const item = element("li");
    const info = element("div", undefined, "reading-info");
    info.append(
      element("strong", session.document_title),
      element(
        "span",
        `Grade ${session.grade} · ` +
          (finished
            ? session.total_sections === 1 ? "Finished" : `Finished all ${session.total_sections} sections`
            : `Section ${session.current_section_number} of ${session.total_sections}`),
      ),
    );
    item.append(info);

    if (session.responses_submitted > 0) {
      item.append(link("Review answers", `#/review/${session.session_id}`, "text-link"));
    }
    if (answered.has(session.document_id)) {
      item.append(link("Study guide", `#/study-guide/${session.document_id}`, "text-link"));
    }

    let open;
    if (finished) {
      open = element("button", "Read again", "secondary");
      open.type = "button";
      open.addEventListener("click", () => startSession(session.document_id, open, views.home));
    } else {
      open = link("Continue", `#/session/${session.session_id}`, "button primary");
    }

    const remove = element("button", "Delete", "link");
    remove.type = "button";
    remove.setAttribute("aria-label", `Delete ${session.document_title}`);
    remove.addEventListener("click", () => deleteReading(session));

    item.append(open, remove);
    list.append(item);
  }
  $("#no-readings").hidden = sessions.length > 0;
  showCount($("#reading-count"), seen.size);
}

function showCount(badge, count) {
  // The number next to a card's title, so a folded-up card still says how much is inside.
  badge.textContent = String(count);
  badge.hidden = count === 0;
}

function renderWorkOnPreview(items) {
  const list = $("#work-on-preview");
  list.replaceChildren();
  for (const item of items.slice(0, 3)) {
    const li = element("li");
    const idea = item.corrections.length ? item.corrections[0].correct_idea : item.missed_details[0] || item.next_step;
    li.append(
      link(`${item.document_title}, section ${item.section_number}`, `#/review/${item.session_id}/${item.section_number}`),
      element("span", idea),
    );
    list.append(li);
  }
  $("#work-on-none").hidden = items.length > 0;
  $("#work-on-all").hidden = items.length === 0;
  showCount($("#work-on-count"), items.length);
}

// --- Folding up home page cards ---------------------------------------------------

function savedCollapsed() {
  try {
    const saved = JSON.parse(recall(`${COLLAPSED_KEY}.${state.reader.user_id}`) || "[]");
    return new Set(Array.isArray(saved) ? saved : []);
  } catch {
    return new Set();
  }
}

function setCollapsed(card, collapsed) {
  const button = $(".collapse-toggle", card);
  button.setAttribute("aria-expanded", String(!collapsed));
  document.getElementById(button.getAttribute("aria-controls")).hidden = collapsed;
  card.classList.toggle("collapsed", collapsed);
}

function toggleCard(card) {
  const collapsed = !card.classList.contains("collapsed");
  setCollapsed(card, collapsed);
  // Remember the choice for this reader, so the card stays the way they left it.
  const saved = savedCollapsed();
  if (collapsed) saved.add(card.dataset.card);
  else saved.delete(card.dataset.card);
  remember(`${COLLAPSED_KEY}.${state.reader.user_id}`, saved.size ? JSON.stringify([...saved]) : null);
}

function restoreCollapsed() {
  const saved = savedCollapsed();
  for (const card of document.querySelectorAll(".collapsible")) setCollapsed(card, saved.has(card.dataset.card));
}

async function deleteReading(session) {
  const ok = window.confirm(`Delete "${session.document_title}" and everything saved with it?`);
  if (!ok) return;
  try {
    await api(`/documents/${session.document_id}`, { method: "DELETE" });
    await showHome();
  } catch (error) {
    showError(views.home, error.message);
  }
}

async function startSession(documentId, button, root) {
  try {
    const session = await withBusy(button, "Starting...", () => postJson("/sessions", { document_id: documentId }));
    location.hash = `#/session/${session.session_id}`;
  } catch (error) {
    showError(root, error.message);
  }
}

function setAddMode(mode) {
  state.addMode = mode;
  for (const tab of document.querySelectorAll(".tabs [role=tab]")) {
    tab.setAttribute("aria-selected", String(tab.dataset.mode === mode));
  }
  $("#panel-paste").hidden = mode !== "paste";
  $("#panel-upload").hidden = mode !== "upload";
}

async function addReading(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = $("button[type=submit]", form);
  const title = $("#reading-title").value.trim();
  showError(form, "");

  let request;
  if (state.addMode === "paste") {
    const text = $("#reading-text").value.trim();
    if (!text) return showError(form, "Paste or type a reading first.");
    request = () => postJson("/documents", { text, title: title || null });
  } else {
    const file = $("#reading-file").files[0];
    if (!file) return showError(form, "Choose a file first.");
    if (file.size > MAX_UPLOAD_BYTES) return showError(form, "That file is too big. The limit is 10 MB.");
    const data = new FormData();
    data.append("file", file);
    if (title) data.append("title", title);
    request = () => api("/documents/upload", { method: "POST", body: data });
  }

  try {
    const session = await withBusy(button, "Getting your reading ready...", async () => {
      const documentInfo = await request();
      return postJson("/sessions", { document_id: documentInfo.document_id });
    });
    form.reset();
    location.hash = `#/session/${session.session_id}`;
  } catch (error) {
    showError(form, error.message);
  }
}

// --- Feedback cards (used on the reading page and the review page) ---------------

function buildFeedbackGrid(feedback) {
  const grid = element("div", undefined, "feedback-grid");

  const praise = card("fb-praise", "What you did well");
  praise.append(element("p", feedback.praise));
  praise.lastChild.dataset.field = "praise";
  praise.append(list("understood", feedback.understood, null));

  const fix = card("fb-fix", "Let's fix this");
  fix.append(
    list("corrections", feedback.corrections, "Nothing to fix. Nice work!", (correction) => {
      const li = element("li", correction.correct_idea);
      if (correction.student_said) li.append(element("span", `You said: ${correction.student_said}`, "said"));
      return li;
    }),
  );

  const missed = card("fb-missed", "Details you missed");
  missed.append(list("missed", feedback.missed_details, "You didn't miss anything important."));

  const next = card("fb-next", "Next step");
  next.append(element("p", feedback.next_step));
  next.lastChild.dataset.field = "next";

  grid.append(praise, fix, missed, next);
  return grid;

  function card(className, title) {
    const section = element("section", undefined, `fb ${className}`);
    section.append(element("h3", title));
    return section;
  }

  function list(field, items, emptyText, render = (item) => element("li", item)) {
    const ul = element("ul");
    ul.dataset.field = field;
    ul.append(...items.map(render));
    if (!items.length && emptyText) ul.append(element("li", emptyText, "empty"));
    ul.hidden = !ul.children.length;
    return ul;
  }
}

// --- Reading a section -----------------------------------------------------------

async function openSession(sessionId) {
  const navigation = state.navigation;
  state.sessionId = sessionId;
  try {
    const section = await api(`/sessions/${sessionId}/current-section`);
    if (navigation !== state.navigation) return; // the student already went somewhere else
    if (section.status === "completed") {
      showDone(await api(`/sessions/${sessionId}/progress`));
    } else {
      renderSection(section);
    }
  } catch (error) {
    if (!state.reader) return; // sent to the readers page
    history.replaceState(null, "", "#/");
    await showHome();
    showError(views.home, error.message);
  }
}

function renderSection(section) {
  state.section = section;
  show("reading");
  $("#document-title").textContent = section.document_title;
  $("#progress-label").textContent = `Section ${section.section_number} of ${section.total_sections} · Grade ${section.grade}`;
  const gradeNote = $("#grade-note");
  gradeNote.hidden = section.grade === state.reader.grade;
  gradeNote.textContent =
    `You already answered part of this reading, so it keeps its grade ${section.grade} sections. ` +
    `Your grade ${state.reader.grade} sections are used for new readings and when you read this one again.`;
  $("#progress-fill").style.width = `${((section.section_number - 1) / section.total_sections) * 100}%`;
  const reviewLink = $("#reading-review-link");
  reviewLink.href = `#/review/${section.session_id}`;
  reviewLink.hidden = section.section_number === 1 && !section.latest_attempt;

  renderPassage($("#passage"), section.section_text);

  const textarea = $("#response-text");
  textarea.value = "";
  state.inputType = "typed";
  $("#transcript-note").hidden = true;
  showError($("#response-card"), "");
  setRecordStatus("");

  if (section.latest_attempt) {
    textarea.value = section.latest_attempt.response_text;
    state.inputType = section.latest_attempt.input_type;
    showFeedback(section.latest_attempt.feedback, section.latest_attempt.suggested_next, false);
  } else {
    hideFeedback();
  }
}

async function submitResponse() {
  const card = $("#response-card");
  const text = $("#response-text").value.trim();
  showError(card, "");
  if (!text) {
    showError(card, "Write or record your explanation first.");
    $("#response-text").focus();
    return;
  }
  try {
    const result = await withBusy($("#submit-button"), "Checking your answer...", () =>
      postJson("/responses", {
        session_id: state.sessionId,
        section_id: state.section.section_id,
        response_text: text,
        input_type: state.inputType,
      }),
    );
    showFeedback(result.feedback, result.suggested_next, true);
    $("#reading-review-link").hidden = false;
  } catch (error) {
    showError(card, error.message); // the explanation stays in the box, so nothing is lost
  }
}

function showFeedback(feedback, suggestedNext, moveFocus) {
  const box = $("#feedback");
  $(".feedback-grid", box).replaceWith(buildFeedbackGrid(feedback));

  // Highlight the button that matches the suggestion. Both choices stay available.
  const next = $("#next-button");
  const tryAgain = $("#try-again-button");
  const lastSection = state.section.section_number >= state.section.total_sections;
  if (suggestedNext === "try_again") {
    next.textContent = lastSection ? "Finish anyway" : "Move on anyway";
    next.className = "secondary";
    tryAgain.className = "primary";
    $(".actions", box).append(next, tryAgain);
  } else {
    next.textContent = lastSection ? "Finish reading" : "Next section →";
    next.className = "primary";
    tryAgain.className = "secondary";
    $(".actions", box).append(tryAgain, next);
  }

  $("#response-text").readOnly = true;
  $("#submit-button").hidden = true;
  $("#record-button").hidden = true;
  $("#transcript-note").hidden = true;
  showError(box, "");
  box.hidden = false;
  if (moveFocus) {
    $("h2", box).focus({ preventScroll: true });
    box.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function hideFeedback() {
  $("#feedback").hidden = true;
  $("#response-text").readOnly = false;
  $("#submit-button").hidden = false;
  $("#record-button").hidden = !speechAvailable();
}

function tryAgain() {
  hideFeedback();
  const textarea = $("#response-text");
  textarea.focus();
  textarea.setSelectionRange(textarea.value.length, textarea.value.length);
}

async function goToNextSection() {
  const button = $("#next-button");
  try {
    const progress = await withBusy(button, "Loading...", () =>
      api(`/sessions/${state.sessionId}/advance`, { method: "POST" }),
    );
    if (progress.status === "completed") {
      showDone(progress);
    } else {
      await openSession(state.sessionId);
    }
  } catch (error) {
    showError($("#feedback"), error.message);
  }
}

function showDone(progress) {
  show("done");
  state.section = null;
  const count = progress.total_sections === 1 ? "the whole reading" : `all ${progress.total_sections} sections`;
  $("#done-message").textContent = `You read and explained ${count} of "${progress.document_title}". Great reading!`;
  $("#done-review-link").href = `#/review/${progress.session_id}`;
  $("#done-guide-link").href = `#/study-guide/${progress.document_id}`;
  showError(views.done, "");
  $("#read-again-button").onclick = (event) => startSession(progress.document_id, event.currentTarget, views.done);
}

// --- Reviewing past answers ------------------------------------------------------

async function showReview(sessionId, sectionNumber) {
  const navigation = state.navigation;
  let history;
  try {
    history = await api(`/sessions/${sessionId}/history`);
  } catch (error) {
    if (!state.reader) return;
    show("review");
    $("#review-title").textContent = "Review";
    $("#review-summary").textContent = "";
    $("#review-sections").replaceChildren();
    $("#review-continue").hidden = true;
    $("#review-guide-link").hidden = true;
    showError(views.review, error.message);
    return;
  }
  if (navigation !== state.navigation) return;

  show("review");
  showError(views.review, "");
  const { session, sections } = history;
  $("#review-title").textContent = session.document_title;
  const answered = sections.filter((s) => s.attempts.length).length;
  $("#review-summary").textContent =
    session.status === "completed"
      ? `You finished all ${plural(session.total_sections, "section")}. Here is every answer you gave and the feedback you got.`
      : `You're on section ${session.current_section_number} of ${session.total_sections}. You've explained ${plural(answered, "section")} so far.`;
  const resume = $("#review-continue");
  resume.hidden = session.status === "completed";
  resume.href = `#/session/${session.session_id}`;
  const guideLink = $("#review-guide-link");
  guideLink.href = `#/study-guide/${session.document_id}`;
  guideLink.hidden = answered === 0;

  const container = $("#review-sections");
  container.replaceChildren(...sections.map(renderReviewSection));

  if (sectionNumber) {
    const target = document.getElementById(`review-section-${sectionNumber}`);
    if (target) {
      $("details", target).open = true;
      target.scrollIntoView({ block: "start" });
      target.classList.add("highlight");
    }
  }
}

function renderReviewSection(section) {
  const article = element("article", undefined, "card review-section");
  article.id = `review-section-${section.section_number}`;
  article.append(element("h2", `Section ${section.section_number}`));

  const details = element("details");
  details.append(element("summary", "Show the section"));
  const passage = element("div", undefined, "passage-text");
  renderPassage(passage, section.section_text);
  details.append(passage);
  article.append(details);

  if (!section.attempts.length) {
    article.append(element("p", "No answer yet.", "hint"));
    return article;
  }
  section.attempts.forEach((attempt, index) => {
    const block = element("div", undefined, "attempt");
    const how = attempt.input_type === "spoken" ? "Spoken" : "Typed";
    const label = section.attempts.length > 1 ? `Answer ${index + 1} of ${section.attempts.length}` : "Your answer";
    block.append(
      element("p", `${label} · ${how} · ${formatDate(attempt.submitted_at)}`, "attempt-meta"),
      element("blockquote", attempt.response_text),
      buildFeedbackGrid(attempt.feedback),
    );
    article.append(block);
  });
  return article;
}

// --- Things to work on -------------------------------------------------------------

async function showWorkOn() {
  const navigation = state.navigation;
  let items;
  try {
    items = await api("/work-on");
  } catch (error) {
    if (!state.reader) return;
    show("workOn");
    showError(views.workOn, error.message);
    return;
  }
  if (navigation !== state.navigation) return;
  show("workOn");
  showError(views.workOn, "");

  // Group by reading, keeping the newest reading first.
  const groups = new Map();
  for (const item of items) {
    if (!groups.has(item.document_id)) groups.set(item.document_id, []);
    groups.get(item.document_id).push(item);
  }
  const container = $("#work-on-list");
  container.replaceChildren();
  for (const group of groups.values()) {
    const section = element("section", undefined, "work-on-group");
    section.append(element("h2", group[0].document_title));
    for (const item of group.sort((a, b) => a.section_number - b.section_number)) {
      section.append(renderWorkOnItem(item));
    }
    container.append(section);
  }
  $("#work-on-empty").hidden = items.length > 0;
}

function renderWorkOnItem(item) {
  const card = element("article", undefined, "card work-on-item");
  const header = element("div", undefined, "card-heading");
  header.append(
    element("h3", `Section ${item.section_number} of ${item.total_sections}`),
    element("span", formatDate(item.submitted_at), "attempt-meta"),
  );
  card.append(header);

  if (item.corrections.length) {
    card.append(element("p", "Remember the right idea:", "work-on-label"));
    const ul = element("ul", undefined, "fix-list");
    for (const correction of item.corrections) {
      const li = element("li", correction.correct_idea);
      if (correction.student_said) li.append(element("span", `You said: ${correction.student_said}`, "said"));
      ul.append(li);
    }
    card.append(ul);
  }
  if (item.missed_details.length) {
    card.append(element("p", "Don't forget:", "work-on-label"));
    const ul = element("ul", undefined, "missed-list");
    ul.append(...item.missed_details.map((detail) => element("li", detail)));
    card.append(ul);
  }
  card.append(element("p", item.next_step, "work-on-next"));
  card.append(link("See your answer and feedback", `#/review/${item.session_id}/${item.section_number}`, "text-link"));
  return card;
}

// --- Study guide ------------------------------------------------------------------

async function showStudyGuide(documentId) {
  const navigation = state.navigation;
  let guide;
  try {
    guide = await api(`/documents/${documentId}/study-guide`);
  } catch (error) {
    if (!state.reader) return;
    state.guide = null;
    show("guide");
    $("#guide-title").textContent = "Study guide";
    for (const id of ["#guide-byline", "#guide-summary"]) $(id).textContent = "";
    $("#guide-actions").hidden = true;
    $("#guide-disclaimer").hidden = true;
    $("#guide-sections").replaceChildren();
    showError(views.guide, error.message);
    return;
  }
  if (navigation !== state.navigation) return;

  state.guide = guide;
  show("guide");
  showError(views.guide, "");
  $("#guide-title").textContent = `Study guide: ${guide.document_title}`;
  const today = new Date().toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" });
  $("#guide-byline").textContent = `${guide.reader_name} · Grade ${guide.grade} · ${today}`; // shown when printed
  $("#guide-summary").textContent = guideSummary(guide);
  const hasPoints = guide.sections.length > 0;
  $("#guide-actions").hidden = !hasPoints;
  $("#guide-disclaimer").hidden = !hasPoints;
  $("#guide-sections").replaceChildren(...guide.sections.map(renderGuideSection));
}

function guideSummary(guide) {
  if (!guide.sections.length) {
    return "You haven't explained any part of this reading yet. After you explain a section, the ideas from your feedback will show up here.";
  }
  const intro = "Here are the ideas you explained well and the details you missed, from your newest answer to each section.";
  if (guide.sections_answered >= guide.total_sections) {
    return `${intro} Study the details you missed, then explain the section again to check yourself.`;
  }
  return `${intro} You've explained ${guide.sections_answered} of ${guide.total_sections} sections so far. Finish the reading to add the rest.`;
}

function renderGuideSection(section) {
  const article = element("article", undefined, "card guide-section");
  const heading = element("div", undefined, "card-heading");
  heading.append(
    element("h2", `Section ${section.section_number}`),
    link("See your answer", `#/review/${section.session_id}/${section.section_number}`, "text-link no-print"),
  );
  const grid = element("div", undefined, "feedback-grid");
  grid.append(
    points("fb-praise", "What you did well", section.understood, "Nothing listed yet. Try explaining this section again."),
    points("fb-missed", "Details you missed", section.missed_details, "You didn't miss anything important."),
  );
  article.append(heading, grid);
  return article;

  function points(className, title, items, emptyText) {
    const box = element("section", undefined, `fb ${className}`);
    const ul = element("ul");
    ul.append(...items.map((item) => element("li", item)));
    if (!items.length) ul.append(element("li", emptyText, "empty"));
    box.append(element("h3", title), ul);
    return box;
  }
}

async function downloadStudyGuide() {
  const guide = state.guide;
  if (!guide) return;
  showError(views.guide, "");
  try {
    await withBusy($("#guide-download"), "Making your document...", async () => {
      const response = await send(`/documents/${guide.document_id}/study-guide.docx`);
      saveFile(await response.blob(), downloadName(response) || "Study guide.docx");
    });
  } catch (error) {
    showError(views.guide, error.message);
  }
}

function downloadName(response) {
  // The server names the file, for example "Study guide - The Water Cycle.docx".
  const header = response.headers.get("Content-Disposition") || "";
  const encoded = header.match(/filename\*=UTF-8''([^;]+)/i);
  if (encoded) {
    try {
      return decodeURIComponent(encoded[1]);
    } catch {
      // Fall back to the plain name below.
    }
  }
  const plain = header.match(/filename="([^"]+)"/i);
  return plain ? plain[1] : null;
}

function saveFile(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = link("", url);
  a.download = filename;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

// --- Recording a spoken answer ---------------------------------------------------

function speechAvailable() {
  return Boolean(state.health && state.health.speech_ready);
}

function setRecordStatus(text) {
  $("#record-status").textContent = text;
}

function setRecordingUi(recording) {
  const button = $("#record-button");
  button.classList.toggle("recording", recording);
  $("span", button).textContent = recording ? "Stop recording" : "Record my answer";
  $("#submit-button").disabled = recording;
}

async function toggleRecording() {
  const card = $("#response-card");
  if (state.recorder && state.recorder.state === "recording") {
    state.recorder.stop();
    return;
  }
  showError(card, "");
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === "undefined") {
    $("#record-button").hidden = true;
    showError(card, "Recording isn't available in this browser. You can type your answer instead.");
    return;
  }

  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (error) {
    const blocked = error && error.name === "NotAllowedError";
    showError(
      card,
      blocked
        ? "ReadSmart needs permission to use the microphone. You can allow it in your browser, or type your answer instead."
        : "ReadSmart couldn't find a microphone. You can type your answer instead.",
    );
    return;
  }

  const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  const mimeType = types.find((type) => MediaRecorder.isTypeSupported(type)) || "";
  const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
  const chunks = [];
  const started = Date.now();
  const timer = setInterval(() => {
    const seconds = Math.floor((Date.now() - started) / 1000);
    setRecordStatus(`Recording... ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`);
    if (seconds >= MAX_RECORDING_SECONDS) recorder.stop();
  }, 500);

  recorder.addEventListener("dataavailable", (event) => {
    if (event.data.size) chunks.push(event.data);
  });
  recorder.addEventListener("stop", async () => {
    clearInterval(timer);
    stream.getTracks().forEach((track) => track.stop());
    state.recorder = null;
    setRecordingUi(false);
    if (state.discardRecording) {
      state.discardRecording = false;
      setRecordStatus("");
      return;
    }
    const type = recorder.mimeType || mimeType || "audio/webm";
    await sendRecording(new Blob(chunks, { type }), type);
  });

  state.recorder = recorder;
  recorder.start();
  setRecordingUi(true);
  setRecordStatus("Recording... 0:00");
}

async function sendRecording(blob, type) {
  const card = $("#response-card");
  if (!blob.size) {
    setRecordStatus("");
    showError(card, "The recording was empty. Try again, or type your answer instead.");
    return;
  }
  const extension = type.includes("mp4") ? "mp4" : type.includes("ogg") ? "ogg" : "webm";
  const data = new FormData();
  data.append("audio", blob, `answer.${extension}`);
  setRecordStatus("Turning your words into text...");
  const recordButton = $("#record-button");
  recordButton.disabled = true;
  $("#submit-button").disabled = true;
  try {
    const { transcript } = await api("/speech/transcribe", { method: "POST", body: data });
    const textarea = $("#response-text");
    const existing = textarea.value.trim();
    textarea.value = existing ? `${existing} ${transcript}` : transcript;
    state.inputType = "spoken";
    $("#transcript-note").hidden = false;
    setRecordStatus("");
    textarea.focus();
  } catch (error) {
    setRecordStatus("");
    showError(card, error.message); // the message suggests typing instead
  } finally {
    recordButton.disabled = false;
    $("#submit-button").disabled = false;
  }
}

function stopRecordingWithoutSaving() {
  if (state.recorder && state.recorder.state === "recording") {
    state.discardRecording = true;
    state.recorder.stop();
  }
}

// --- Start up -----------------------------------------------------------------

async function route() {
  state.navigation += 1;
  stopRecordingWithoutSaving();
  const hash = location.hash;
  if (hash === "#/readers" || !state.reader) return showReaders();
  let match = hash.match(/^#\/session\/(\d+)$/);
  if (match) return openSession(Number(match[1]));
  match = hash.match(/^#\/review\/(\d+)(?:\/(\d+))?$/);
  if (match) return showReview(Number(match[1]), match[2] ? Number(match[2]) : null);
  if (hash === "#/work-on") return showWorkOn();
  match = hash.match(/^#\/study-guide\/(\d+)$/);
  if (match) return showStudyGuide(Number(match[1]));
  return showHome();
}

async function loadHealth() {
  const banner = $("#banner");
  try {
    state.health = await api("/health");
  } catch (error) {
    banner.textContent = error.message;
    banner.hidden = false;
    return;
  }
  if (state.health.ai_mode === "demo") {
    banner.textContent =
      "Demo mode: feedback is simulated, not real AI, and recording is off. Add an OpenAI API key to backend/.env to turn on AI feedback and speech-to-text.";
    banner.hidden = false;
  } else if (!state.health.ai_ready) {
    banner.textContent = "AI feedback isn't set up yet. Add OPENAI_API_KEY to backend/.env and restart ReadSmart.";
    banner.hidden = false;
  }
  if (!speechAvailable()) {
    $("#record-button").hidden = true;
    $("#response-hint").textContent = "Tell the main idea and the important details.";
  } else {
    $("#response-hint").textContent =
      "Tell the main idea and the important details. You can type, or press Record and say it out loud.";
  }
}

function init() {
  for (const tab of document.querySelectorAll(".tabs [role=tab]")) {
    tab.addEventListener("click", () => setAddMode(tab.dataset.mode));
  }
  $("#new-reader-form").addEventListener("submit", addReader);
  $("#grade-select").addEventListener("change", changeGrade);
  $("#new-reading-form").addEventListener("submit", addReading);
  $("#submit-button").addEventListener("click", submitResponse);
  $("#record-button").addEventListener("click", toggleRecording);
  $("#try-again-button").addEventListener("click", tryAgain);
  $("#next-button").addEventListener("click", goToNextSection);
  for (const button of document.querySelectorAll(".collapse-toggle")) {
    button.addEventListener("click", () => toggleCard(button.closest(".collapsible")));
  }
  $("#guide-download").addEventListener("click", downloadStudyGuide);
  $("#guide-print").addEventListener("click", () => window.print());

  const textarea = $("#response-text");
  textarea.addEventListener("input", () => {
    if (!textarea.value.trim()) {
      state.inputType = "typed";
      $("#transcript-note").hidden = true;
    }
  });
  textarea.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !textarea.readOnly) submitResponse();
  });

  window.addEventListener("hashchange", route);
  $("#loading").hidden = false;
  Promise.all([loadHealth(), loadReader()]).then(route);
}

init();
