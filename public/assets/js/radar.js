// Opportunity Radar: category pills, "who can apply", facet filters, active-filter chips, the listing feed and keyboard selection.
import { $, $$, esc, ago, flag, initials, CAT, on, toast, daysLeft, fmtShort, badgeLabel, badgeClass, copy } from "./util.js?v=dec23d";
import { state, tracker } from "./store.js?v=dec23d";
import { F, WHO, TRACKS, CATEGORY_RESET, TOPICS, FOCUS_TOPICS, EVIDENCE, LOC, LOC_TAIL, LEGACY_LOC, ROLES, VISA, HOURS, POSTED, CLOSING, SORTS, locs, roleOf, setFilter, resetFilters, toggleIn, apply, count, matches,
  facetCounts, activeCount, activeChips, suggestions, hiddenLongShot, QUICK, dismissed, picks, nothingChosen } from "./filters.js?v=dec23d";
import { openDrawer } from "./drawer.js?v=dec23d";

const PAGE = 60;
let rows = [], shown = 0, sel = -1, lastSeenCutoff = 0;
const n = (x) => (x || 0).toLocaleString("en-GB");

export function initRadar() {
  lastSeenCutoff = Date.parse(localStorage.getItem("gor.lastVisit") || "") || 0;
  $("#sort").innerHTML = Object.entries(SORTS).map(([k, l]) => `<option value="${k}">${l}</option>`).join("");
  $("#q").value = F.q;
  if (matchMedia("(max-width: 720px)").matches) $("#q").placeholder = "Search roles or employers";
  $("#sort").value = F.sort;
  $("#q").addEventListener("input", (e) => { clearTimeout(initRadar._t); initRadar._t = setTimeout(() => setFilter({ q: e.target.value.trim() }), 120); });
  $("#sort").addEventListener("change", (e) => setFilter({ sort: e.target.value }));
  $("#clearFilters").addEventListener("click", clearAll);
  $("#clearFilters2")?.addEventListener("click", clearAll);
  $("#openFilters").addEventListener("click", () => toggleSheet(true));
  $("#closeFilters").addEventListener("click", () => toggleSheet(false));
  $("#applyFilters").addEventListener("click", () => toggleSheet(false));
  $("#shortcutsBtn").addEventListener("click", () => $("#keys").showModal());
  $("#pills").addEventListener("click", onPillClick);
  $("#tracks").addEventListener("click", (event) => {
    const key = event.target.closest("[data-track]")?.dataset.track;
    if (!key) return;
    setFilter({ ...CATEGORY_RESET, track: key === F.track ? "" : key });
    $("#tracks [data-track=" + key + "]")?.focus({ preventScroll: true });
  });
  $("#quick").addEventListener("click", (e) => { const k = e.target.closest("[data-quick]")?.dataset.quick; if (k) setFilter({ quick: k === F.quick ? "" : k }); });
  $("#picks").addEventListener("click", (e) => {
    const more = e.target.closest("[data-patch]");
    if (more) { setFilter({ ...CATEGORY_RESET, ...JSON.parse(more.dataset.patch) }); return; }
    const card = e.target.closest("[data-pick]");
    if (card) openDrawer(state.byId.get(card.dataset.pick));
  });
  $("#who").addEventListener("click", (e) => { const b = e.target.closest("[data-who]"); if (b) setFilter({ who: b.dataset.who }); });
  $("#filters").addEventListener("change", onFacetChange);
  $("#focusTopics").addEventListener("click", (e) => {
    const button = e.target.closest("[data-topic]");
    if (button) {
      setFilter({ topic: button.dataset.topic });
      $("#focusTopics [aria-pressed=true]")?.focus();
    }
  });
  $("#evidence").addEventListener("change", (event) => setFilter({ evidence: event.target.value }));
  $("#chips").addEventListener("click", onChipClick);
  $("#whoHint").addEventListener("click", (e) => {
    if (e.target.closest("[data-back]")) return dismissed.clear();
    if (e.target.closest("[data-us]")) return setFilter({ loc: ["United States"] }); if (e.target.closest("[data-who]")) setFilter({ who: e.target.closest("[data-who]").dataset.who }); });
  $("#list").addEventListener("click", onListClick);
  new IntersectionObserver((es) => { if (es[0].isIntersecting) more(); }, { rootMargin: "600px" }).observe($("#sentinel"));
  on("filters:change", () => { if ($("#q").value.trim() !== F.q) $("#q").value = F.q; $("#sort").value = F.sort; render(); });
  on("tracker:change", () => { $$(".row").forEach((r) => { const b = r.querySelector(".save"); const s = tracker.has(r.dataset.id); b.classList.toggle("on", s); b.setAttribute("aria-pressed", s); }); });
}

function clearAll() { $("#q").value = ""; resetFilters(); }

function onPillClick(e) {
  const b = e.target.closest("[data-cat]");
  if (!b) return;
  // the Remote / WFH, Visa sponsorship and Part-time tabs are their own switches, so none lingers after you pick another tab
  const tab = { "remote-intern": { cat: "internship", wfh: true }, "pt-intern": { cat: "internship", pt: true }, sponsored: { cat: "all", spons: true }, "part-time": { cat: "all", pt: true },
    brands: { cat: "all", brand: true } }[b.dataset.cat];
  setFilter({ ...CATEGORY_RESET, ...(tab || { cat: b.dataset.cat }) });
}

function toggleSheet(open) {
  $("#filters").classList.toggle("open", open);
  $("#scrim").hidden = !open;
  document.body.classList.toggle("sheet-open", open);
  if (open) $("#filters").querySelector("input")?.focus();
}

function onFacetChange(e) {
  const t = e.target;
  const key = { loc: "loc", role: "roles", visa: "visa", hours: "hours" }[t.name];
  if (key) toggleIn(key, t.value);
  else if (t.name === "posted") setFilter({ posted: t.value });
  else if (t.name === "closing") setFilter({ closing: t.value });
  else if (t.id === "fSalary") setFilter({ salary: t.checked });
  else if (t.id === "fStrong") setFilter({ strong: t.checked });
}

function onChipClick(e) {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.id === "chipClear") return clearAll();
  if (b.id === "chipLink") return copy(location.href, "Link to this search copied");
  const c = activeChips()[+b.dataset.i];
  if (c) { if ("q" in c.patch) $("#q").value = ""; setFilter(c.patch); }
}

function onListClick(e) {
  const fix = e.target.closest("[data-patch]");
  if (fix) { const p = JSON.parse(fix.dataset.patch); if ("q" in p) $("#q").value = ""; setFilter(p); return; }
  const save = e.target.closest(".save");
  const row = e.target.closest(".row");
  if (!row) return;
  const it = state.byId.get(row.dataset.id);
  if (save) { e.stopPropagation(); const on = tracker.toggle(it); toast(on ? "Saved to tracker" : "Removed from tracker"); return; }
  if (e.target.closest("[data-hide]")) { dismissed.add(it.id); toast("Hidden. Bring hidden adverts back from the line above the list."); return; }
  if (e.target.closest("a")) return;
  select(rows.indexOf(it), false);
  openDrawer(it);
}

export function render() {
  if (!state.loaded) return;
  renderPills();
  renderWho();
  renderFocus();
  renderFacets();
  renderChips();
  renderQuick();
  renderPicks();
  rows = apply(state.items);
  shown = 0; sel = -1;
  $("#list").innerHTML = "";
  if (!rows.length) $("#list").innerHTML = emptyHTML();
  else more();
  const label = rows.length === 1 ? "listing" : "listings";
  $("#resultCount").textContent = `${n(rows.length)} ${label}${F.q ? ` for "${F.q}"` : ""}`;
  const hidden = F.who === "all" ? 0 : count(state.items, { ...F, who: "all" }) - rows.length;
  $("#whoHint").innerHTML = hidden > 0
    ? `${n(hidden)} additional listings · <button class="link" data-who="all">Show everything</button>` : "";
  const usLong = F.who === "all" && !F.loc.length && !F.track ? state.items.filter((it) => hiddenLongShot(it) && matches(it, "loc")).length : 0;
  if (usLong) $("#whoHint").innerHTML = `${n(usLong)} US jobs with no visa offer hidden · <button class="link" data-us="1">Show</button>`;
  const off = dismissed.count(state.items);
  if (off) $("#whoHint").insertAdjacentHTML("beforeend", ` ${$("#whoHint").textContent.trim() ? "· " : ""}${n(off)} marked not for me · <button class="link" data-back="1">Bring back</button>`);
  const ac = activeCount();
  $("#filterCount").textContent = ac || "";
  $("#applyFilters").textContent = `Show ${n(rows.length)} ${label}`;
}

function emptyHTML() {
  const sug = suggestions(state.items);
  const fixes = sug.map((s) => `<button class="btn" data-patch='${esc(JSON.stringify(s.patch))}'>${esc(s.text)} <small>+${n(s.gain)}</small></button>`).join("");
  return `<div class="empty"><h3>Nothing matches all of these filters</h3>
    <p>${sug.length ? "These changes would bring listings back:" : "Try a broader search."}</p>
    <div class="fixes">${fixes}<button class="btn ghost" data-patch='${esc(JSON.stringify({ ...CATEGORY_RESET, topic: "any", evidence: "any", who: "all", loc: [], roles: [], visa: [], hours: [], posted: "any", closing: "any", salary: false, strong: false, q: "" }))}'>Clear all filters</button></div></div>`;
}

function more() {
  if (shown >= rows.length) return;
  const next = rows.slice(shown, shown + PAGE);
  $("#list").insertAdjacentHTML("beforeend", next.map(rowHTML).join(""));
  shown += next.length;
}

function deadlineChip(it) {
  const dl = daysLeft(it.deadline);
  if (dl === null || dl < 0) return "";
  const txt = dl === 0 ? "Closes today" : dl <= 14 ? `Closes in ${dl}d` : `Closes ${fmtShort(it.deadline)}`;
  return `<span class="dl ${dl <= 14 ? "soon" : ""}" title="Deadline ${esc(it.deadline)}">${txt}</span>`;
}

const HOURS_CHIP = { fits: ["ok", "≤20h stated"], full: ["mid", "Full-time / over 20h"], check: ["muted", "Ask about hours"], unknown: ["muted", "Hours not stated"] };
function hoursChip(it) {
  if (it.student_work_restriction) return `<span class="vchip muted">${esc(it.student_work_restriction)}</span>`;
  const h = it.hours;
  if (!h) return "";
  const unverified = h.status === "fits" && it.student_hours_stated !== true;
  const [cls, txt] = unverified ? ["muted", "Check weekly hours"] : HOURS_CHIP[h.status] || HOURS_CHIP.unknown;
  return `<span class="vchip ${cls}" title="${esc(unverified ? "Check the advertised working hours" : h.label)}">${txt}</span>`;
}

function rowHTML(it) {
  const isNew = lastSeenCutoff && Date.parse(it.first_seen_at) > lastSeenCutoff;
  const saved = tracker.has(it.id);
  const time = it.posted_at || it.first_seen_at;
  const tags = (it.topics || []).filter((key) => FOCUS_TOPICS.includes(key));
  const check = it.application_checks?.find((line) => /2:1|return to study/.test(line));
  const place = `${it.country ? flag(it.country) + " " : it.remote ? "🌐 " : ""}${esc(it.location || it.country || (it.remote ? "Remote" : "Location not stated"))}${it.remote && !/remote/i.test(it.location || "") ? " · Remote" : ""}`;
  return `<article class="row${it.brand ? " brand" : ""}" role="listitem" data-id="${esc(it.id)}" data-rank="${it._rank ?? ""}" tabindex="-1" aria-label="${esc(it.title)} at ${esc(it.org)}">
    <div class="av av-${esc(it.category)}" aria-hidden="true">${esc(initials(it.org))}</div>
    <div class="main"><h3>${esc(it.title)}</h3>
      <div class="meta"><span class="org">${esc(it.org)}</span><span>${place}${it.also ? ` <b class="also" title="${esc((it.variants || []).map((v) => v.location).join(" · "))}">+${it.also} more ${it.also === 1 ? "place" : "places"}</b>` : ""}</span>${it.salary ? `<span>${esc(it.salary)}</span>` : ""}${tags.map((key) => `<span class="topic-tag">${esc(TOPICS[key])}</span>`).join("")}</div></div>
    <div class="right">
      <div class="badges">${it.brand ? '<span class="b brand" title="A big name in news, media, tech or international work">★ Big name</span>' : ""}${isNew ? '<span class="b new">New</span>' : ""}<span class="b cat"><i style="background:${CAT[it.category]?.color}"></i>${esc(CAT[it.category]?.label || it.category)}</span><span class="b ${badgeClass(it)}">${esc(badgeLabel(it))}</span></div>
      <div class="sub">${it.long_shot ? '<span class="vchip muted" title="A US job whose advert doesn\'t offer a visa. Without sponsorship an H-1B is drawn by lottery, so this is a long shot.">US long shot</span>' : ""}${check ? `<span class="vchip mid" title="${esc(check)}">${check.includes("2:1") ? "Check 2:1" : "Check student status"}</span>` : ""}${visaChip(it)}${hoursChip(it)}${deadlineChip(it)}${it.fit != null ? `<span class="fitn ${it.fit >= 60 ? "hi" : ""}" title="How well this matches your profile">Match ${it.fit}</span>` : ""}<time datetime="${esc(time)}">${esc(ago(time))}</time>
        <button class="hide-it" data-hide="1" title="Not for me" aria-label="Not for me: hide ${esc(it.title)}"><svg><use href="#i-x"/></svg></button>
        <button class="save ${saved ? "on" : ""}" aria-pressed="${saved}" aria-label="Save ${esc(it.title)}"><svg><use href="#i-bookmark"/></svg></button></div>
    </div></article>`;
}

function visaChip(it) {
  const s = it.visa_pay?.status;
  if (it.intl) return `<span class="vchip ok" title="The advert says international applicants can apply">International applicants</span>`;
  if (s === "meets") return `<span class="vchip ok" title="${esc(it.visa_pay.label)}">Meets pay benchmark</span>`;
  if (s === "lower-rate") return `<span class="vchip mid" title="${esc(it.visa_pay.label)}">Lower visa rate</span>`;
  if (s === "below") return `<span class="vchip bad" title="${esc(it.visa_pay.label)}">Below visa pay</span>`;
  return "";
}

function renderPills() {
  const c = facetCounts(state.items, "cat", (it) => it.category);   // tab counts ignore the WFH switch
  const total = Object.values(c).reduce((a, b) => a + b, 0);
  const totals = (patch) => count(state.items, { ...F, ...CATEGORY_RESET, ...patch });
  const remote = totals({ cat: "internship", wfh: true });
  const ptIntern = totals({ cat: "internship", pt: true });
  const spons = totals({ spons: true }), pt = totals({ pt: true }), brands = totals({ brand: true });
  $("#tracks").innerHTML = Object.entries(TRACKS).filter(([key]) => key === F.track || totals({ track: key })).map(([key, entry]) =>
    `<button class="track" data-track="${key}" aria-pressed="${key === F.track}" title="${esc(entry.hint)}"><span>${esc(entry.label)}</span><b>${n(totals({ track: key }))}</b></button>`).join("");
  $("#trackHint").textContent = TRACKS[F.track]?.hint || "";
  const pills = [["all", "All", total], ["brands", "★ Big brands", brands], ["job", CAT.job.plural, c.job], ["sponsored", "Sponsorship leads", spons], ["part-time", "UK part-time leads", pt],
    ["internship", CAT.internship.plural, c.internship], ["pt-intern", "Part-time internships", ptIntern], ["remote-intern", "Remote / WFH internships", remote], ["fellowship", CAT.fellowship.plural, c.fellowship],
    ["phd", CAT.phd.plural, c.phd]];
  const tabbed = !!F.track || F.wfh || F.pt || F.spons || F.brand;
  const on = (k) => (k === "remote-intern" ? F.cat === "internship" && F.wfh : k === "pt-intern" ? F.cat === "internship" && F.pt
    : k === "sponsored" ? F.spons : k === "part-time" ? F.pt && F.cat !== "internship" : k === "brands" ? F.brand : F.cat === k && !tabbed);
  const dot = (k) => (CAT[k] ? `<i class="dot" style="background:${CAT[k].color}"></i>` : "");
  $("#pills").innerHTML = pills.filter(([k, , x]) => x || on(k) || !["remote-intern", "sponsored", "part-time", "brands"].includes(k)).map(([k, l, x]) => `<button class="pill ${k === "remote-intern" || k === "pt-intern" ? "sub" : ""} ${k === "sponsored" || k === "part-time" ? "key" : ""} ${k === "brands" ? "brand" : ""}" role="tab" data-cat="${k}" aria-selected="${on(k)}">${dot(k)}${l}<small>${n(x)}</small></button>`).join("");
}

function renderQuick() {
  const c = Object.fromEntries(Object.keys(QUICK).map((k) => [k, count(state.items, { ...F, quick: k })]));
  $("#quick").innerHTML = Object.entries(QUICK).filter(([k]) => c[k] || k === F.quick).map(([k, q]) =>
    `<button type="button" class="qk" data-quick="${k}" aria-pressed="${k === F.quick}">${esc(q.label)} <b>${n(c[k])}</b></button>`).join("");
}

function renderPicks() {
  const box = $("#picks"), show = nothingChosen() ? picks(state.items) : [];
  box.hidden = !show.length;
  box.innerHTML = show.length ? `<h2>Start here</h2><div class="pick-row">${show.map(({ label, patch, it }) => {
    const left = daysLeft(it.deadline);
    const when = left === null || left < 0 ? ago(it.posted_at || it.first_seen_at) : left === 0 ? "Closes today" : `Closes in ${left} ${left === 1 ? "day" : "days"}`;
    return `<article class="pick pick-${esc(it.category)}"><p class="pick-k">${esc(label)}</p><button type="button" class="pick-t" data-pick="${esc(it.id)}">${esc(it.title)}</button>
      <p class="pick-o">${esc([it.org, it.location].filter(Boolean).join(", "))}</p><p class="pick-f"><span class="${left !== null && left >= 0 && left <= 7 ? "hot" : ""}">${esc(when)}</span><button type="button" class="link" data-patch='${esc(JSON.stringify(patch))}'>See more</button></p></article>`;
  }).join("")}</div>` : "";
}

function renderWho() {
  const c = {};
  for (const k of Object.keys(WHO)) c[k] = count(state.items, { ...F, who: k });
  const tip = { intl: "Sponsorship and funding leads, some UK internships and suitable part-time roles",
    confirmed: "Listings with multiple sponsorship or funding signals. Check the badge to see what the advert says.",
    all: "Every listing that fits your profile" };
  $("#who").innerHTML = `<span class="who-l">Who can apply</span>` + Object.entries(WHO).map(([k, w]) =>
    `<button role="radio" aria-checked="${F.who === k}" data-who="${k}" title="${esc(tip[k])}">${esc(w.label)} <small>${n(c[k])}</small></button>`).join("");
}

// The focus bar: one big button per subject, with how many listings match and how many of those are in the UK.
// Data journalism, OSINT & investigations and Data analyst are the subjects the radar is built around, so they stand out.
const FOCUS_HINT = {
  any: "Every listing, best matches first",
  "data-journalism": "Data, visual and graphics desks",
  osint: "OSINT, verification, due diligence",
  "data-analyst": "Data, BI and insight roles",
  "media-phd": "Doctoral research on media and AI",
  "journalism-funding": "Fellowships and reporting grants",
};
function renderFocus() {
  const counts = facetCounts(state.items, "topic", (it) => it.topics || []);
  const total = count(state.items, { ...F, topic: "any" });
  const ukCounts = facetCounts(state.items.filter((it) => it.country === "GB"), "topic", (it) => it.topics || []);
  const ukTotal = count(state.items.filter((it) => it.country === "GB"), { ...F, topic: "any" });
  $("#focusTopics").innerHTML = Object.entries(TOPICS).map(([key, label]) => {
    const matches = key === "any" ? total : counts[key] || 0;
    const uk = key === "any" ? ukTotal : ukCounts[key] || 0;
    const key3 = FOCUS_TOPICS.includes(key) ? " key" : "";
    return `<button type="button" class="fb${key3}" data-topic="${key}" aria-pressed="${F.topic === key}" title="${esc(FOCUS_HINT[key] || label)}">
      <span class="fb-l">${esc(label)}</span><span class="fb-n"><b>${n(matches)}</b>${uk ? ` · ${n(uk)} in the UK` : ""}</span></button>`;
  }).join("");
  const evidence = $("#evidence");
  evidence.replaceChildren(...Object.entries(EVIDENCE).map(([key, entry]) => {
    const matches = count(state.items, { ...F, evidence: key });
    return new Option(`${entry.label} (${n(matches)})`, key, false, key === F.evidence);
  }));
}

function checks(name, values, counts, selected, label = (v) => v, hideZero = false) {
  return values.filter((v) => !hideZero || counts[v] || selected.includes(v)).map((v) => `<label class="opt ${counts[v] ? "" : "zero"}"><input type="checkbox" name="${name}" value="${esc(v)}" ${selected.includes(v) ? "checked" : ""}><span>${esc(label(v))}</span><small>${n(counts[v])}</small></label>`).join("");
}
const radios = (name, opts, cur) => Object.entries(opts).map(([k, [l]]) => `<label class="opt"><input type="radio" name="${name}" value="${k}" ${cur === k ? "checked" : ""}><span>${l}</span></label>`).join("");

function renderFacets() {
  // only places that have listings: the UK first, then the most listings, then Remote and Not specified
  const lc = facetCounts(state.items, "loc", locs);
  const places = Object.keys(lc).filter((k) => lc[k] && !LOC_TAIL.includes(k) && !LEGACY_LOC.includes(k))
    .sort((a, b) => (b === "UK") - (a === "UK") || lc[b] - lc[a] || a.localeCompare(b));
  const shown = [...new Set([...places, ...LOC_TAIL.filter((k) => lc[k]), ...F.loc])];
  $("#fLoc").innerHTML = checks("loc", shown.length ? shown : LOC, lc, F.loc);
  $("#fRole").innerHTML = checks("role", ROLES, facetCounts(state.items, "roles", roleOf), F.roles);
  const hc = facetCounts(state.items, "hours", (it) => it.hours?.status);
  $("#fHours").innerHTML = checks("hours", Object.keys(HOURS), hc, F.hours, (v) => HOURS[v]);
  $("#fsHours").hidden = !Object.values(hc).some(Boolean) && !F.hours.length;
  const vc = facetCounts(state.items, "visa", (it) => it.visa_pay?.status);
  $("#fVisa").innerHTML = checks("visa", Object.keys(VISA), vc, F.visa, (v) => VISA[v]);
  $("#fsVisa").hidden = !Object.entries(vc).some(([k, v]) => k !== "unknown" && v) && !F.visa.length;
  $("#fClosing").innerHTML = radios("closing", CLOSING, F.closing);
  $("#fPosted").innerHTML = radios("posted", POSTED, F.posted);
  $("#fSalary").checked = F.salary;
  $("#fStrong").checked = F.strong;
}

function renderChips() {
  const chips = activeChips();
  $("#chips").innerHTML = chips.length
    ? chips.map((c, i) => `<button class="chip" data-i="${i}" aria-label="Remove filter ${esc(c.text)}">${esc(c.text)}<svg aria-hidden="true"><use href="#i-x"/></svg></button>`).join("")
      + `<button class="link" id="chipClear">Clear all</button><button class="link" id="chipLink" title="Copy a link to this search">Copy link</button>`
    : "";
  $("#chips").hidden = !chips.length;
}

// ---------------------------------------------------------------- keyboard selection
export function select(i, scroll = true) {
  if (!rows.length) return;
  i = Math.max(0, Math.min(rows.length - 1, i));
  while (i >= shown) more();
  $$(".row.sel").forEach((r) => r.classList.remove("sel"));
  sel = i;
  const el = $(`.row[data-id="${CSS.escape(rows[i].id)}"]`);
  if (el) { el.classList.add("sel"); if (scroll) el.scrollIntoView({ block: "nearest" }); el.focus({ preventScroll: true }); }
}
export const move = (d) => select(sel < 0 ? 0 : sel + d);
export const current = () => rows[sel];
export function openCurrent() { const it = current(); if (it) openDrawer(it); }
export function saveCurrent() { const it = current(); if (it) toast(tracker.toggle(it) ? "Saved to tracker" : "Removed from tracker"); }
