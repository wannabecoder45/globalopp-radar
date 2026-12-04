// Small shared helpers. Everything that turns data into HTML goes through esc().
export const $ = (s, el = document) => el.querySelector(s);
export const $$ = (s, el = document) => [...el.querySelectorAll(s)];
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "");
export const emit = (name, detail) => document.dispatchEvent(new CustomEvent(name, { detail }));
export const on = (name, fn) => document.addEventListener(name, (e) => fn(e.detail));

export const CAT = {
  job: { label: "Job", plural: "Jobs", color: "var(--c-job)" },
  internship: { label: "Internship", plural: "Internships", color: "var(--c-internship)" },
  fellowship: { label: "Fellowship", plural: "Fellowships", color: "var(--c-fellowship)" },
  phd: { label: "Funded PhD", plural: "Funded PhDs", color: "var(--c-phd)" },
};
export const BADGE = { "Verified": "verified", "Likely": "likely", "Check Description": "check" };
export const BADGE_ORDER = { "Verified": 0, "Likely": 1, "Check Description": 2 };
// What each badge means, in plain words. Jobs and internships are about visa sponsorship; fellowships and PhDs about funding.
export const BADGE_LABEL = {
  job: { "Verified": "Sponsorship confirmed", "Likely": "One sponsorship signal", "Check Description": "Sponsorship not stated" },
  phd: { "Verified": "Funding confirmed", "Likely": "One funding signal", "Check Description": "Funding not stated" },
};
export const BADGE_HELP = {
  job: {
    "Verified": "At least two independent checks agree (listed below) and nothing in the advert rules sponsorship out. Still confirm with the employer before you rely on it.",
    "Likely": "Only one check passed (below). Treat it as a lead, not a promise: ask the employer whether this role can be sponsored.",
    "Check Description": "No check passed: the advert doesn't mention sponsorship and the employer isn't on the UK or Dutch sponsor register. Don't assume sponsorship.",
  },
  phd: {
    "Verified": "At least two independent checks agree (listed below): for example, the advert says it is funded and names the funder or the stipend.",
    "Likely": "Only one funding check passed (below). Confirm the funding with the supervisor or graduate school.",
    "Check Description": "The advert doesn't say how the PhD is funded. Check before applying.",
  },
  fellowship: {
    "Verified": "At least two independent checks agree (listed below): for example, the page says fellows are paid and gives the stipend or names the funder.",
    "Likely": "Only one funding check passed (below). Confirm what the fellowship pays before you rely on it.",
    "Check Description": "The page doesn't say whether the fellowship is paid. Check before applying.",
  },
};
BADGE_LABEL.fellowship = BADGE_LABEL.phd;
const kind = (it) => (it.category === "phd" || it.category === "fellowship" ? it.category : "job");
const ROUTE = "Student or Graduate visa route";
// the only check is the sponsor register: the employer can sponsor, but this advert says nothing about it
const registerOnly = (it) => kind(it) === "job" && it.badge === "Likely" && (it.signals || []).length === 1 && /sponsor register/i.test(it.signals[0]);
const GRAD = "Graduate visa route";
export const badgeLabel = (it) => (it.funding_or_visa || (it.grad_only && it.badge === "Check Description" ? GRAD
  : it.visa_route && it.badge === "Check Description" ? ROUTE
  : registerOnly(it) ? "Licensed sponsor, ask first" : BADGE_LABEL[kind(it)][it.badge] || it.badge));
export const badgeClass = (it) => (it.visa_route && it.badge === "Check Description" ? "route" : BADGE[it.badge] || "check");
const fundingHelp = {
  "Explicitly Sponsored": "The advert states that this role offers visa sponsorship.",
  "Fully Funded": "The advert states salaried doctoral employment or funding that covers tuition and living costs.",
  "International Eligible": "The programme advertises funding and eligibility for international applicants.",
};
export const badgeHelp = (it) => (fundingHelp[it.funding_or_visa] || (it.grad_only && it.badge === "Check Description"
  ? "The employer won't sponsor a visa or wants existing right to work in the UK. The Graduate visa you can get after your course (from September 2027) gives you that right for two years without a sponsor, so you can apply for roles like this then."
  : it.visa_route && it.badge === "Check Description"
  ? "The employer won't sponsor a visa or asks for existing right to work. A Student visa (up to 20 hours a week in term time, full-time in official vacations and after your course ends) or a Graduate visa gives you that right in the UK."
  : registerOnly(it) ? "The employer holds a sponsor licence (it is on the official register), but this advert says nothing about sponsoring this role. Treat it as a lead and ask before you apply."
  : BADGE_HELP[kind(it)][it.badge] || ""));
export const REGIONS = ["UK", "EU", "US", "Canada", "Asia-Pacific", "Remote", "Other"];
export const FIELDS = ["Software & AI", "Data & Journalism", "Finance & Econ", "Policy & Think Tanks", "Biotech & Healthcare", "Academia & PhDs", "Design & Product"];

export const store = {
  get(k, d) { try { const v = localStorage.getItem("gor." + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("gor." + k, JSON.stringify(v)); } catch { /* storage full or blocked */ } },
};

export function ago(iso, now = Date.now()) {
  const t = Date.parse(iso || "");
  if (!t) return "";
  const s = Math.max(0, (now - t) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 86400 * 30) return `${Math.floor(s / 86400)}d ago`;
  return new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}
export const fmtDate = (iso) => (iso ? new Date(iso.length <= 10 ? iso + "T00:00:00Z" : iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "");
export const fmtShort = (d) => (d ? new Date(d + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "");
export function daysLeft(dateStr) {
  if (!dateStr) return null;
  const d = new Date(dateStr + "T23:59:59Z"), n = new Date();
  return Math.ceil((d - n) / 864e5);
}
export function flag(cc) {
  if (!cc || cc.length !== 2) return "";
  return String.fromCodePoint(...[...cc.toUpperCase()].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65));
}
export const initials = (org) => {
  const words = (org || "").replace(/^(the|university of)\s+/i, "").replace(/\(.*?\)|\(.*$/g, " ").split(/[\s/,-]+/).filter((w) => /\p{L}/u.test(w));
  if (!words.length) return "?";
  if (/^\p{Lu}{2,4}$/u.test(words[0])) return words[0].slice(0, 3);          // CNN, BBC, NTNU
  return words.slice(0, 2).map((w) => w.match(/\p{L}/u)[0]).join("").toUpperCase();
};

export function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("on");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("on"), 2200);
}

export async function copy(text, what = "Copied") {
  try { await navigator.clipboard.writeText(text); toast(what); }
  catch {
    const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); toast(what); } catch { toast("Copy blocked: select the text instead"); }
    ta.remove();
  }
}

export function csv(rows) {
  const cell = (v) => { const s = String(v ?? ""); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  return rows.map((r) => r.map(cell).join(",")).join("\r\n");
}
export function download(name, text, type = "text/csv") {
  const url = URL.createObjectURL(new Blob(["﻿" + text], { type: `${type};charset=utf-8` }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const fill = (tpl, vars) => tpl.replace(/\{\{(\w+)\}\}/g, (m, k) => (vars[k] ? vars[k] : m));

// sponsorship / funding phrases highlighted in descriptions (mirrors pipeline/classifier.py)
const POS = /(visa sponsorship|sponsorship (is )?available|(we|will|can|able to) (offer |provide )?(visa )?sponsor(ship)?|skilled worker (visa|route|sponsorship)|\bh-?1b\b|eu blue card|blue card|work permit|certificate of sponsorship|highly skilled migrant|visa support|fully[- ]funded|stipend|tuition (fee )?waiver|fees? (are |will be )?(covered|paid|waived)|marie (sk[lł]odowska-)?curie|\bmsca\b|salary scale|studentship|scholarship|\bukri\b|\besrc\b|\bepsrc\b|\bahrc\b|\bdfg\b|\bnwo\b)/gi;
const NEG = /((no|not able to|unable to|cannot|can't|will not|won't|do not|does not) (offer |provide )?(visa )?sponsor\w*|sponsorship (is )?not (available|offered)|without (visa )?sponsorship|must (already )?have (the )?right to work|must be (legally )?authori[sz]ed to work|citizenship (is )?required|self[- ]funded|home students only|uk students only)/gi;
const BOTH = new RegExp(`(${NEG.source})|(${POS.source})`, "gi");
export function highlight(text) {
  // one pass, so a negative phrase ("unable to offer visa sponsorship") is never also marked positive
  return esc(String(text || "").replace(/’/g, "'")).replace(BOTH, (m, neg) => (neg ? `<mark class="neg">${m}</mark>` : `<mark>${m}</mark>`));
}
