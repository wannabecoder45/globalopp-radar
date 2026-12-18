// Cmd/Ctrl+K command palette: jump to any listing, organisation, view or action.
import { $, esc, CAT, emit } from "./util.js?v=routes1";
import { state } from "./store.js?v=routes1";
import { setFilter, resetFilters, TRACKS } from "./filters.js?v=routes1";
import { openDrawer } from "./drawer.js?v=routes1";

let items = [], sel = 0, actions = {};

export function initPalette(acts) {
  actions = acts;
  $("#palInput").addEventListener("input", renderPalette);
  $("#palette").addEventListener("click", (e) => {
    if (e.target === $("#palette")) return closePalette();
    const li = e.target.closest("li[data-i]"); if (li) run(+li.dataset.i);
  });
  $("#palInput").addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); moveSel(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); moveSel(-1); }
    else if (e.key === "Enter") { e.preventDefault(); run(sel); }
  });
}

export const paletteOpen = () => !$("#palette").hidden;
export function openPalette() { $("#palette").hidden = false; $("#palInput").value = ""; renderPalette(); $("#palInput").focus(); }
export function closePalette() { $("#palette").hidden = true; }

function commands() {
  const go = (v) => () => { location.hash = v; };
  const cat = (c, extra = {}) => () => { location.hash = "radar"; resetFilters(); setFilter({ cat: c, ...extra }); };
  return [
    { l: "Go to Opportunity Radar", s: "View", go: go("radar") }, { l: "Go to Who to Approach", s: "View", go: go("approach") },
    { l: "Go to My Tracker", s: "View", go: go("tracker") },
    { l: "Show internships", s: "Filter", go: cat("internship") }, { l: "Show jobs", s: "Filter", go: cat("job") },
    { l: "Show PhDs", s: "Filter", go: cat("phd") }, { l: "Show fellowships", s: "Filter", go: cat("fellowship") },
    { l: "Show data journalism", s: "Subject", go: cat("all", { topic: "data-journalism" }) },
    { l: "Show OSINT and investigations", s: "Subject", go: cat("all", { topic: "osint" }) },
    { l: "Show data analyst roles", s: "Subject", go: cat("all", { topic: "data-analyst" }) },
    { l: "Show adverts offering sponsorship", s: "Filter", go: cat("all", { evidence: "offered" }) },
    { l: "Show UK jobs with 20 hours or less stated", s: "Filter", go: cat("all", { evidence: "uk-hours" }) },
    ...Object.entries(TRACKS).map(([track, entry]) => ({ l: "Show " + entry.label.toLowerCase(), s: "Filter", go: cat("all", { track }) })),
    { l: "Show remote internships", s: "Filter", go: cat("internship", { wfh: true }) },
    { l: "Show internships that fit Student visa hours (20 a week)", s: "Filter", go: cat("internship", { evidence: "uk-hours" }) },
    { l: "Show multiple sponsorship or funding signals", s: "Filter", go: () => { location.hash = "radar"; setFilter({ who: "confirmed" }); } },
    { l: "Show what closes in the next 7 days", s: "Filter", go: () => { location.hash = "radar"; setFilter({ closing: "7d", sort: "closing" }); } },
    { l: "Show source health (which feeds worked)", s: "View", go: () => emit("health") },
    { l: "Show everything, including sponsorship not stated", s: "Filter", go: () => { location.hash = "radar"; setFilter({ who: "all" }); } },
    { l: "Coming up: fellowships, PhD funding, schemes and visa rules to watch", s: "View", go: () => { location.hash = "upcoming"; } },
    { l: "Show strong matches for me", s: "Filter", go: () => { location.hash = "radar"; setFilter({ strong: true, sort: "best" }); } },
    { l: "Hide jobs below the visa pay threshold", s: "Filter", go: () => { location.hash = "radar"; setFilter({ visa: ["meets", "lower-rate", "depends", "unknown"] }); } },
    { l: "Show roles posted in the last 24 hours", s: "Filter", go: () => { location.hash = "radar"; setFilter({ posted: "24h" }); } },
    { l: "Clear all filters", s: "Filter", go: () => { location.hash = "radar"; resetFilters(); } },
    { l: "Switch light / dark theme", s: "Action", go: actions.theme }, { l: "Export tracker as CSV", s: "Action", go: () => { location.hash = "tracker"; setTimeout(() => $("#exportCsv").click(), 50); } },
    { l: "Keyboard shortcuts", s: "Help", go: () => $("#keys").showModal() },
  ];
}

function renderPalette() {
  const q = $("#palInput").value.trim().toLowerCase();
  const cmds = commands().filter((c) => !q || c.l.toLowerCase().includes(q));
  let listings = [];
  if (q) {
    const terms = q.split(/\s+/);
    listings = state.items.filter((it) => { const h = `${it.title} ${it.org} ${it.location}`.toLowerCase(); return terms.every((t) => h.includes(t)); })
      .slice(0, 30).map((it) => ({ l: it.title, s: `${CAT[it.category]?.label} · ${it.org}`, go: () => openDrawer(it) }));
    const orgs = [...new Set(state.items.filter((it) => it.org.toLowerCase().includes(q)).map((it) => it.org))].slice(0, 5)
      .map((o) => ({ l: `All roles at ${o}`, s: "Organisation", go: () => { location.hash = "radar"; resetFilters(); $("#q").value = o; setFilter({ q: o }); } }));
    listings = [...orgs, ...listings];
  }
  items = [...listings, ...cmds];
  sel = 0;
  $("#palList").innerHTML = items.length ? items.map((x, i) => `<li role="option" data-i="${i}" aria-selected="${i === sel}"><span>${esc(x.l)}</span><small>${esc(x.s)}</small></li>`).join("") : `<li class="grp">No matches</li>`;
}

function moveSel(d) {
  sel = Math.max(0, Math.min(items.length - 1, sel + d));
  [...$("#palList").children].forEach((li, i) => li.setAttribute("aria-selected", i === sel));
  $("#palList").children[sel]?.scrollIntoView({ block: "nearest" });
}
function run(i) { const x = items[i]; if (!x) return; closePalette(); x.go(); }
