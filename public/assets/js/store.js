// Data loading and the saved-roles tracker (kept in this browser only).
import { store, emit } from "./util.js";

const BASE = (window.GOR && window.GOR.dataBase) || "data/";
export const state = { items: [], byId: new Map(), stats: null, outreach: null, generatedAt: null, loaded: false };
const details = new Map();
const allowedFunding = {
  "Data Journalism": "Explicitly Sponsored",
  OSINT: "Explicitly Sponsored",
  "Funded PhD": "Fully Funded",
  "Fellowship & Grant": "International Eligible",
};

async function getJSON(path) {
  const r = await fetch(BASE + path + (path.includes("?") ? "&" : "?") + "v=" + Math.floor(Date.now() / 60000), { cache: "no-cache" });
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return r.json();
}

export async function loadData() {
  const [opp, stats, outreach] = await Promise.all([getJSON("opportunities.json"), getJSON("stats.json").catch(() => null), getJSON("outreach_directory.json")]);
  const changed = opp.generated_at !== state.generatedAt;
  const today = new Date().toISOString().slice(0, 10);
  state.items = (opp.schema_version === 2 ? opp.items : [])
    .filter((row) => allowedFunding[row.category] === row.funding_or_visa && row.funding_or_visa &&
      (row.deadline === "Rolling" || row.deadline >= today))
    .map((row) => {
      const meta = opp.metadata?.[row.id] || {};
      return { ...meta, ...row, org: row.organization, pillar: row.category, category: meta.listing_type,
        fit: row.match_score, fit_terms: row.matched_keywords,
        posted_at: meta.posted_at || row.posted_date, deadline: row.deadline === "Rolling" ? "" : row.deadline };
    });
  if (changed) details.clear();
  migrateSavedIds(state.items);
  state.byId = new Map(state.items.map((i) => [i.id, i]));
  state.stats = stats;
  state.outreach = outreach;
  state.generatedAt = opp.generated_at;
  state.loaded = true;
  return changed;
}

export async function loadDetail(item) {
  if (!item.source_key) return "";
  if (!details.has(item.source_key)) {
    details.set(item.source_key, getJSON(`details/${item.source_key}.json`).catch(() => ({})));
  }
  const shard = await details.get(item.source_key);
  return shard[item.id]?.text || "";
}

export const STAGES = ["Saved", "Outreached", "Applied", "Interview"];
let T = store.get("tracker", {});
function urlKey(url) {
  try {
    const link = new URL(url);
    link.hash = "";
    link.pathname = link.pathname.replace(/\/$/, "") || "/";
    for (const key of [...link.searchParams.keys()]) {
      if (/^(utm_|gh_src$|lever-(source|origin)|fbclid$|gclid$|mc_cid$|mc_eid$)/i.test(key)) link.searchParams.delete(key);
    }
    link.searchParams.sort();
    return link.href;
  } catch {
    return "";
  }
}

function migrateSavedIds(items) {
  const current = new Map();
  for (const item of items) {
    for (const url of [item.url, ...(item.variants || []).map((variant) => variant.url)]) current.set(urlKey(url), item.id);
  }
  let changed = false;
  for (const [id, saved] of Object.entries(T)) {
    if (id.length === 64) continue;
    const next = current.get(urlKey(saved.snap?.url));
    if (next && next !== id && !T[next]) {
      T[next] = saved;
      delete T[id];
      changed = true;
    }
  }
  if (changed) tracker.persist();
}

export const tracker = {
  all: () => T,
  get: (id) => T[id],
  has: (id) => Boolean(T[id]),
  save(item, stage = "Saved") {
    T[item.id] = { ...(T[item.id] || {}), stage, saved_at: T[item.id]?.saved_at || new Date().toISOString(), notes: T[item.id]?.notes || "",
      snap: { title: item.title, org: item.org, category: item.category, location: item.location, country: item.country, badge: item.badge, funding_or_visa: item.funding_or_visa, salary: item.salary, url: item.url, deadline: item.deadline } };
    this.persist();
  },
  move(id, stage) { if (T[id]) { T[id].stage = stage; this.persist(); } },
  note(id, text) { if (T[id]) { T[id].notes = text; store.set("tracker", T); } },
  remove(id) { delete T[id]; this.persist(); },
  toggle(item) { this.has(item.id) ? this.remove(item.id) : this.save(item); return this.has(item.id); },
  persist() { store.set("tracker", T); emit("tracker:change"); },
};
