import { $, esc } from "./util.js";
const safe = (u) => {try { const p = new URL(u); return p.protocol === "https:" || p.protocol === "http:" ? p.href : "#"; } catch { return "#"; }};
const link = (name,url) => '<a href="' + esc(safe(url)) + '" target="_blank" rel="noopener noreferrer">' + esc(name) + '</a>';
async function json(path, fallback) {
  try {const r = await fetch(path, {cache:"no-cache"}); return r.ok ? await r.json() : fallback;} catch {return fallback;}
}
let registry = null;
function renderInstitutions() {
  if (!registry) return;
  const q = $("#institutionSearch").value.toLowerCase().trim();
  const rows = (registry.institutions || []).filter(x => [x.name,x.country,x.status,x.kind].join(" ").toLowerCase().includes(q));
  $("#institutions").innerHTML = '<p>' + rows.length + ' organisations match; showing up to 100.</p>' + rows.slice(0,100).map(x =>
     '<div class="discovery-row"><b>' + link(x.name,x.careers_url || x.website) + '</b><small>' + esc(x.country || 'Location unverified') + ' · ' + esc(x.kind || 'academic') + ' · ' + esc(x.status) + '</small></div>').join("");
}
export async function renderDiscovery() {
  const [catalog, data, research, bulk] = await Promise.all([json("source-catalog.json",[]),json("data/institutions.json",{}),json("data/research-intelligence.json",{}),json("data/bulk-board-summary.json",{})]);
  registry = data;
  $("#discoveryStats").innerHTML = '<h2>Coverage, not inflated vacancy counts</h2><p><b>' + (data.discovered || 0) + '</b> unique candidate websites discovered (' + (data.academic_discovered ?? data.discovered ?? 0) + ' academic, ' + (data.newsroom_discovered || 0) + ' newsroom) · <b>' + (data.checked || 0) + '</b> websites checked · <b>' + (data.career_pages || 0) + '</b> career links found · <b>' + (data.posting_sources || 0) + '</b> sources with matching structured ads. Target: ' + (data.target || 1500) + ' academic sites plus newsroom discovery. These are not all connected job boards.</p><small>Discovery is staggered and honours access restrictions. Latest data: ' + esc(data.generated_at || "awaiting the first discovery run") + '</small>';
  $("#discoveryStats").innerHTML += '<h3>Direct employer board crawl</h3><p><b>' + (bulk.candidates || 0).toLocaleString() + '</b> directory candidates · <b>' + (bulk.checked_distinct || 0).toLocaleString() + '</b> distinct boards attempted · <b>' + (bulk.reachable || 0).toLocaleString() + '</b> returned successfully · <b>' + (bulk.with_matches || 0) + '</b> with matching adverts. Last run: ' + (bulk.attempted_this_run || 0) + ' checked. Directory: ' + link("StoreSignal ATS job boards (CC BY 4.0)","https://github.com/storesignalhq/ats-job-boards") + '. Candidates are not verified openings.</p>';
  $("#sourceCatalog").innerHTML = catalog.map(g => '<h3>' + esc(g.group) + '</h3><div class="source-grid">' + g.items.map(x => '<div class="discovery-row"><b>' + link(x[0],x[1]) + '</b><small>' + esc(x[2]) + '</small></div>').join("") + '</div>').join("");
  $("#researchLeads").innerHTML = '<p>' + (research.leads || []).length + ' leads. Last refresh: ' + esc(research.generated_at || "not yet available") + '</p>' + (research.leads || []).slice(0,150).map(x => '<div class="discovery-row"><b>' + link(x.title,x.url) + '</b><small>' + esc(x.type) + ' · ' + esc(x.organisation) + ' · ' + esc(x.source) + '</small><p>' + esc(x.evidence) + '</p></div>').join("");
  $("#institutionSearch").oninput = renderInstitutions;
  renderInstitutions();
}
