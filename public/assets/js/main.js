// Boot: theme, routing, live "updated" indicator, periodic refresh and global keyboard shortcuts.
import { $, $$, ago, toast, esc, on } from "./util.js?v=dec23d";
import { state, loadData } from "./store.js?v=dec23d";
import { baseTotal } from "./filters.js?v=dec23d";
import { initRadar, render, move, openCurrent, saveCurrent } from "./radar.js?v=dec23d";
import { initDrawer, closeAll, drawerOpen } from "./drawer.js?v=dec23d";
import { initApproach, renderApproach } from "./approach.js?v=dec23d";
import { initTracker, renderTracker } from "./tracker.js?v=dec23d";
import { renderUpcoming } from "./upcoming.js?v=dec23d";
import { initPalette, openPalette, closePalette, paletteOpen } from "./palette.js?v=dec23d";

const VIEWS = ["radar", "upcoming", "approach", "tracker"];

function theme() {
  const root = document.documentElement;
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
  try { localStorage.setItem("gor.theme", root.dataset.theme); } catch { /* ignore */ }
  themeIcon();
}
function themeIcon() {
  const root = document.documentElement;
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  $("#themeBtn use").setAttribute("href", dark ? "#i-sun" : "#i-moon");
  $("#themeBtn").setAttribute("aria-label", dark ? "Switch to light theme" : "Switch to dark theme");
}

function route() {
  const v = VIEWS.includes(location.hash.slice(1)) ? location.hash.slice(1) : "radar";
  VIEWS.forEach((x) => $(`#view-${x}`).classList.toggle("on", x === v));
  $$(".tabs a").forEach((a) => a.setAttribute("aria-current", a.dataset.view === v ? "page" : "false"));
  if (v === "approach") renderApproach();
  if (v === "tracker") renderTracker();
  if (v === "upcoming") renderUpcoming();
  closeAll();
}

function live() {
  if (!state.generatedAt) return;
  const mins = (Date.now() - Date.parse(state.generatedAt)) / 60000;
  $("#liveText").innerHTML = `<span class="lv-a">Updated </span>${ago(state.generatedAt)}<span class="lv-b"> · ${baseTotal(state.items).toLocaleString("en-GB")} live</span>`;   // the same total as the unfiltered list
  $("#live").classList.toggle("stale", mins > 150);
  $("#live").title = mins > 150 ? "The hourly update hasn't run for a while. Check the Actions tab on GitHub." : `Data generated ${new Date(state.generatedAt).toLocaleString("en-GB")}`;
  const s = state.stats;
  if (s) {
    const src = (s.sources || []).filter((x) => x.status !== "off");
    const failed = src.filter((x) => !x.ok).length, needKey = src.filter((x) => x.status === "disabled").length;
    const working = src.filter((x) => x.status === "ok").length;
    const waiting = src.filter((x) => x.status === "scheduled").length;
    const b = s.board_scan;
    $("#footStats").textContent = `${working} sources working this run` +
      (waiting ? ` · ${waiting} scheduled` : "") + (failed ? ` · ${failed} failed` : "") + (needKey ? ` · ${needKey} need a key` : "") +
      (b?.configured ? ` · ${b.responded}/${b.attempted} employer boards responded · ${b.configured.toLocaleString("en-GB")} in rotation` : "") +
      ` · ${s.new_this_run} new`;
  }
}

const H_ORDER = { failed: 0, disabled: 1, scheduled: 2, ok: 3, off: 4 };
const H_LABEL = { failed: "Failed", disabled: "Needs a free key", scheduled: "Scheduled for another run", ok: "Working", off: "Switched off" };
function openHealth() {
  const s = state.stats;
  if (!s) return;
  const src = (s.sources || []).map((x) => ({ ...x, st: x.status || (x.ok ? "ok" : "failed") }))
    .sort((a, b) => (H_ORDER[a.st] ?? 9) - (H_ORDER[b.st] ?? 9) || a.name.localeCompare(b.name));
  $("#healthSum").textContent = `Last run ${ago(s.generated_at)}, took ${s.run_seconds}s: ${s.total.toLocaleString("en-GB")} listings, including ${state.items.filter((it) => it.long_shot).length.toLocaleString("en-GB")} US jobs with no visa offer that stay hidden, ${s.new_this_run} new. Failed sources keep their earlier listings until they recover.`;
  const b = s.board_scan;
  $("#boardSummary").textContent = b?.configured
    ? `Employer boards · ${b.visited.toLocaleString("en-GB")} of ${b.configured.toLocaleString("en-GB")} checked so far. ${b.last_ok.toLocaleString("en-GB")} responded on their latest check. This run checked ${b.attempted}, with ${b.failed} failures and ${b.matched} matches before duplicate removal.`
    : "";
  $("#healthList").innerHTML = src.map((x) => `<div class="hrow ${esc(x.st)}"><span class="hdot" aria-hidden="true"></span><div><b>${esc(x.name)}</b>` +
    `<small>${esc(x.type)} · ${esc(H_LABEL[x.st] || x.st)}${x.st === "ok" || x.st === "scheduled" ? ` · ${x.count.toLocaleString("en-GB")} ${x.type === "register" ? "organisations" : x.count === 1 ? "listing" : "listings"}` : ""}</small>` +
    `${x.error ? `<p>${esc(x.error)}</p>` : ""}</div></div>`).join("");
  $("#health").showModal();
}

async function refresh(first = false) {
  try {
    const changed = await loadData();
    if (first || changed) { render(); if (location.hash === "#approach") renderApproach(); if (!first) toast("New listings loaded"); }
    live();
  } catch (e) {
    if (first) $("#list").innerHTML = `<div class="empty"><h3>No data yet</h3><p>Run the "Hourly sync" workflow once on GitHub, or check that config.js points at your data folder.</p></div>`;
    $("#liveText").textContent = "Data unavailable";
    $("#live").classList.add("stale");
  }
}

function keys(e) {
  const typing = e.target.closest("input, textarea, select, [contenteditable]");
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); paletteOpen() ? closePalette() : openPalette(); return; }
  if (e.key === "Escape") { if (paletteOpen()) closePalette(); else if (drawerOpen() || $("#filters").classList.contains("open")) closeAll(); else if (typing) e.target.blur(); return; }
  if (typing || paletteOpen() || e.metaKey || e.ctrlKey || e.altKey) return;
  const onRadar = $("#view-radar").classList.contains("on");
  if (e.key === "/") { e.preventDefault(); location.hash = "radar"; $("#q").focus(); return; }
  if (e.key === "?") { $("#keys").showModal(); return; }
  if (!onRadar || drawerOpen()) { if (drawerOpen() && e.key.toLowerCase() === "s") saveCurrent(); return; }
  const k = e.key.toLowerCase();
  if (k === "j" || e.key === "ArrowDown" && e.target.closest(".row")) { e.preventDefault(); move(1); }
  else if (k === "k" || e.key === "ArrowUp" && e.target.closest(".row")) { e.preventDefault(); move(-1); }
  else if (e.key === "Enter") { openCurrent(); }
  else if (k === "s") { saveCurrent(); }
}

async function boot() {
  themeIcon();
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", themeIcon);
  $("#themeBtn").addEventListener("click", theme);
  $("#cmdkBtn").addEventListener("click", openPalette);
  $("#footStats").addEventListener("click", openHealth);
  on("health", openHealth);
  initDrawer(); initRadar(); initApproach(); initTracker(); initPalette({ theme });
  document.addEventListener("keydown", keys);
  window.addEventListener("hashchange", route);
  route();
  await refresh(true);
  setInterval(live, 30000);
  setInterval(() => refresh(false), ((window.GOR && window.GOR.refreshMinutes) || 10) * 60000);
  // remember this visit so the next one can mark listings as New
  setTimeout(() => { try { localStorage.setItem("gor.lastVisit", state.generatedAt || new Date().toISOString()); } catch { /* ignore */ } }, 8000);
}
boot();
