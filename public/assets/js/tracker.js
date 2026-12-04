// My Tracker: a four-stage board kept in localStorage, with notes and CSV export.
import { $, esc, flag, csv, download, toast, on, fmtDate, badgeLabel } from "./util.js?v=labels1";
import { tracker, STAGES, state } from "./store.js?v=labels1";
import { openDrawer } from "./drawer.js?v=labels1";

export function initTracker() {
  const board = $("#board");
  board.addEventListener("dragstart", (e) => { const c = e.target.closest(".tcard"); if (c) e.dataTransfer.setData("text/plain", c.dataset.id); });
  board.addEventListener("dragover", (e) => { const col = e.target.closest(".col"); if (col) { e.preventDefault(); col.classList.add("over"); } });
  board.addEventListener("dragleave", (e) => e.target.closest(".col")?.classList.remove("over"));
  board.addEventListener("drop", (e) => { const col = e.target.closest(".col"); if (!col) return; e.preventDefault(); tracker.move(e.dataTransfer.getData("text/plain"), col.dataset.stage); });
  board.addEventListener("change", (e) => {
    const s = e.target.closest("[data-move]"); if (!s) return;
    if (s.value === "__remove") { tracker.remove(s.dataset.move); toast("Removed"); } else tracker.move(s.dataset.move, s.value);
  });
  board.addEventListener("input", (e) => { const n = e.target.closest("[data-note]"); if (n) tracker.note(n.dataset.note, n.value); });
  board.addEventListener("click", (e) => {
    const t = e.target.closest("[data-open]"); if (!t) return;
    const it = state.byId.get(t.dataset.open);
    if (it) openDrawer(it); else toast("This listing has closed or left the feed; its saved details are kept here");
  });
  $("#exportCsv").addEventListener("click", exportCsv);
  on("tracker:change", () => { renderTracker(); count(); });
  count();
}

function count() { const n = Object.keys(tracker.all()).length; $("#trackCount").textContent = n || ""; }

export function renderTracker() {
  const all = Object.entries(tracker.all());
  $("#board").innerHTML = STAGES.map((st) => {
    const cards = all.filter(([, v]) => v.stage === st).sort((a, b) => (b[1].saved_at || "").localeCompare(a[1].saved_at || ""));
    return `<section class="col" data-stage="${st}" aria-label="${st}"><h2>${st}<span class="count">${cards.length || ""}</span></h2>
      ${cards.map(([id, v]) => `<div class="tcard" draggable="true" data-id="${esc(id)}">
        <h3><button class="link" style="font-size:14px;font-weight:600;color:var(--ink);text-align:left" data-open="${esc(id)}">${esc(v.snap?.title)}</button></h3>
        <div class="meta"><span class="org">${esc(v.snap?.org)}</span><span>${flag(v.snap?.country)} ${esc(v.snap?.location || "")}</span>${v.snap?.deadline ? `<span>Closes ${esc(fmtDate(v.snap.deadline))}</span>` : ""}</div>
        <div class="tools"><select class="select" data-move="${esc(id)}" aria-label="Stage">${STAGES.map((s) => `<option ${s === st ? "selected" : ""}>${s}</option>`).join("")}<option value="__remove">Remove</option></select></div>
        <textarea class="input" data-note="${esc(id)}" placeholder="Notes: contacts, dates, follow-ups" aria-label="Notes">${esc(v.notes || "")}</textarea></div>`).join("") || `<p class="hint" style="padding:4px">Nothing here yet.</p>`}</section>`;
  }).join("");
  if (!all.length) $("#board").insertAdjacentHTML("afterbegin", `<p class="hint" style="grid-column:1/-1;margin:0">Save roles with the bookmark icon or the S key, then move them along as you go.</p>`);
}

function exportCsv() {
  const rows = [["Stage", "Title", "Organization", "Category", "Location", "Country", "Sponsorship / funding evidence", "Salary", "Deadline", "Apply URL", "Notes", "Saved at"]];
  for (const [id, v] of Object.entries(tracker.all())) {
    const s = v.snap || {};
    rows.push([v.stage, s.title, s.org, s.category, s.location, s.country, state.byId.has(id) ? badgeLabel(state.byId.get(id)) : s.evidenceLabel || "Check original advert", s.salary, s.deadline, s.url, v.notes, v.saved_at]);
  }
  if (rows.length === 1) { toast("Nothing to export yet"); return; }
  download(`globalopp-tracker-${new Date().toISOString().slice(0, 10)}.csv`, csv(rows));
  toast(`Exported ${rows.length - 1} roles`);
}
