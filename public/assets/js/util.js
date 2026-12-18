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
  phd: { label: "PhD", plural: "PhDs", color: "var(--c-phd)" },
};
export const BADGE_ORDER = { "Verified": 0, "Likely": 1, "Check Description": 2 };

const OFFER = /\b(?:(?:we|this role|the employer) (?:can |will )?(?:offer|provide|sponsor|arrange)s?[^.!?]{0,65}(?:sponsor|visas?|certificate of sponsorship)|(?:sponsorship|certificate of sponsorship)[^.!?]{0,45}?(?:is available|available for|will be provided|is offered|:\s*yes))\b/i;
const NO_SPONSOR = /\b(?:no (?:visa )?sponsorship|without (?:visa |employer )?sponsorship|(?:cannot|can't|won't|will not|do not|unable to) [^.!?]{0,40}sponsor|sponsorship (?:is )?not available)\b/i;
const EVIDENCE = {
  offer: ["Advert offers sponsorship", "verified", "The advert says this role offers visa sponsorship. Read the conditions in the quoted wording."],
  mentions: ["Sponsorship mentioned", "likely", "The advert mentions visa sponsorship. Ask the employer how it applies to this role."],
  register: ["Licensed sponsor · ask about this role", "likely", "The employer appears on a sponsor register. Ask whether this role qualifies."],
  history: ["Employer has sponsored before", "likely", "The employer has previously sponsored visas. Ask about this opening."],
  board: ["Job-board sponsorship lead", "likely", "The listing came from a job-board sponsorship search. Check the employer's own advert."],
  mixed: ["Check sponsorship terms", "check", "Check the quoted wording and salary information with the employer."],
  noSponsor: ["No sponsorship", "route", "The advert rules out visa sponsorship. Check the required work rights before applying."],
  rights: ["Existing work rights required", "route", "The advert asks for existing work authorisation. Check the wording and hours before applying."],
  unknown: ["Sponsorship not stated", "check", "Check the employer's advert for its sponsorship policy."],
  funded: ["Funding stated", "verified", "The advert describes funding, a salary or a stipend. Check what it covers and who qualifies."],
  paid: ["Pay or costs covered", "verified", "The advert says fellows are paid or costs are covered. Check the amount and eligibility."],
  fundingLead: ["Funding lead", "likely", "The listing includes a funding clue. Check the details in the advert."],
  fundingUnknown: ["Funding not stated", "check", "Check the advert for funding terms."],
};

function listingEvidence(it) {
  const checks = new Set([...(it.checks || []), ...(it.signals || [])]);
  const has = (pattern) => [...checks].some((entry) => pattern.test(entry));
  const quotes = (it.clauses || []).join(" ");
  if (it.category === "phd" || it.category === "fellowship" || it.fellowship) {
    if (checks.has("Advert says fellows are paid or costs are covered")) return EVIDENCE.paid;
    if (checks.has("Advert states the PhD is funded") || has(/(?:stipend or salary|stipend or grant) amount given/i)) return EVIDENCE.funded;
    return it.badge === "Check Description" ? EVIDENCE.fundingUnknown : EVIDENCE.fundingLead;
  }
  const advertStatus = it.sponsorship?.status;
  if (advertStatus === "unavailable") return EVIDENCE.noSponsor;
  if (advertStatus === "existing-rights") return EVIDENCE.rights;
  if (it.contradiction || advertStatus === "conflicting") return EVIDENCE.mixed;
  if (advertStatus === "offered") return EVIDENCE.offer;
  if (advertStatus === "mentioned") return EVIDENCE.mentions;
  if (it.visa_route || it.grad_only || it.badge === "No sponsorship") {
    return NO_SPONSOR.test(quotes) || it.badge === "No sponsorship" ? EVIDENCE.noSponsor : EVIDENCE.rights;
  }
  if (!advertStatus && checks.has("Advert states visa sponsorship")) {
    if (it.visa_pay?.status === "below") return EVIDENCE.mixed;
    return OFFER.test(quotes) && !NO_SPONSOR.test(quotes) ? EVIDENCE.offer : EVIDENCE.mentions;
  }
  if (has(/sponsor register/i)) return EVIDENCE.register;
  if (checks.has("Job board flags the role as visa-sponsored")) return EVIDENCE.board;
  if (checks.has("Employer has sponsored visas before")) return EVIDENCE.history;
  return EVIDENCE.unknown;
}
export const badgeLabel = (it) => listingEvidence(it)[0];
export const badgeClass = (it) => listingEvidence(it)[1];
export const badgeHelp = (it) => listingEvidence(it)[2];

export function evidenceNotes(it) {
  const modelled = it.sponsorship?.status;
  return (it.signals || []).filter((signal) => signal !== "Remote" &&
    !(modelled && modelled !== "offered" && signal === "Advert states visa sponsorship")).map((signal) => {
    if (signal === "Job board flags the role as visa-sponsored") return "Found through a job-board sponsorship search";
    if (/open to you once|No sponsorship, but a Student or Graduate visa/i.test(signal)) return "Check the work-authorisation wording in the advert";
    return signal;
  });
}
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
  const d = Date.parse(dateStr + "T00:00:00Z");
  return Number.isFinite(d) ? Math.floor(d / 864e5) - Math.floor(Date.now() / 864e5) : null;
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
