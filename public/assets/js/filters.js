// Filter state, matching, sorting and facet counts. Everything runs client-side on the loaded feed.
import { store, emit, BADGE_ORDER } from "./util.js";

const DEFAULTS = { cat: "all", regions: [], fields: [], badges: [], visa: [], posted: "any", salary: false, strong: false, review: true, q: "", sort: "best" };
const saved = store.get("filters-v5", {});
export const F = { ...DEFAULTS, ...saved };
for (const k of ["regions", "fields", "badges", "visa"]) if (!Array.isArray(F[k])) F[k] = [];
export const POSTED = { any: ["Any time", Infinity], "1h": ["Last hour", 3600e3], "24h": ["Last 24 hours", 864e5], "7d": ["Last 7 days", 6048e5] };

export function setFilter(patch) { Object.assign(F, patch); store.set("filters-v5", F); emit("filters:change"); }
export function resetFilters() { Object.assign(F, DEFAULTS, { sort: F.sort }); store.set("filters-v5", F); emit("filters:change"); }
export const activeCount = () => F.regions.length + F.fields.length + F.badges.length + F.visa.length + (F.posted !== "any") + (F.salary ? 1 : 0) + (F.strong ? 1 : 0);
export const VISA = { "meets": "Meets main threshold", "lower-rate": "Meets a lower rate", "depends": "Depends on offer", "below": "Below threshold", "unknown": "Pay not stated" };

const when = (it) => Date.parse(it.posted_at || it.first_seen_at || "") || 0;

function terms(q) { return q.toLowerCase().split(/\s+/).filter(Boolean); }

export function matches(it, skip = "", now = Date.now()) {
  if (["review","career"].includes(it.target_status) && !F.review) return false;
  if (skip !== "cat" && F.cat !== "all") {
    if (F.cat === "sponsored") {
      if (it.category !== "job" || !["Confirmed","Employer marked"].includes(it.sponsorship_status)) return false;
    } else if (F.cat === "licensed") {
      if (it.category !== "job" || it.sponsorship_status !== "Licensed employer") return false;
    } else if (it.category !== F.cat) return false;
  }
  if (skip !== "regions" && F.regions.length) {
    const ok = F.regions.some((r) => (r === "Remote" ? it.remote : it.region === r));
    if (!ok) return false;
  }
  if (skip !== "fields" && F.fields.length && !F.fields.includes(it.field)) return false;
  if (skip !== "badges" && F.badges.length && !F.badges.includes(it.badge)) return false;
  if (skip !== "posted" && F.posted !== "any" && now - when(it) > POSTED[F.posted][1]) return false;
  if (skip !== "visa" && F.visa.length && !F.visa.includes(it.visa_pay?.status)) return false;
  if (skip !== "salary" && F.salary && !it.salary) return false;
  if (skip !== "strong" && F.strong && !((it.fit ?? 0) >= 60)) return false;
  if (F.q) {
    const hay = `${it.title} ${it.org} ${it.location} ${it.field} ${it.team || ""} ${it.summary || ""}`.toLowerCase();
    if (!terms(F.q).every((t) => hay.includes(t))) return false;
  }
  return true;
}

export function apply(items) {
  const now = Date.now();
  const out = items.filter((it) => matches(it, "", now));
  const by = {
    best: (a, b) => (b.priority ?? 0) - (a.priority ?? 0) || (b.fit ?? -1) - (a.fit ?? -1) || (BADGE_ORDER[a.badge] ?? 9) - (BADGE_ORDER[b.badge] ?? 9) || when(b) - when(a),
    new: (a, b) => when(b) - when(a),
    conf: (a, b) => (BADGE_ORDER[a.badge] ?? 9) - (BADGE_ORDER[b.badge] ?? 9) || when(b) - when(a),
    pay: (a, b) => (b.salary ? 1 : 0) - (a.salary ? 1 : 0) || when(b) - when(a),
    org: (a, b) => a.org.localeCompare(b.org) || a.title.localeCompare(b.title),
  }[F.sort] || ((a, b) => when(b) - when(a));
  return out.sort(by);
}

// counts for each option, given every other active filter (so the numbers predict the result)
export function facetCounts(items, facet, keyFn) {
  const now = Date.now(), c = {};
  for (const it of items) {
    if (!matches(it, facet, now)) continue;
    for (const k of [].concat(keyFn(it))) if (k) c[k] = (c[k] || 0) + 1;
  }
  return c;
}
