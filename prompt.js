// The Prompt page: the main prompt every new run starts with, and its earlier versions.
import { escapeHtml, fetchJson, formatDate, mountHeader, timeAgo } from "./common.js";
import { wordDiff } from "./prompt-diff.js";

mountHeader({ active: "prompt" });

const $ = (selector) => document.querySelector(selector);
const input = $("#mainPromptInput");
const note = $("#mainPromptNote");
const saveButton = $("#mainPromptSave");
const undoButton = $("#mainPromptUndo");
const status = $("#mainPromptStatus");

let versions = []; // newest first; the first is the main prompt
let openVersion = null;

const isChanged = () => input.value.trim() !== (versions[0]?.prompt || "");

function fitInput() {
  input.style.height = "auto";
  input.style.height = `${input.scrollHeight + input.offsetHeight - input.clientHeight}px`;
}

function renderEditor() {
  fitInput();
  saveButton.disabled = !isChanged();
  undoButton.hidden = !isChanged();
}

function runLinks(runs) {
  if (!runs.length) return "Not used by a run yet";
  return `Used by ${runs.map((run) =>
    `<a href="/run.html?id=${run.id}" title="${run.scored.toLocaleString()} stocks scored">#${run.id} ${escapeHtml(run.name)}</a>`).join(", ")}`;
}

// The version's full text, with what changed from the one before marked.
function versionText(index) {
  const previous = versions[index + 1];
  if (!previous) return escapeHtml(versions[index].prompt);
  return wordDiff(previous.prompt, versions[index].prompt).map(({ kind, text }) =>
    kind === "same" ? escapeHtml(text) : `<${kind === "added" ? "ins" : "del"}>${escapeHtml(text)}</${kind === "added" ? "ins" : "del"}>`).join("");
}

function renderVersions() {
  $("#promptVersions").innerHTML = versions.map((version, index) => {
    const isOpen = version.version === openVersion;
    return `<article class="prompt-version">
      <div class="prompt-version-head">
        <div>
          <strong>Version ${version.version}</strong>${index ? "" : ` <span class="prompt-version-current">Main</span>`}
          <span class="funds-aside" title="${escapeHtml(formatDate(version.created_at))}">${escapeHtml(timeAgo(version.created_at))}</span>
          ${version.note ? `<p>${escapeHtml(version.note)}</p>` : ""}
          <p class="prompt-version-runs">${runLinks(version.runs)}</p>
        </div>
        <div class="prompt-version-actions">
          <button class="table-action-button" type="button" data-open="${version.version}" aria-expanded="${isOpen}">${isOpen ? "Hide" : index < versions.length - 1 ? "Show changes" : "Show"}</button>
          ${index ? `<button class="table-action-button" type="button" data-restore="${version.version}">Use again</button>` : ""}
        </div>
      </div>
      ${isOpen ? `<div class="prompt-version-text">${versionText(index)}</div>` : ""}
    </article>`;
  }).join("") || `<p class="funds-intro">Nothing saved yet.</p>`;
}

function show(payload) {
  versions = payload.versions;
  const [main] = versions;
  $("#mainPromptLabel").textContent = main ? `Main prompt, version ${main.version}` : "Main prompt";
  input.value = main?.prompt || "";
  note.value = "";
  input.disabled = false;
  renderEditor();
  renderVersions();
}

async function save() {
  saveButton.disabled = true;
  status.textContent = "Saving...";
  try {
    const response = await fetch("/api/prompt", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt: input.value, note: note.value }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not save the prompt");
    show(payload);
    status.textContent = `Saved. New runs now start with version ${versions[0].version}.`;
  } catch (error) {
    status.textContent = error.message;
    saveButton.disabled = false;
  }
}

input.addEventListener("input", () => { status.textContent = ""; renderEditor(); });
saveButton.addEventListener("click", save);
undoButton.addEventListener("click", () => {
  input.value = versions[0]?.prompt || "";
  note.value = "";
  status.textContent = "";
  renderEditor();
});
$("#promptVersions").addEventListener("click", (event) => {
  const { open, restore } = event.target.closest("button")?.dataset || {};
  if (open) {
    openVersion = openVersion === Number(open) ? null : Number(open);
    renderVersions();
  }
  if (restore) {
    if (isChanged() && !window.confirm("Replace the changes you have not saved?")) return;
    input.value = versions.find((version) => version.version === Number(restore)).prompt;
    note.value = `Back to version ${restore}`;
    status.textContent = `Version ${restore} is in the box. Save to make it the main prompt.`;
    renderEditor();
    input.scrollIntoView({ block: "center" });
  }
});
window.addEventListener("resize", fitInput);
// Unlike the other pages this one doesn't reload itself after an update: that would lose edits.
window.addEventListener("beforeunload", (event) => { if (versions.length && isChanged()) event.preventDefault(); });

try {
  show(await fetchJson("/api/prompt"));
} catch (error) {
  status.textContent = error.message;
}
