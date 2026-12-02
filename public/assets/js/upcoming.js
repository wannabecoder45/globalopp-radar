// "Coming up": visa rules, recurring schemes and PhD funding to watch, plus recently closed listings.
// Data: data/watchlist.json (checked daily by the pipeline) and data/archive.json (listings that closed).
import { $, esc, safeUrl, ago, fmtDate, CAT } from "./util.js";
import { state } from "./store.js";

const BASE = (window.GOR && window.GOR.dataBase) || "data/";
let cache = null;

async function load() {
  if (cache) return cache;
  const get = (f) => fetch(`${BASE}${f}?v=${Date.parse(state.generatedAt || "") || Date.now()}`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const [watch, archive] = await Promise.all([get("watchlist.json"), get("archive.json")]);
  cache = { watch, archive };
  return cache;
}

const STATUS = {
  open: ["ok", "Open now"],
  closed: ["muted", "Closed for now"],
  unknown: ["muted", "Check the page"],
  error: ["bad", "Couldn't check"],
  ok: ["ok", "Checked"],
};
const recent = (iso, days) => iso && Date.now() - Date.parse(iso) < days * 864e5;

function visaRow(v) {
  const changed = recent(v.changed_at, 30);
  const when = v.updated_at ? `Last changed ${fmtDate(v.updated_at)}` : v.changed_at ? `Changed ${ago(v.changed_at)}` : "No change seen yet";
  return `<li class="up ${changed ? "hot" : ""}">
    <div><a href="${esc(safeUrl(v.url || ""))}" target="_blank" rel="noopener">${esc(v.name)}</a> <span class="cc">${esc(v.country || "")}</span>
      <p>${esc(v.why || "")}</p>
      ${v.note ? `<p class="note">Latest change: ${esc(v.note)}</p>` : ""}
      ${v.status === "error" ? `<p class="note">Couldn't check: ${esc(v.error || "")}</p>` : ""}</div>
    <span class="when">${changed ? '<b class="vchip ok">Changed recently</b> ' : ""}${esc(when)}</span></li>`;
}

function progRow(p) {
  const [cls, label] = STATUS[p.status] || STATUS.unknown;
  const changed = recent(p.changed_at, 14);
  return `<li class="up ${p.status === "open" ? "hot" : ""}">
    <div><a href="${esc(safeUrl(p.url || ""))}" target="_blank" rel="noopener">${esc(p.name)}</a> <span class="cc">${esc(p.org || "")} · ${esc(p.type || "")}</span>
      <p>${esc(p.why || "")}</p>
      ${p.evidence ? `<p class="note">“${esc(p.evidence)}”</p>` : ""}</div>
    <span class="when"><b class="vchip ${cls}">${esc(label)}</b>${changed ? ' <b class="vchip ok">Page changed</b>' : ""}</span></li>`;
}

function archiveRow(a) {
  const cat = a.fellowship && a.category === "job" ? "Fellowship" : CAT[a.category]?.label || a.category;
  return `<li class="up"><div><a href="${esc(safeUrl(a.url || ""))}" target="_blank" rel="noopener">${esc(a.title)}</a> <span class="cc">${esc(a.org || "")} · ${esc(cat)}</span></div>
    <span class="when">Open ${esc(fmtDate(a.first_seen))} to ${esc(fmtDate(a.last_seen))}</span></li>`;
}

export async function renderUpcoming() {
  const { watch, archive } = await load();
  const el = $("#upcoming");
  if (!watch) {
    el.innerHTML = `<p class="hint">The first daily check hasn't run yet. It appears after the next update.</p>`;
    return;
  }
  const order = { open: 0, unknown: 1, closed: 2, error: 3 };
  const progs = [...(watch.programmes || [])].sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9));
  const wanted = (a) => a.category === "internship" || a.category === "phd" || a.fellowship || /graduate|trainee|scheme|fellow/i.test(a.title || "");
  const closed = (archive?.items || []).filter(wanted).sort((a, b) => (b.fit ?? 0) - (a.fit ?? 0) || (b.last_seen || "").localeCompare(a.last_seen || "")).slice(0, 25);
  el.innerHTML = `
    <section class="sec"><h3>Visa rules to watch</h3>
      <p class="hint">Official pages that decide whether you can take a job. Gov.uk pages show the date and note of their latest change; Dutch pages are compared with yesterday's copy.</p>
      <ul class="uplist">${(watch.visa || []).map(visaRow).join("")}</ul></section>
    <section class="sec"><h3>Schemes, fellowships and PhD funding</h3>
      <p class="hint">Each page is read every day: "Open now" means the page says applications are open; "Page changed" means its text changed in the last two weeks.</p>
      <ul class="uplist">${progs.map(progRow).join("")}</ul></section>
    <section class="sec"><h3>Recently closed: watch for the next round</h3>
      <p class="hint">Internships, fellowships, schemes and PhDs the radar saw that have since closed. Recurring ones usually open again around the same time next year.</p>
      ${closed.length ? `<ul class="uplist">${closed.map(archiveRow).join("")}</ul>` : `<p class="hint">Nothing yet: this builds up as listings close.</p>`}</section>
    <p class="hint">Last checked ${esc(ago(watch.checked_at))}. To watch another page, add it to pipeline/watchlist.json.</p>`;
}
