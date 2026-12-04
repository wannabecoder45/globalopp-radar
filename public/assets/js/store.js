// Data loading and the saved-roles tracker (kept in this browser only).
import { store, emit, badgeLabel } from "./util.js?v=labels1";

const BASE = (window.GOR && window.GOR.dataBase) || "data/";
export const state = { items: [], byId: new Map(), stats: null, outreach: null, generatedAt: null, loaded: false };
const details = new Map();

async function getJSON(path) {
  const r = await fetch(BASE + path + (path.includes("?") ? "&" : "?") + "v=" + Math.floor(Date.now() / 60000), { cache: "no-cache" });
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return r.json();
}

export async function loadData() {
  const [opp, stats, outreach] = await Promise.all([getJSON("opportunities.json"), getJSON("stats.json").catch(() => null), getJSON("outreach_directory.json")]);
  const changed = opp.generated_at !== state.generatedAt;
  state.items = opp.items || [];
  state.byId = new Map(state.items.map((i) => [i.id, i]));
  if (changed) { details.clear(); restoreSavedLinks(); }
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

function recordUrl(value) {
  try {
    const url = new URL(value);
    url.hash = "";
    url.pathname = url.pathname.replace(/\/$/, "") || "/";
    for (const key of [...url.searchParams.keys()]) {
      if (/^(utm_|gh_src$|lever-(source|origin)|fbclid$|gclid$|mc_cid$|mc_eid$)/i.test(key)) url.searchParams.delete(key);
    }
    url.searchParams.sort();
    return url.href;
  } catch {
    return "";
  }
}

function restoreSavedLinks() {
  const restored = Object.keys(T).filter((id) => id.length === 64 && !state.byId.has(id));
  if (!restored.length) return;
  const byUrl = new Map();
  for (const item of state.items) {
    for (const link of [item.url, ...(item.variants || []).map((variant) => variant.url)]) {
      const key = recordUrl(link);
      if (key) byUrl.set(key, item.id);
    }
  }
  let changed = false;
  for (const id of restored) {
    const next = byUrl.get(recordUrl(T[id].snap?.url));
    if (next && !T[next]) {
      T[next] = T[id];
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
      snap: { title: item.title, org: item.org, category: item.category, location: item.location, country: item.country, badge: item.badge, evidenceLabel: badgeLabel(item), salary: item.salary, url: item.url, deadline: item.deadline } };
    this.persist();
  },
  move(id, stage) { if (T[id]) { T[id].stage = stage; this.persist(); } },
  note(id, text) { if (T[id]) { T[id].notes = text; store.set("tracker", T); } },
  remove(id) { delete T[id]; this.persist(); },
  toggle(item) { this.has(item.id) ? this.remove(item.id) : this.save(item); return this.has(item.id); },
  persist() { store.set("tracker", T); emit("tracker:change"); },
};
