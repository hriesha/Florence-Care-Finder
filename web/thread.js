// The thread: poll for messages, render bubbles, send texts.
const threadEl = document.getElementById("thread");
const LINK = /https?:\/\/\S+/g;
const LINK_LABELS = [["shortlist.html", "See the options"], ["draft.html", "Read the message"],
  ["checklist.html", "Open the checklist"]];
let family = null;
let shown = "";
let request = null;

function bubble(message) {
  const node = el("div", { class: `bubble ${message.direction}` });
  const links = message.body.match(LINK) || [];
  // A raw URL is noise in a text. Show the words, then each link as a tappable chip.
  node.append(message.body.replace(LINK, "").replace(/:\s*\n/g, ".\n").replace(/:\s*$/, ".").trim());
  for (const url of links) {
    const page = url.split("/").pop();
    const label = (LINK_LABELS.find(([name]) => page.startsWith(name)) || [null, "Open"])[1];
    node.append(el("a", { class: "chip", href: page }, `${label} ›`));
  }
  return node;
}

function render(messages) {
  const key = messages.map((m) => m.id).join();
  if (key === shown) return;
  shown = key;
  const atBottom = threadEl.scrollHeight - threadEl.scrollTop - threadEl.clientHeight < 80;
  threadEl.replaceChildren();
  let lastDay = "";
  for (const message of messages) {
    const day = when(message.received_at, false);
    if (day !== lastDay) threadEl.append(el("div", { class: "stamp" }, day));
    lastDay = day;
    threadEl.append(bubble(message));
  }
  const last = messages[messages.length - 1];
  if (last && last.direction === "in") {
    threadEl.append(el("div", { class: "typing", "aria-label": "Florence is typing" }, el("i"), el("i"), el("i")));
  }
  if (atBottom || (last && last.direction === "in")) threadEl.scrollTop = threadEl.scrollHeight;
}

const STATE_WORDS = {
  searching: "Searching", shortlisted: "Options shown, waiting for Dana to pick",
  drafted: "Draft waiting for Dana's yes", approved: "Approved", sent: "Sent",
  awaiting_reply: "Sent, waiting for the office", booked: "Booked", closed: "Closed", parked: "Set aside by Dana",
};

async function refresh() {
  try {
    render(await api(`/messages?family_id=${family.id}`));
    request = await api(`/families/${family.id}/care-request`);
    document.getElementById("state").textContent = request
      ? `Current request: ${STATE_WORDS[request.state] || request.state}` : "No request yet.";
    const health = await api("/health");
    const warn = document.getElementById("setup");
    warn.hidden = !health.setup_problem;
    warn.textContent = health.setup_problem ? `Setup problem: ${health.setup_problem}. Florence can't reply until it's fixed.` : "";
    const waiting = request && request.state === "awaiting_reply";
    for (const id of ["booked", "declined", "skip"]) document.getElementById(id).disabled = !waiting;
  } catch (error) {
    document.getElementById("state").textContent = "Can't reach the API on port 8000.";
  }
}

document.getElementById("composer").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = document.getElementById("text");
  const body = input.value.trim();
  if (!body || !family) return;
  input.value = "";
  await post("/messages", { family_id: family.id, body });
  refresh();
});

async function demo(action, done) {
  const note = document.getElementById("note");
  try {
    await action();
    note.textContent = done;
  } catch (error) {
    note.textContent = "That didn't work: " + error.message;
  }
  refresh();
}

document.getElementById("booked").addEventListener("click", () => demo(
  () => post(`/care-requests/${request.id}/office-reply`,
    { body: "We can see Sam next Thursday at 2:00 pm. Please bring his recent X-rays.", outcome: "booked" }),
  "The office's reply was passed to Dana."));
document.getElementById("declined").addEventListener("click", () => demo(
  () => post(`/care-requests/${request.id}/office-reply`,
    { body: "Sorry, we aren't taking new patients right now.", outcome: "declined" }),
  "The office's reply was passed to Dana."));
document.getElementById("skip").addEventListener("click", () => demo(
  () => post(`/care-requests/${request.id}/skip-to-check-in`, {}),
  "Ran the follow-up worker as of the check-in time."));

(async () => {
  try {
    family = await dana();
  } catch (error) {
    threadEl.append(el("p", { class: "empty" }, "Can't reach the API on port 8000. Run make dev."));
    return;
  }
  await refresh();
  threadEl.scrollTop = threadEl.scrollHeight;
  setInterval(refresh, 1000);
})();

// Start over: wipes the thread back to sign-up. Asks for a second click, since it can't be undone.
const resetButton = document.getElementById("reset");
let resetArmed = false;
resetButton.addEventListener("click", async () => {
  if (!resetArmed) {
    resetArmed = true;
    resetButton.textContent = "Click again to wipe this thread";
    setTimeout(() => { resetArmed = false; resetButton.textContent = "Start over"; }, 4000);
    return;
  }
  resetButton.disabled = true;
  resetButton.textContent = "Starting over…";
  try {
    await post("/demo/reset", {});
    location.reload();
  } catch (error) {
    resetButton.disabled = false;
    resetButton.textContent = "Start over";
    document.getElementById("note").textContent = "That didn't work: " + error.message;
  }
});
