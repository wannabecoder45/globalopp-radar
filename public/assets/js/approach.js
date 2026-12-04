// "Who to Approach": field-by-field decision makers, channels, timing and fill-in templates.
import { $, $$, esc, fill, copy, store } from "./util.js?v=labels1";
import { state } from "./store.js?v=labels1";

let current = store.get("approach.field", "Data & Journalism");

export function initApproach() {
  $("#meName").value = store.get("me.name", "");
  $("#meBg").value = store.get("me.bg", "");
  $("#meName").addEventListener("input", (e) => { store.set("me.name", e.target.value); renderField(); });
  $("#meBg").addEventListener("input", (e) => { store.set("me.bg", e.target.value); renderField(); });
  $("#fieldNav").addEventListener("click", (e) => { const b = e.target.closest("[data-field]"); if (b) { current = b.dataset.field; store.set("approach.field", current); renderApproach(); } });
  $("#fieldBody").addEventListener("input", (e) => { if (e.target.matches("[data-var]")) renderTemplates(); });
  $("#fieldBody").addEventListener("click", (e) => { const b = e.target.closest("[data-copytpl]"); if (b) copy(b.closest(".tpl").querySelector("pre").textContent, "Template copied"); });
}

export function renderApproach() {
  const od = state.outreach;
  if (!od) return;
  if (!od.fields.some((f) => f.name === current)) current = od.fields[0].name;
  const counts = {};
  state.items.forEach((i) => (counts[i.field] = (counts[i.field] || 0) + 1));
  $("#fieldNav").innerHTML = od.fields.map((f) => `<button data-field="${esc(f.name)}" aria-current="${f.name === current}">${esc(f.name)} <span class="count">${counts[f.name] || ""}</span></button>`).join("");
  $("#rules").innerHTML = od.general_rules.map((r) => `<li>${esc(r)}</li>`).join("");
  renderField();
}

function renderField() {
  const f = state.outreach?.fields.find((x) => x.name === current);
  if (!f) return;
  $("#fieldBody").innerHTML = `
    <h2>${esc(f.name)}</h2><p class="summary">${esc(f.summary)}</p>
    <div class="grid2">
      <div class="card"><h3 style="margin:0 0 10px;font-size:15px">Who decides</h3><ul class="who" style="padding:0;margin:0;display:grid;gap:6px">${f.decision_makers.map((m) => `<li><b>${esc(m.title)}</b><span>${esc(m.why)}</span></li>`).join("")}</ul></div>
      <div class="card"><h3 style="margin:0 0 10px;font-size:15px">How and when</h3><dl class="kv"><dt>Best channel</dt><dd>${esc(f.channels.primary)}</dd><dt>Also works</dt><dd>${esc(f.channels.secondary)}</dd><dt>Timing</dt><dd>${esc(f.channels.timing)}</dd></dl>
        <h3 style="margin:14px 0 6px;font-size:15px">What lands</h3><ul class="tips">${f.tips.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>
    </div>
    <div class="card"><h3 style="margin:0 0 4px;font-size:15px">Templates</h3><p class="hint" style="margin:0">Fill in the role and organisation; your name and background come from the boxes above.</p>
      <div class="tvars"><label>Role<input class="input" data-var="Role" placeholder="e.g. Data Journalist"></label><label>Organization<input class="input" data-var="Organization" placeholder="e.g. Financial Times"></label><label>Something specific of theirs<input class="input" data-var="Specific" placeholder="a story, paper, product or talk"></label></div>
      <div id="tpls" style="display:grid;gap:12px"></div></div>`;
  renderTemplates();
}

function renderTemplates() {
  const f = state.outreach.fields.find((x) => x.name === current);
  const vars = { Field: f.name, YourName: store.get("me.name", ""), YourBackground: store.get("me.bg", "") };
  $$("[data-var]").forEach((i) => { if (i.value.trim()) vars[i.dataset.var] = i.value.trim(); });
  $("#tpls").innerHTML = f.templates.map((t) => `<div class="tpl"><div class="tpl-head"><b style="font-size:14px">${esc(t.name)}</b><span style="display:flex;gap:8px;align-items:center"><span class="hint" style="margin:0">${esc(t.channel)}</span><button class="btn sm" data-copytpl><svg><use href="#i-copy"/></svg>Copy</button></span></div>
    ${t.subject ? `<div class="subj">Subject: ${esc(fill(t.subject, vars))}</div>` : ""}<pre>${esc(fill(t.body, vars))}</pre></div>`).join("");
}
