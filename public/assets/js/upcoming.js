// "Coming up": fellowships and PhD funding with their deadlines and opening dates, training schemes, visa rules,
// and recently closed listings. Data: data/watchlist.json (official pages read daily) and data/archive.json.
import { $, esc, safeUrl, ago, fmtDate, daysLeft, CAT } from "./util.js";
import { state } from "./store.js";

const BASE = (window.GOR && window.GOR.dataBase) || "data/";
let cache = null;
let cacheKey = null;

async function load() {
  if (cache && cacheKey === state.generatedAt) return cache;
  const generation = state.generatedAt;
  const get = (f) => fetch(`${BASE}${f}?v=${Date.parse(state.generatedAt || "") || Date.now()}`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const [watch, archive] = await Promise.all([get("watchlist.json"), get("archive.json")]);
  cache = { watch, archive };
  cacheKey = generation;
  return cache;
}

const recent = (iso, days) => iso && Date.now() - Date.parse(iso) < days * 864e5;
const ORDER = { open: 0, upcoming: 1, unknown: 2, closed: 3, error: 4 };

function status(p) {
  // [chip class, chip text, line under the name]
  const dl = daysLeft(p.deadline);
  if (p.status === "open") {
    if (dl !== null && dl >= 0) return ["ok", dl <= 14 ? `Open · closes in ${dl}d` : "Open now", `Deadline ${fmtDate(p.deadline)}`];
    return ["ok", "Open now", "No deadline on the page: apply early"];
  }
  if (p.status === "upcoming") return ["likely", p.opens ? `Opens ${p.opens}` : "Opening soon", p.deadline ? `Deadline ${fmtDate(p.deadline)}` : p.last_deadline ? `Last deadline ${fmtDate(p.last_deadline)}` : ""];
  if (p.status === "closed") return ["muted", "Closed for now", p.last_deadline ? `Last round closed ${fmtDate(p.last_deadline)}: expect the next one around then` : p.opens ? `Next round opens ${p.opens}` : ""];
  if (p.status === "error") return ["bad", "Couldn't check", p.error || ""];
  return ["muted", "Check the page", p.last_deadline ? `Last deadline seen ${fmtDate(p.last_deadline)}` : ""];
}

function progRow(p) {
  const [cls, label, line] = status(p);
  const changed = recent(p.changed_at, 14);
  return `<li class="up ${p.status === "open" ? "hot" : ""}">
    <div><a href="${esc(safeUrl(p.url || ""))}" target="_blank" rel="noopener">${esc(p.name)}</a> <span class="cc">${esc(p.org || "")}${p.location ? ` · ${esc(p.location)}` : ""}</span>
      <p>${esc(p.why || "")}</p>
      ${line ? `<p class="note"><b>${esc(line)}</b></p>` : ""}
      ${p.evidence ? `<p class="note">“${esc(p.evidence)}”</p>` : ""}</div>
    <span class="when"><b class="vchip ${cls}">${esc(label)}</b>${changed ? ' <b class="vchip ok">Page changed</b>' : ""}</span></li>`;
}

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

function archiveRow(a) {
  const cat = a.fellowship && a.category === "job" ? "Fellowship" : CAT[a.category]?.label || a.category;
  return `<li class="up"><div><a href="${esc(safeUrl(a.url || ""))}" target="_blank" rel="noopener">${esc(a.title)}</a> <span class="cc">${esc(a.org || "")} · ${esc(cat)}</span></div>
    <span class="when">Open ${esc(fmtDate(a.first_seen))} to ${esc(fmtDate(a.last_seen))}</span></li>`;
}

const byStatus = (a, b) => (ORDER[a.status] ?? 9) - (ORDER[b.status] ?? 9) || (a.deadline || "9999").localeCompare(b.deadline || "9999") || (a.name || "").localeCompare(b.name || "");

export async function renderUpcoming() {
  const { watch, archive } = await load();
  const el = $("#upcoming");
  if (!watch) {
    el.innerHTML = `<p class="hint">The first daily check hasn't run yet. It appears after the next update.</p>`;
    return;
  }
  const progs = (watch.programmes || []).filter((p) => p.funding_or_visa);
  const group = (g, fallback) => progs.filter((p) => (p.group || fallback(p)) === g).sort(byStatus);
  const legacy = (p) => (p.type === "fellowship" ? "Fellowships" : p.type === "phd" ? "PhD funding" : "Training schemes");
  const fellows = group("Fellowships", legacy), phd = group("PhD funding", legacy);
  const schemes = progs.filter((p) => !["Fellowships", "PhD funding"].includes(p.group || legacy(p))).sort(byStatus);
  const nOpen = fellows.filter((p) => p.status === "open").length, nSoon = fellows.filter((p) => p.status === "upcoming").length;
  const wanted = (a) => a.category === "internship" || a.category === "phd" || a.category === "fellowship" || a.fellowship || /graduate|trainee|scheme|fellow/i.test(a.title || "");
  const closed = (archive?.items || []).filter((p) => p.funding_or_visa && wanted(p)).sort((a, b) => (b.fit ?? 0) - (a.fit ?? 0) || (b.last_seen || "").localeCompare(a.last_seen || "")).slice(0, 25);
  const sec = (title, hint, list, row) => `<section class="sec"><h3>${title}</h3><p class="hint">${hint}</p>${list.length ? `<ul class="uplist">${list.map(row).join("")}</ul>` : `<p class="hint">Nothing here yet.</p>`}</section>`;
  el.innerHTML = `
    <p class="upsum"><b>${nOpen}</b> ${nOpen === 1 ? "fellowship is" : "fellowships are"} open now and <b>${nSoon}</b> ${nSoon === 1 ? "opens" : "open"} soon. Open ones also appear under Fellowships on the radar.</p>
    ${sec("Fellowships", "Each official page is read every day for its deadline, its opening date and wording such as “applications are open”. Dates come from the page itself.", fellows, progRow)}
    ${sec("PhD funding for you", "Studentships and scholarships open to Indian and international students.", phd, progRow)}
    ${sec("Training schemes and pages to browse", "Recurring schemes and boards that post fellowships and grants.", schemes, progRow)}
    ${sec("Visa rules to watch", "Official pages that decide whether you can take a job. Gov.uk pages show the date and note of their latest change; Dutch pages are compared with yesterday's copy.", watch.visa || [], visaRow)}
    <section class="sec"><h3>Recently closed: watch for the next round</h3>
      <p class="hint">Internships, fellowships, schemes and PhDs the radar saw that have since closed. Recurring ones usually open again around the same time next year.</p>
      ${closed.length ? `<ul class="uplist">${closed.map(archiveRow).join("")}</ul>` : `<p class="hint">Nothing yet: this builds up as listings close.</p>`}</section>
    <p class="hint">Last checked ${esc(ago(watch.checked_at))}. To watch another page, add it to pipeline/watchlist.json.</p>`;
}
