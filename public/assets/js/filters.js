// Filter state, matching, sorting and facet counts. Everything runs client-side on the loaded feed.
// The state lives in the page address (so a search can be bookmarked or shared) and in localStorage.
import { store, emit, BADGE_ORDER, daysLeft } from "./util.js?v=dec23d";

const DEFAULTS = { cat: "all", track: "", quick: "", topic: "any", evidence: "any", wfh: false, pt: false, spons: false, brand: false, who: "all", loc: [], roles: [], visa: [], hours: [], posted: "any", closing: "any", salary: false, strong: false, q: "", sort: "best" };
const LISTS = ["loc", "roles", "visa", "hours"];

// Who can apply.
//  intl: jobs with at least one sponsorship check, UK internships (Student and Graduate visa holders can take them within
//        their work rules), fellowships and PhDs whose funding is stated, and anything that says international applicants are welcome.
//  confirmed: two or more independent checks agree (sponsorship for jobs, funding for fellowships and PhDs).
//  Part-time UK work (20 hours a week or less) counts too: the Student visa allows it now.
const isWork = (it) => (it.category === "job" || it.category === "internship") && !it.fellowship;
export const TOPICS = {
  any: "All subjects",
  "data-journalism": "Data journalism",
  osint: "OSINT & investigations",
  "data-analyst": "Data analyst",
  "media-phd": "Media, AI & society PhDs",
  "journalism-funding": "Reporting fellowships & grants",
};
// the subjects the radar is built around: listings tagged with one of them rank first
export const FOCUS_TOPICS = ["data-journalism", "osint", "data-analyst"];
export const EVIDENCE = {
  any: { label: "All eligibility signals", test: () => true },
  offered: { label: "Advert offers sponsorship", test: (it) => isWork(it) && it.sponsorship?.status === "offered" },
  "uk-hours": { label: "UK roles stating 20h or less", test: (it) => isWork(it) && it.student_hours_stated === true },
  "uk-ask": { label: "UK internships with hours to confirm", test: (it) => it.category === "internship" && it.country === "GB"
    && !it.student_work_restriction && (!it.hours || ["check", "unknown"].includes(it.hours.status)) },
  international: { label: "International applicants welcomed", test: (it) => !!it.intl },
};
// work you can take now: a UK job or internship that is part-time or within 20 hours a week (the Student visa's term-time limit)
export const partTimeOk = (it) => it.country === "GB" && isWork(it) && !it.student_work_restriction
  && (it.hours?.status === "fits" || it.hours?.status === "check");
// an employer that can sponsor a visa: the advert or job board says so, it is on a sponsor register, or it has sponsored before
const restricted = (it) => ["unavailable", "existing-rights", "conflicting"].includes(it.sponsorship?.status);
export const sponsoredOk = (it) => isWork(it) && !restricted(it) && (it.badge === "Verified" || it.badge === "Likely" || EVIDENCE.offered.test(it));
export const intlOk = (it) => !it.grad_only && !it.targeted_lead && !it.long_shot &&
  (!isWork(it) || !restricted(it) || (it.country === "GB" && (it.category === "internship" || partTimeOk(it)))) &&
  (it.badge !== "Check Description" || (it.category === "internship" && it.country === "GB") ||
   !!it.intl || !!it.visa_route || partTimeOk(it) || EVIDENCE.offered.test(it));
export const WHO = {
  intl: { label: "International leads", test: intlOk },
  confirmed: { label: "Multiple signals", test: (it) => it.badge === "Verified" },
  all: { label: "Anyone", test: () => true },
};

// Location: the countries that actually have listings, by name, plus Remote and Not specified. The old region groups
// ("Rest of Europe", "US & Canada"...) still match, so filters saved before December 2026 keep working.
export const LEGACY_LOC = ["Rest of Europe", "US & Canada", "Asia-Pacific", "Rest of world"];
export const LOC_TAIL = ["Remote", "Not specified"];
export const LOC = ["UK", ...LOC_TAIL];
const SHORT = { GB: "UK", US: "United States", AE: "UAE", KR: "South Korea", CZ: "Czechia", HK: "Hong Kong" };
let names = null;
export function countryLabel(cc) {
  if (!cc) return "";
  if (SHORT[cc]) return SHORT[cc];
  try {
    names = names || new Intl.DisplayNames(["en-GB"], { type: "region" });
    return names.of(cc) || cc;
  } catch {
    return cc;
  }
}
// "Remote" means remote work someone living in the UK can do: not a US-only or Asia-only remote role.
export const remoteOk = (it) => !!it.remote && (!it.country || it.country === "GB" || it.region === "EU");
export function locs(it) {
  const out = [];
  if (remoteOk(it)) out.push("Remote");
  const cc = it.country, r = it.region;
  if (cc) out.push(countryLabel(cc));
  if (cc && cc !== "GB" && cc !== "NL" && cc !== "IE") {
    if (r === "EU") out.push("Rest of Europe");
    else if (r === "US" || r === "Canada") out.push("US & Canada");
    else if (r === "Asia-Pacific") out.push("Asia-Pacific");
    else if (r === "Other") out.push("Rest of world");
  }
  if (!cc && !remoteOk(it)) out.push("Not specified");
  return out;
}
export const ROLES = ["Journalism", "Comms & policy", "Data & research", "Academia & PhDs", "Tech & AI", "Other"];
export const roleOf = (it) => it.role || (it.category === "phd" ? "Academia & PhDs" : "Other");
export const VISA = { "meets": "Meets main threshold", "lower-rate": "Meets a lower rate", "depends": "Depends on offer", "below": "Below threshold", "unknown": "Pay not stated" };
export const HOURS = { fits: "20 hours a week or less", full: "Full-time or over 20 hours", check: "Ask about hours", unknown: "Hours not stated" };
export const POSTED = { any: ["Any time", Infinity], "1h": ["Last hour", 3600e3], "24h": ["Last 24 hours", 864e5], "7d": ["Last 7 days", 6048e5] };
export const CLOSING = { any: ["Any time", Infinity], "7d": ["Within 7 days", 7], "30d": ["Within 30 days", 30] };
export const SORTS = { best: "Best match", new: "Newest", closing: "Closing soon", conf: "Most confident", pay: "Pay listed first", org: "Organisation A–Z" };

// These shortcuts replace the category switches but keep the user's narrower subject and evidence filters.
// One-tap views on top of everything else. Each adds to the other filters.
const inWales = (it) => /\b(?:wales|cymru|cardiff|caerdydd|swansea|newport|bridgend|wrexham|bangor|aberystwyth|llan\w+|pontypridd|barry)\b/i.test(`${it.location} ${(it.variants || []).map((v) => v.location).join(" ")}`);
export const QUICK = {
  today: { label: "New today", test: (it, now) => now - (Date.parse(it.first_seen_at || "") || 0) < 864e5 },
  week: { label: "Closing this week", test: (it) => { const d = daysLeft(it.deadline); return d !== null && d >= 0 && d <= 7; } },
  wales: { label: "Cardiff & Wales", test: inWales },
  london: { label: "London", test: (it) => /\blondon\b/i.test(`${it.location} ${(it.variants || []).map((v) => v.location).join(" ")}`) },
  remote: { label: "Work from home", test: (it) => remoteOk(it) },
  newsroom: { label: "Newsroom jobs", test: (it) => isWork(it) && roleOf(it) === "Journalism" },
  entry: { label: "Junior & trainee", test: (it) => isWork(it) && /\b(?:junior|trainee|graduate|assistant|entry[- ]level|early careers?|intern(?:ship)?)\b/i.test(it.title) },
  visapay: { label: "Pays enough for a visa", test: (it) => ["meets", "lower-rate"].includes(it.visa_pay?.status) },
  languages: { label: "Bangla, Hindi or Urdu", test: (it) => /\b(?:bengali|bangla|hindi|urdu|south asian?)\b/i.test(`${it.title} ${it.summary || ""}`) },
  money: { label: "Grants & fellowships", test: (it) => it.category === "fellowship" },
};
// Adverts marked "Not for me" stay hidden in this browser until brought back.
const gone = new Set(store.get("dismissed", []));
export const dismissed = {
  has: (id) => gone.has(id),
  add(id) { gone.add(id); store.set("dismissed", [...gone].slice(-2000)); emit("filters:change"); },
  undo(id) { gone.delete(id); store.set("dismissed", [...gone]); emit("filters:change"); },
  clear() { gone.clear(); store.set("dismissed", []); emit("filters:change"); },
  count: (items) => items.reduce((n, it) => n + gone.has(it.id), 0),
};
export const CATEGORY_RESET = { cat: "all", track: "", wfh: false, pt: false, spons: false, brand: false };
const ukLead = (it) => it.country === "GB" || (remoteOk(it) && !it.country && /worldwide|anywhere|global/i.test(it.location)
  && !/\b(?:US|EU|LATAM|APAC|Canada|India|Australia)[- ]only\b/i.test(it.location));
// Placements that take a whole year or a full summer can't be done alongside a full-time master's.
const LONG_PLACEMENT = /year in industry|placement year|industrial placement|(?:9|1[0-8])[- ]months?|summer|off-cycle|degree apprentice/i;
// A Student visa doesn't allow self-employment, so freelance and contractor adverts never count as work to take now.
const SELF_EMPLOYED = /freelanc|contractor|outside ir35|self[- ]employed/i;
const SHORT_PLACEMENT = /work experience|part[- ]time|insight (?:day|week)|spring week/i;
const cleared = (it) => ["meets", "lower-rate", "depends"].includes(it.visa_pay?.status);
const licensed = (it) => it.on_register || (it.checks || []).some((c) => /sponsor register/i.test(c));
export const TRACKS = {
  now: {
    label: "Fits me now",
    hint: "UK or worldwide remote work you could fit around the course: 20 hours a week or less, part-time, or short work experience. Confirm the hours before accepting.",
    test: (it) => isWork(it) && ukLead(it) && !it.student_work_restriction && !SELF_EMPLOYED.test(it.title) && !LONG_PLACEMENT.test(it.title)
      && (["fits", "check"].includes(it.hours?.status)
        || (it.category === "internship" && it.hours?.status === "unknown" && (SHORT_PLACEMENT.test(it.title) || remoteOk(it)))),
  },
  "sponsored-uk": {
    label: "Sponsored UK jobs",
    hint: "UK jobs whose advert offers sponsorship, or whose employer holds a sponsor licence and pays enough for a visa. A licence doesn't mean this role is sponsored, so ask.",
    test: (it) => it.category === "job" && it.country === "GB" && !restricted(it) && !it.grad_only
      && (it.sponsorship?.status === "offered" || (licensed(it) && cleared(it))),
  },
  "remote-pt": {
    label: "Remote part-time internships",
    hint: "UK and worldwide remote leads. Choose “UK roles stating 20h or less” for explicit weekly hours.",
    test: (it) => it.category === "internship" && remoteOk(it) && ukLead(it) && !it.student_work_restriction
      && ["fits", "check"].includes(it.hours?.status)
      && (!/\bhybrid\b/i.test(it.location) || /fully remote|remote option/i.test(it.location)),
  },
  summer: {
    label: "Summer internships",
    hint: "UK and worldwide remote summer placements. On a taught master's, summer usually counts as study time, so full-time ones may not be allowed. Ask Cardiff's visa team first.",
    test: (it) => it.category === "internship" && it.pathway === "summer" && ukLead(it) && !it.student_work_restriction,
  },
  graduate: {
    label: "Graduate schemes",
    hint: "UK graduate roles in your fields. Check degree requirements, work rights and the start date.",
    test: (it) => it.category === "job" && it.country === "GB" && it.pathway === "graduate",
  },
  funded: {
    label: "Funded PhDs",
    hint: "Adverts mentioning funding, a salary or a stipend. Check international fee cover and department deadlines.",
    test: (it) => it.category === "phd" && it.pathway === "funded",
  },
};

// ---------------------------------------------------------------- state: address bar first, then this browser, then defaults
function migrate(s) {
  // filters saved by earlier versions of the site
  const out = { ...s };
  if (out.who === undefined && "intl" in out) out.who = out.intl === false ? "all" : "intl";
  if (Array.isArray(out.badges) && out.badges.length === 1 && out.badges[0] === "Verified") out.who = "confirmed";
  if (!out.loc && Array.isArray(out.regions)) {
    const map = { UK: ["UK"], EU: ["Netherlands", "Ireland", "Rest of Europe"], US: ["US & Canada"], Canada: ["US & Canada"], "Asia-Pacific": ["Asia-Pacific"], Remote: ["Remote"], Other: ["Rest of world"] };
    out.loc = [...new Set(out.regions.flatMap((r) => map[r] || []))];
  }
  for (const k of ["intl", "badges", "regions", "fields"]) delete out[k];
  return out;
}
function fromURL() {
  const p = new URLSearchParams(location.search), out = {};
  if (![...p.keys()].some((k) => k in DEFAULTS)) return null;
  for (const [k, v] of p) {
    if (!(k in DEFAULTS)) continue;
    if (LISTS.includes(k)) out[k] = v ? v.split(",") : [];
    else if (typeof DEFAULTS[k] === "boolean") out[k] = v === "1";
    else out[k] = v;
  }
  return out;
}
// December 2026: everything is shown by default (sponsored roles rank first and carry their badge). Browsers that saved the
// old default ("International-friendly", which hid roles that don't mention sponsorship) switch over once.
const VERSION = 3;
const saved = migrate(store.get("filters", {}));
if ((store.get("filters_v", 0) || 0) < VERSION) { saved.who = "all"; store.set("filters_v", VERSION); }
// A shared URL describes a complete search. Saved filters only apply on an unfiltered visit.
export const F = { ...DEFAULTS, ...(fromURL() || saved) };
for (const k of LISTS) if (!Array.isArray(F[k])) F[k] = [];
if (!Object.hasOwn(TRACKS, F.track)) F.track = "";
if (!Object.hasOwn(QUICK, F.quick)) F.quick = "";
if (!Object.hasOwn(WHO, F.who)) F.who = "all";
if (!Object.hasOwn(SORTS, F.sort)) F.sort = "best";
if (!Object.hasOwn(TOPICS, F.topic)) F.topic = "any";
if (!Object.hasOwn(EVIDENCE, F.evidence)) F.evidence = "any";
if (!Object.hasOwn(POSTED, F.posted)) F.posted = "any";
if (!Object.hasOwn(CLOSING, F.closing)) F.closing = "any";
if (!["all", "job", "internship", "fellowship", "phd"].includes(F.cat)) F.cat = "all";

export function queryString(f = F) {
  const p = new URLSearchParams();
  for (const [k, d] of Object.entries(DEFAULTS)) {
    const v = f[k];
    if (LISTS.includes(k)) { if (v.length) p.set(k, v.join(",")); }
    else if (typeof d === "boolean") { if (v) p.set(k, "1"); }
    else if (v !== d && v !== "") p.set(k, v);
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}
function syncURL() {
  try { history.replaceState(history.state, "", `${location.pathname}${queryString()}${location.hash}`); } catch { /* file:// or sandboxed */ }
}
export function setFilter(patch) { Object.assign(F, patch); store.set("filters", F); syncURL(); emit("filters:change"); }
export function resetFilters() { Object.assign(F, DEFAULTS, { sort: F.sort, who: F.who }); store.set("filters", F); syncURL(); emit("filters:change"); }
export function toggleIn(key, value) {
  const set = new Set(F[key]);
  set.has(value) ? set.delete(value) : set.add(value);
  setFilter({ [key]: [...set] });
}
export const activeCount = () => LISTS.reduce((n, k) => n + F[k].length, 0) + Number(!!F.track) + Number(!!F.quick) + Number(F.brand) + Number(F.pt) + Number(F.spons) + (F.wfh ? 1 : 0) + (F.posted !== "any") + (F.closing !== "any") + (F.salary ? 1 : 0) + (F.strong ? 1 : 0) + (F.topic !== "any") + (F.evidence !== "any");

// ---------------------------------------------------------------- matching
const when = (it) => Date.parse(it.posted_at || it.first_seen_at || "") || 0;
const terms = (q) => q.toLowerCase().split(/\s+/).filter(Boolean);

// US jobs that don't offer a visa stay out of the way until you pick the United States or search for something.
export const hiddenLongShot = (it, f = F) => !!it.long_shot && !f.q && !f.loc.some((l) => l === "United States" || l === "US & Canada");

export function matches(it, skip = "", now = Date.now(), f = F) {
  if (skip !== "cat" && f.track && !TRACKS[f.track].test(it)) return false;
  if (skip !== "cat" && f.cat !== "all" && it.category !== f.cat) return false;
  if (skip !== "cat" && f.wfh && !remoteOk(it)) return false;          // the Remote / WFH internships tab
  if (skip !== "cat" && f.pt && !partTimeOk(it)) return false;          // the Part-time tab
  if (skip !== "cat" && f.spons && !sponsoredOk(it)) return false;      // the Visa sponsorship tab
  if (skip !== "cat" && f.brand && !it.brand) return false;             // the Big brands tab
  if (gone.has(it.id)) return false;
  if (skip !== "quick" && f.quick && !QUICK[f.quick].test(it, now)) return false;
  if (skip !== "loc" && hiddenLongShot(it, f)) return false;
  if (skip !== "who" && !WHO[f.who].test(it)) return false;
  if (skip !== "topic" && f.topic !== "any" && !it.topics?.includes(f.topic)) return false;
  if (skip !== "evidence" && !EVIDENCE[f.evidence].test(it)) return false;
  if (skip !== "loc" && f.loc.length && !locs(it).some((l) => f.loc.includes(l))) return false;
  if (skip !== "roles" && f.roles.length && !f.roles.includes(roleOf(it))) return false;
  if (skip !== "visa" && f.visa.length && !f.visa.includes(it.visa_pay?.status)) return false;
  if (skip !== "hours" && f.hours.length && !f.hours.includes(it.hours?.status)) return false;
  if (skip !== "posted" && f.posted !== "any" && now - when(it) > POSTED[f.posted][1]) return false;
  if (skip !== "closing" && f.closing !== "any") {
    const d = daysLeft(it.deadline);
    if (d === null || d < 0 || d > CLOSING[f.closing][1]) return false;
  }
  if (skip !== "salary" && f.salary && !it.salary) return false;
  if (skip !== "strong" && f.strong && !((it.fit ?? 0) >= 60)) return false;
  if (skip !== "q" && f.q) {
    const hay = `${it.title} ${it.org} ${it.location} ${it.role || ""} ${it.field} ${it.team || ""} ${(it.topics || []).map((topic) => TOPICS[topic] || "").join(" ")} ${it.summary || ""} ${(it.variants || []).map((v) => v.location).join(" ")}`.toLowerCase();
    if (!terms(f.q).every((t) => hay.includes(t))) return false;
  }
  return true;
}

// "Best match": the profile match, then what matters most for this search: data journalism, OSINT and data-analyst roles,
// work in the UK (or remote from it), adverts that offer sponsorship or employers on the sponsor register, and fresh listings.
// Roles abroad that say nothing about sponsorship sink to the bottom instead of leading the list.
export function rank(it, now = Date.now()) {
  let r = it.fit ?? 0;
  if ((it.topics || []).some((t) => FOCUS_TOPICS.includes(t))) r += 18;
  const offered = it.sponsorship?.status === "offered";
  if (it.country === "GB") r += 12;
  else if (remoteOk(it)) r += 6;
  else if (!offered) r -= 25;
  if (offered) r += 6;
  if (licensed(it)) r += 4;
  if (it.category === "internship") {
    r += 4;
    if (partTimeOk(it) && remoteOk(it)) r += 14;
    if (it.student_work_restriction) r -= 42;
    if (it.hours?.status === "full" && it.country === "GB") r -= 12;
  }
  if (it.pathway === "graduate" && it.country === "GB") r += 6;
  if (it.pathway === "funded") r += it.topics?.includes("media-phd") ? 20 : 7;
  if (it.application_checks?.some((line) => /2:1|return to study/.test(line))) r -= 10;
  if (it.student_hours_stated) r += 16;
  else if (partTimeOk(it)) r += 5;
  if (it.targeted_lead) r -= 8;
  if (it.long_shot) r -= 10;            // US, no visa in the advert: kept, but below everything workable from the UK
  const age = (now - when(it)) / 864e5;
  r += age <= 3 ? 6 : age <= 7 ? 3 : age > 21 ? -6 : 0;
  return Math.round(r);
}
const SORT_FNS = {
  best: (a, b) => b._rank - a._rank || (BADGE_ORDER[a.badge] ?? 9) - (BADGE_ORDER[b.badge] ?? 9) || when(b) - when(a),
  new: (a, b) => when(b) - when(a),
  closing: (a, b) => (a.deadline || "9999") .localeCompare(b.deadline || "9999") || (b.fit ?? -1) - (a.fit ?? -1),
  conf: (a, b) => (BADGE_ORDER[a.badge] ?? 9) - (BADGE_ORDER[b.badge] ?? 9) || (b.fit ?? -1) - (a.fit ?? -1),
  pay: (a, b) => (b.salary ? 1 : 0) - (a.salary ? 1 : 0) || (b.fit ?? -1) - (a.fit ?? -1),
  org: (a, b) => (a.org || "").localeCompare(b.org || "") || a.title.localeCompare(b.title),
};
export function apply(items) {
  const now = Date.now();
  const out = items.filter((it) => matches(it, "", now));
  for (const it of out) it._rank = rank(it, now);
  return out.sort(SORT_FNS[F.sort] || SORT_FNS.best);
}
export const baseTotal = (items) => count(items, DEFAULTS);      // what an unfiltered visit shows
export const nothingChosen = () => !activeCount() && F.cat === "all" && !F.wfh && F.who === "all" && !F.q;

// Six places to start, one per kind of opportunity, never the same advert twice.
export function picks(items) {
  const now = Date.now(), used = new Set();
  const pool = items.filter((it) => matches(it, "", now, DEFAULTS)).map((it) => [rank(it, now), it]).sort((a, b) => b[0] - a[0]).map(([, it]) => it);
  const rows = [
    ["You could do this now", { track: "now" }, (it) => TRACKS.now.test(it)],
    ["Sponsored route", { track: "sponsored-uk" }, (it) => TRACKS["sponsored-uk"].test(it)],
    ["Closing soon", { quick: "week" }, (it) => QUICK.week.test(it)],
    ["Internship", { cat: "internship" }, (it) => it.category === "internship" && it.country === "GB" && !it.student_work_restriction],
    ["Reporting money", { cat: "fellowship" }, (it) => it.category === "fellowship"],
    ["PhD", { cat: "phd" }, (it) => it.category === "phd"],
  ];
  return rows.map(([label, patch, test]) => {
    const it = (patch.track === "now" && pool.find((x) => !used.has(x.id) && test(x) && x.hours?.status === "fits")) || pool.find((x) => !used.has(x.id) && test(x));
    if (it) used.add(it.id);
    return { label, patch, it };
  }).filter((x) => x.it);
}
export const count = (items, f) => { const now = Date.now(); let n = 0; for (const it of items) if (matches(it, "", now, f)) n++; return n; };

// counts for each option, given every other active filter (so the numbers predict the result)
export function facetCounts(items, facet, keyFn) {
  const now = Date.now(), c = {};
  for (const it of items) {
    if (!matches(it, facet, now)) continue;
    for (const k of [].concat(keyFn(it))) if (k) c[k] = (c[k] || 0) + 1;
  }
  return c;
}

// ---------------------------------------------------------------- active filters as removable chips, and ways out of an empty result
export function activeChips() {
  const chips = [];
  const label = { job: "Jobs", internship: "Internships", fellowship: "Fellowships", phd: "PhDs" };
  if (F.track) chips.push({ text: TRACKS[F.track].label, patch: { track: "" } });
  if (F.quick) chips.push({ text: QUICK[F.quick].label, patch: { quick: "" } });
  if (F.brand) chips.push({ text: "Big brands", patch: { brand: false } });
  if (F.cat !== "all") chips.push({ text: label[F.cat] || F.cat, patch: { cat: "all", wfh: false, pt: false } });
  if (F.topic !== "any") chips.push({ text: TOPICS[F.topic], patch: { topic: "any" } });
  if (F.evidence !== "any") chips.push({ text: EVIDENCE[F.evidence].label, patch: { evidence: "any" } });
  if (F.wfh) chips.push({ text: "Remote / WFH", patch: { wfh: false } });
  if (F.pt) chips.push({ text: "UK part-time leads", patch: { pt: false } });
  if (F.spons) chips.push({ text: "Sponsorship leads", patch: { spons: false } });
  for (const v of F.loc) chips.push({ text: v, patch: { loc: F.loc.filter((x) => x !== v) } });
  for (const v of F.roles) chips.push({ text: v, patch: { roles: F.roles.filter((x) => x !== v) } });
  for (const v of F.visa) chips.push({ text: `Visa pay: ${VISA[v] || v}`, patch: { visa: F.visa.filter((x) => x !== v) } });
  for (const v of F.hours) chips.push({ text: `Hours: ${HOURS[v] || v}`, patch: { hours: F.hours.filter((x) => x !== v) } });
  if (F.posted !== "any") chips.push({ text: `Posted: ${POSTED[F.posted][0].toLowerCase()}`, patch: { posted: "any" } });
  if (F.closing !== "any") chips.push({ text: `Closing ${CLOSING[F.closing][0].toLowerCase()}`, patch: { closing: "any" } });
  if (F.strong) chips.push({ text: "Strong matches", patch: { strong: false } });
  if (F.salary) chips.push({ text: "Pay listed", patch: { salary: false } });
  if (F.q) chips.push({ text: `“${F.q}”`, patch: { q: "" } });
  return chips;
}
export function suggestions(items) {
  // each active filter, and how many more listings removing it would show
  const base = count(items, F), out = [];
  if (F.who !== "all") out.push({ text: "Show everything", patch: { who: "all" } });
  for (const c of activeChips()) out.push({ text: `Remove ${c.text}`, patch: c.patch });
  return out.map((s) => ({ ...s, gain: count(items, { ...F, ...s.patch }) - base })).filter((s) => s.gain > 0).sort((a, b) => b.gain - a.gain).slice(0, 4);
}
