// ReadSmart web interface. Plain JavaScript that talks to the FastAPI backend.
//
// Pages (switched with the part of the URL after #):
//   #/             home: add a reading, see saved readings
//   #/session/12   read session 12 one section at a time

const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
const MAX_RECORDING_SECONDS = 180;

const $ = (selector, root = document) => root.querySelector(selector);

const views = {
  home: $("#home-view"),
  reading: $("#reading-view"),
  done: $("#done-view"),
};

const state = {
  health: null,
  addMode: "paste",
  sessionId: null,
  section: null,
  inputType: "typed",
  recorder: null,
  discardRecording: false,
  navigation: 0,
};

// --- Talking to the backend --------------------------------------------------

async function api(path, options = {}) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("ReadSmart can't reach its server. Check that it is still running, then try again.");
  }
  if (response.status === 204) return null;
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(errorMessage(body, response.status));
  return body;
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

function isHeading(paragraph) {
  return paragraph.split(/\s+/).length <= 10 && !/[.!?…:;,"'”’)\]]$/.test(paragraph);
}

// --- Home ----------------------------------------------------------------------------

async function showHome() {
  show("home");
  showError(views.home, "");
  try {
    renderReadings(await api("/sessions"));
  } catch (error) {
    showError(views.home, error.message);
  }
}

function renderReadings(sessions) {
  const list = $("#reading-list");
  list.replaceChildren();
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
        finished
          ? session.total_sections === 1 ? "Finished" : `Finished all ${session.total_sections} sections`
          : `Section ${session.current_section_number} of ${session.total_sections}`,
      ),
    );

    let open;
    if (finished) {
      open = element("button", "Read again", "secondary");
      open.type = "button";
      open.addEventListener("click", () => startSession(session.document_id, open));
    } else {
      open = element("a", "Continue", "button primary");
      open.href = `#/session/${session.session_id}`;
    }

    const remove = element("button", "Delete", "link");
    remove.type = "button";
    remove.setAttribute("aria-label", `Delete ${session.document_title}`);
    remove.addEventListener("click", () => deleteReading(session));

    item.append(info, open, remove);
    list.append(item);
  }
  $("#no-readings").hidden = sessions.length > 0;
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

async function startSession(documentId, button) {
  const root = button.closest("section");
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
  showError(views.home, "");

  let request;
  if (state.addMode === "paste") {
    const text = $("#reading-text").value.trim();
    if (!text) return showError(views.home, "Paste or type a reading first.");
    request = () => postJson("/documents", { text, title: title || null });
  } else {
    const file = $("#reading-file").files[0];
    if (!file) return showError(views.home, "Choose a file first.");
    if (file.size > MAX_UPLOAD_BYTES) return showError(views.home, "That file is too big. The limit is 10 MB.");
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
    showError(views.home, error.message);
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
    history.replaceState(null, "", "#/");
    await showHome();
    showError(views.home, error.message);
  }
}

function renderSection(section) {
  state.section = section;
  show("reading");
  $("#document-title").textContent = section.document_title;
  $("#progress-label").textContent = `Section ${section.section_number} of ${section.total_sections}`;
  $("#progress-fill").style.width = `${((section.section_number - 1) / section.total_sections) * 100}%`;

  const passage = $("#passage");
  passage.replaceChildren();
  for (const paragraph of section.section_text.split(/\n{2,}/)) {
    passage.append(element(isHeading(paragraph) ? "h3" : "p", paragraph));
  }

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
  } catch (error) {
    showError(card, error.message); // the explanation stays in the box, so nothing is lost
  }
}

function showFeedback(feedback, suggestedNext, moveFocus) {
  const box = $("#feedback");
  $("[data-field=praise]", box).textContent = feedback.praise;
  fillList($("[data-field=understood]", box), feedback.understood, null);
  fillList(
    $("[data-field=corrections]", box),
    feedback.corrections,
    "Nothing to fix. Nice work!",
    (correction) => {
      const li = element("li", correction.correct_idea);
      if (correction.student_said) li.append(element("span", `You said: ${correction.student_said}`, "said"));
      return li;
    },
  );
  fillList($("[data-field=missed]", box), feedback.missed_details, "You didn't miss anything important.");
  $("[data-field=next]", box).textContent = feedback.next_step;

  // Highlight the button that matches the suggestion. Both choices stay available.
  const next = $("#next-button");
  const tryAgain = $("#try-again-button");
  const lastSection = state.section.section_number >= state.section.total_sections;
  if (suggestedNext === "try_again") {
    next.textContent = lastSection ? "Finish anyway" : "Move on anyway";
    next.className = "secondary";
    tryAgain.className = "primary";
    box.querySelector(".actions").append(next, tryAgain);
  } else {
    next.textContent = lastSection ? "Finish reading" : "Next section →";
    next.className = "primary";
    tryAgain.className = "secondary";
    box.querySelector(".actions").append(tryAgain, next);
  }

  $("#response-text").readOnly = true;
  $("#submit-button").hidden = true;
  $("#record-button").hidden = true;
  $("#transcript-note").hidden = true;
  showError(box, "");
  box.hidden = false;
  if (moveFocus) {
    const heading = $("h2", box);
    heading.focus({ preventScroll: true });
    box.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function fillList(list, items, emptyText, render = (item) => element("li", item)) {
  list.replaceChildren(...items.map(render));
  if (!items.length && emptyText) list.append(element("li", emptyText, "empty"));
  list.hidden = !list.children.length;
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
    const progress = await withBusy(button, "Loading...", () => api(`/sessions/${state.sessionId}/advance`, { method: "POST" }));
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
  showError(views.done, "");
  $("#read-again-button").onclick = (event) => startSession(progress.document_id, event.currentTarget);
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
  const match = location.hash.match(/^#\/session\/(\d+)$/);
  if (match) {
    await openSession(Number(match[1]));
  } else {
    await showHome();
  }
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
    $("#response-hint").textContent = "Tell the main idea and the important details. You can type, or press Record and say it out loud.";
  }
}

function init() {
  for (const tab of document.querySelectorAll(".tabs [role=tab]")) {
    tab.addEventListener("click", () => setAddMode(tab.dataset.mode));
  }
  $("#new-reading-form").addEventListener("submit", addReading);
  $("#submit-button").addEventListener("click", submitResponse);
  $("#record-button").addEventListener("click", toggleRecording);
  $("#try-again-button").addEventListener("click", tryAgain);
  $("#next-button").addEventListener("click", goToNextSection);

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
  loadHealth().then(route);
}

init();
