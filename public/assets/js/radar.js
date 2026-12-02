// Opportunity Radar: category pills, facet filters, the listing feed and keyboard selection.
import { $, $$, esc, ago, flag, initials, CAT, BADGE, REGIONS, FIELDS, on, toast, daysLeft } from "./util.js";
import { state, tracker } from "./store.js";
import { F, POSTED, VISA, setFilter, resetFilters, apply, facetCounts, activeCount } from "./filters.js";
import { openDrawer } from "./drawer.js";

const PAGE = 60;
let rows = [], shown = 0, sel = -1, lastSeenCutoff = 0;

export function initRadar() {
  lastSeenCutoff = Date.parse(localStorage.getItem("gor.lastVisit") || "") || 0;
  $("#q").value = F.q;
  $("#sort").value = F.sort;
  $("#q").addEventListener("input", (e) => { clearTimeout(initRadar._t); initRadar._t = setTimeout(() => setFilter({ q: e.target.value.trim() }), 120); });
  $("#sort").addEventListener("change", (e) => setFilter({ sort: e.target.value }));
  $("#clearFilters").addEventListener("click", () => { $("#q").value = ""; resetFilters(); });
  $("#openFilters").addEventListener("click", () => toggleSheet(true));
  $("#closeFilters").addEventListener("click", () => toggleSheet(false));
  $("#applyFilters").addEventListener("click", () => toggleSheet(false));
  $("#shortcutsBtn").addEventListener("click", () => $("#keys").showModal());
  $("#pills").addEventListener("click", (e) => { const b = e.target.closest("[data-cat]"); if (b) setFilter({ cat: b.dataset.cat }); });
  $("#filters").addEventListener("change", onFacetChange);
  $("#list").addEventListener("click", onListClick);
  new IntersectionObserver((es) => { if (es[0].isIntersecting) more(); }, { rootMargin: "600px" }).observe($("#sentinel"));
  on("filters:change", () => { render(); });
  on("tracker:change", () => { $$(".row").forEach((r) => { const b = r.querySelector(".save"); const s = tracker.has(r.dataset.id); b.classList.toggle("on", s); b.setAttribute("aria-pressed", s); }); });
}

function toggleSheet(open) {
  $("#filters").classList.toggle("open", open);
  $("#scrim").hidden = !open;
  if (open) $("#filters").querySelector("input")?.focus();
}

function onFacetChange(e) {
  const t = e.target;
  if (t.name === "region" || t.name === "field" || t.name === "badge" || t.name === "visa") {
    const key = { region: "regions", field: "fields", badge: "badges", visa: "visa" }[t.name];
    const set = new Set(F[key]);
    t.checked ? set.add(t.value) : set.delete(t.value);
    setFilter({ [key]: [...set] });
  } else if (t.name === "posted") setFilter({ posted: t.value });
  else if (t.id === "fSalary") setFilter({ salary: t.checked });
  else if (t.id === "fReview") setFilter({ review: t.checked });
  else if (t.id === "fStrong") setFilter({ strong: t.checked });
}

function onListClick(e) {
  const save = e.target.closest(".save");
  const row = e.target.closest(".row");
  if (!row) return;
  const it = state.byId.get(row.dataset.id);
  if (save) { e.stopPropagation(); const on = tracker.toggle(it); toast(on ? "Saved to tracker" : "Removed from tracker"); return; }
  if (e.target.closest("a")) return;
  select(rows.indexOf(it), false);
  openDrawer(it);
}

export function render() {
  if (!state.loaded) return;
  renderPills();
  renderFacets();
  rows = apply(state.items);
  shown = 0; sel = -1;
  $("#list").innerHTML = "";
  if (!rows.length) {
    $("#list").innerHTML = `<div class="empty"><h3>No matches in this scan</h3><p>Clear filters or include review leads. No vacancy is invented to fill this list.</p><button class="btn" id="emptyClear">Clear filters</button></div>`;
    $("#emptyClear").onclick = () => { $("#q").value = ""; resetFilters(); };
  } else more();
  const n = rows.length.toLocaleString("en-GB");
  $("#resultCount").textContent = `${n} ${n === "1" ? "listing" : "listings"}${F.q ? ` for "${F.q}"` : ""}`;
  const ready = rows.filter(i => i.target_status === "ready").length;
  const review = rows.filter(i => i.target_status === "review").length;
  const career = rows.filter(i => i.target_status === "career").length;
  if (review || ready || career) $("#resultCount").textContent += ` · ${ready} priority · ${review} to verify · ${career} future career leads`;
  const ac = activeCount();
  $("#filterCount").textContent = ac || "";
}

function more() {
  if (shown >= rows.length) return;
  const next = rows.slice(shown, shown + PAGE);
  $("#list").insertAdjacentHTML("beforeend", next.map(rowHTML).join(""));
  shown += next.length;
}

function rowHTML(it) {
  const isNew = lastSeenCutoff && Date.parse(it.first_seen_at) > lastSeenCutoff;
  const saved = tracker.has(it.id);
  const dl = daysLeft(it.deadline);
  const time = it.posted_at || it.first_seen_at;
  return `<article class="row" role="listitem" data-id="${esc(it.id)}" tabindex="-1" aria-label="${esc(it.title)} at ${esc(it.org)}">
    <div class="av" aria-hidden="true">${esc(initials(it.org))}</div>
    <div><h3>${esc(it.title)}</h3>
      <div class="meta"><span class="org">${esc(it.org)}</span><span>${flag(it.country)} ${esc(it.location || it.country || "Location not stated")}${it.remote && !/remote/i.test(it.location) ? " · Remote" : ""}</span>${it.salary ? `<span>${esc(it.salary)}</span>` : ""}</div></div>
    <div class="right">
      <div class="badges">${isNew ? '<span class="b new">New</span>' : ""}<span class="b cat"><i style="background:${CAT[it.category]?.color}"></i>${esc(it.fellowship && it.category === "job" ? "Fellowship" : CAT[it.category]?.label || it.category)}</span><span class="b ${BADGE[it.badge] || "check"}">${esc(it.target_label || it.badge)}</span>${it.category === "job" && ["Confirmed","Employer marked","Licensed employer"].includes(it.sponsorship_status) ? `<span class="b ${it.sponsorship_status === "Confirmed" ? "verified" : "check"}">${esc(it.sponsorship_status === "Confirmed" ? "Sponsorship stated" : it.sponsorship_status === "Employer marked" ? "Sponsorship flagged" : "Licensed employer only")}</span>` : ""}</div>
      <div class="sub">${visaChip(it)}${it.fit != null ? `<span class="fitn ${it.fit >= 60 ? "hi" : ""}" title="How well this matches your profile">Match ${it.fit}</span>` : ""}${dl !== null && dl >= 0 && dl <= 14 ? `<span style="color:var(--accent-ink);font-weight:600">Closes in ${dl}d</span>` : ""}<time datetime="${esc(time)}">${esc(ago(time))}</time>
        <button class="save ${saved ? "on" : ""}" aria-pressed="${saved}" aria-label="Save ${esc(it.title)}"><svg><use href="#i-bookmark"/></svg></button></div>
    </div></article>`;
}

function visaChip(it) {
  const s = it.visa_pay?.status;
  if (s === "meets") return `<span class="vchip ok" title="${esc(it.visa_pay.label)}">Visa pay OK</span>`;
  if (s === "lower-rate") return `<span class="vchip mid" title="${esc(it.visa_pay.label)}">Lower visa rate</span>`;
  if (s === "below") return `<span class="vchip bad" title="${esc(it.visa_pay.label)}">Below visa pay</span>`;
  return "";
}

function renderPills() {
  const c = facetCounts(state.items, "cat", (it) => it.category);
  const total = Object.values(c).reduce((a, b) => a + b, 0);
  const sp = facetCounts(state.items,"cat",it => it.category === "job" && ["Confirmed","Employer marked"].includes(it.sponsorship_status) ? "sponsored" : null);
  const lic = facetCounts(state.items,"cat",it => it.category === "job" && it.sponsorship_status === "Licensed employer" ? "licensed" : null);
  const pills = [["all", "All", total], ["internship", "Internships", c.internship || 0], ["job", "Jobs", c.job || 0], ["sponsored","Sponsorship stated / flagged",sp.sponsored || 0],["licensed","Licensed employers",lic.licensed || 0],["phd", "PhDs", c.phd || 0]];
  $("#pills").innerHTML = pills.map(([k, l, n]) => `<button class="pill" role="tab" data-cat="${k}" aria-selected="${F.cat === k}">${l}<small>${n.toLocaleString("en-GB")}</small></button>`).join("");
}

function checks(name, values, counts, selected, label = (v) => v) {
  return values.map((v) => `<label class="opt ${counts[v] ? "" : "zero"}"><input type="checkbox" name="${name}" value="${esc(v)}" ${selected.includes(v) ? "checked" : ""}><span>${esc(label(v))}</span><small>${(counts[v] || 0).toLocaleString("en-GB")}</small></label>`).join("");
}

function renderFacets() {
  const rc = facetCounts(state.items, "regions", (it) => [it.region, it.remote ? "Remote" : null]);
  $("#fRegion").innerHTML = checks("region", REGIONS, rc, F.regions);
  $("#fField").innerHTML = checks("field", FIELDS, facetCounts(state.items, "fields", (it) => it.field), F.fields);
  $("#fBadge").innerHTML = checks("badge", ["Verified", "Likely", "Check Description"], facetCounts(state.items, "badges", (it) => it.badge), F.badges);
  $("#fPosted").innerHTML = Object.entries(POSTED).map(([k, [l]]) => `<label class="opt"><input type="radio" name="posted" value="${k}" ${F.posted === k ? "checked" : ""}><span>${l}</span></label>`).join("");
  const vc = facetCounts(state.items, "visa", (it) => it.visa_pay?.status);
  $("#fVisa").innerHTML = checks("visa", Object.keys(VISA), vc, F.visa, (v) => VISA[v]);
  $("#fSalary").checked = F.salary;
  $("#fStrong").checked = F.strong;
  $("#fReview").checked = F.review;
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
