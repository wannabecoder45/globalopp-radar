// Slide-over detail drawer: facts, why the badge, the advert text with sponsorship/funding
// phrases highlighted, and the "Who to Approach" playbook for this exact role.
import { $, esc, safeUrl, ago, fmtDate, flag, CAT, highlight, copy, fill, store, daysLeft, toast, badgeLabel, badgeHelp, evidenceNotes, badgeClass } from "./util.js?v=routes1";
import { state, loadDetail, tracker, STAGES } from "./store.js?v=routes1";

let lastFocus = null, openId = null;

export function initDrawer() {
  $("#scrim").addEventListener("click", closeAll);
  $("#drawer").addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const f = [...$("#drawer").querySelectorAll("a[href],button,select,input,textarea,[tabindex='0']")].filter((x) => !x.disabled && x.offsetParent);
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  });
}

export const drawerOpen = () => !$("#drawer").hidden;
export function closeAll() {
  $("#drawer").hidden = true;
  $("#filters").classList.remove("open");
  $("#scrim").hidden = true;
  openId = null;
  lastFocus?.focus?.({ preventScroll: true });
}

const titleFor = (field) => ({
  "Software & AI": ["Engineering Manager", "Recruiter", "Hiring Manager"],
  "Data & Journalism": ["Editor", "Head of Data", "Managing Editor"],
  "Finance & Econ": ["Head of", "Recruiter", "Campus Recruiter"],
  "Policy & Think Tanks": ["Director", "Programme Director", "Senior Fellow"],
  "Biotech & Healthcare": ["Principal Scientist", "Group Lead", "Talent Partner"],
  "Academia & PhDs": ["Professor", "Lecturer", "Principal Investigator"],
  "Design & Product": ["Design Manager", "Head of Design", "Product Lead"],
}[field] || ["Recruiter", "Hiring Manager"]);

const topicOf = (title) => title.replace(/\b(phd|studentship|fully[- ]funded|funded|position|candidate|vacancy|in|of|the|and|for|on|with|\d{4}(\/\d{2})?)\b/gi, " ")
  .replace(/[():,–—-]+/g, " ").replace(/\s+/g, " ").trim().split(" ").slice(0, 6).join(" ");

function finderLinks(it) {
  const g = (q) => `https://www.google.com/search?q=${encodeURIComponent(q)}`;
  const team = it.team ? ` "${it.team.split(",")[0]}"` : "";
  const titles = titleFor(it.field).map((t) => `"${t}"`).join(" OR ");
  const links = [
    ["Find hiring manager on LinkedIn", g(`site:linkedin.com/in/ "${it.org}"${team} (${titles})`), "i-user"],
    ["Find the team page", g(`"${it.org}"${team} team ${it.field === "Academia & PhDs" ? "group" : "careers"}`), "i-search"],
  ];
  if (it.category === "phd" || it.field === "Academia & PhDs") {
    const topic = topicOf(it.title);
    links.unshift(["Find the lab on Google Scholar", `https://scholar.google.com/scholar?q=${encodeURIComponent(`"${it.org.replace(/^The /, "")}" ${topic}`)}`, "i-book"]);
    if (it.domain) links.splice(1, 0, ["Find faculty in the department", g(`site:${it.domain} ${topic} (faculty OR staff OR people OR "principal investigator")`), "i-user"]);
  }
  return links;
}

function emailPatterns(domain, academic) {
  if (!domain) return [];
  return academic ? [`firstname.lastname@${domain}`, `f.lastname@${domain}`, `flastname@${domain}`]
                  : [`firstname.lastname@${domain}`, `firstname@${domain}`, `flastname@${domain}`, `firstnamelastname@${domain}`];
}

export async function openDrawer(it) {
  if (!it) return;
  lastFocus = document.activeElement;
  openId = it.id;
  const d = $("#drawer");
  const url = safeUrl(it.apply_url || it.url);
  const board = it.apply_url ? safeUrl(it.url) : "";
  const host = (u) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };
  const field = state.outreach?.fields?.find((f) => f.name === it.field) || state.outreach?.fields?.[0];
  const me = { YourName: store.get("me.name", ""), YourBackground: store.get("me.bg", "") };
  const vars = { Role: it.title, Organization: it.org, Field: it.field, ...me };
  const tr = tracker.get(it.id);
  const dl = daysLeft(it.deadline);
  const time = it.posted_at || it.first_seen_at;
  const academic = it.category === "phd" || /universit|college|institute/i.test(it.org);

  d.innerHTML = `
    <div class="d-head">
      <div class="badges"><span class="b cat"><i style="background:${CAT[it.category]?.color}"></i>${esc(CAT[it.category]?.label || it.category)}</span><span class="b ${badgeClass(it)}">${esc(badgeLabel(it))}</span></div>
      <button class="iconbtn" data-close aria-label="Close details"><svg><use href="#i-x"/></svg></button>
    </div>
    <div class="d-body">
      <h2 id="dTitle">${esc(it.title)}</h2>
      <p class="d-org"><b>${esc(it.org)}</b>${it.team ? ` · ${esc(it.team)}` : ""}</p>
      <dl class="facts">
        <div><dt>Location</dt><dd>${flag(it.country)} ${esc(it.location || it.country || "Not stated")}${it.remote ? " · Remote" : ""}</dd></div>
        <div><dt>${it.category === "phd" || it.category === "fellowship" ? "Stipend / salary" : "Pay"}</dt><dd>${esc(it.salary || "Not listed")}</dd></div>
        ${it.hours ? `<div class="wide"><dt>Work hours</dt><dd>${esc(it.student_work_restriction || (it.hours.status === "fits" && it.student_hours_stated !== true ? "Check the stated weekly hours and where the work is based." : it.hours.label))}</dd></div>` : ""}
        <div><dt>Posted</dt><dd>${esc(ago(time))}</dd></div>
        ${it.deadline ? `<div><dt>Deadline</dt><dd>${esc(fmtDate(it.deadline))}${dl !== null && dl >= 0 ? ` (${dl}d)` : ""}</dd></div>` : `<div><dt>Field</dt><dd>${esc(it.field)}</dd></div>`}
      </dl>
      <div class="d-actions">
        ${url ? `<a class="btn accent" href="${esc(url)}" target="_blank" rel="noopener" title="${esc(host(url))}">${board ? "Apply on the employer's site" : "Apply now"} <svg><use href="#i-ext"/></svg></a>` : ""}
        ${board ? `<a class="btn" href="${esc(board)}" target="_blank" rel="noopener">Listing on ${esc(host(board))}</a>` : ""}
        <select class="select" id="dStage" aria-label="Tracker stage"><option value="">Not saved</option>${STAGES.map((s) => `<option ${tr?.stage === s ? "selected" : ""}>${s}</option>`).join("")}</select>
      </div>

      ${it.application_checks?.length ? `<section class="sec"><h3>Before you apply</h3><ul>${it.application_checks.map((line) => `<li>${esc(line)}</li>`).join("")}</ul></section>` : ""}
      ${(it.variants || []).length > 1 ? `<section class="sec"><h3>Posted in ${it.variants.length} places</h3>
        <ul class="places">${it.variants.map((v) => `<li><a href="${esc(safeUrl(v.url))}" target="_blank" rel="noopener">${esc(v.location || "Location not stated")}</a></li>`).join("")}</ul></section>` : ""}
      ${(it.langs || []).length ? `<section class="sec"><h3>Languages</h3><p class="hint" style="margin:0">This role needs ${esc(it.langs.join(", "))}.</p></section>` : ""}
      ${it.visa_pay && it.visa_pay.status !== "n/a" && it.visa_pay.label ? `<section class="sec"><h3>Visa pay check: ${esc(it.visa_pay.rule)}</h3>
        <div class="why ${{ meets: "", "lower-rate": "likely", depends: "check", unknown: "check", below: "bad" }[it.visa_pay.status] ?? ""}">${esc(it.visa_pay.label)}</div>
        <p class="hint">Thresholds are set by the government and change, usually each spring. Confirm with the employer before applying.</p></section>` : ""}
      ${it.fit != null ? `<section class="sec"><h3>Match for you: ${esc(it.fit)} / 100</h3>
        <p class="hint" style="margin:0">${(it.fit_terms || []).length ? `Matches your profile on ${it.fit_terms.map(esc).join(", ")}.` : "Few overlaps with your profile."} Edit pipeline/profile.json to change what counts.</p></section>` : ""}
      <section class="sec"><h3>${esc(badgeLabel(it))}</h3>
        <p class="hint" style="margin:0 0 8px">${esc(badgeHelp(it))}</p>
        <div class="why ${badgeClass(it)}">${esc(evidenceNotes(it).join(" · ") || badgeLabel(it))}
          ${it.evidence ? `<p class="note">From the official page: “${esc(it.evidence)}”</p>` : ""}
          ${it.sponsorship?.quote ? `<ul><li>${highlight(it.sponsorship.quote)}</li></ul>`
            : (it.clauses || []).length ? `<ul>${it.clauses.map((c) => `<li>${highlight(c)}</li>`).join("")}</ul>` : ""}</div>
      </section>

      <section class="sec"><h3>The advert</h3><div class="desc" id="dDesc">Loading…</div>
        <button class="link" id="dMore" hidden>Show the full text</button></section>

      <section class="sec"><h3><svg><use href="#i-user"/></svg>Who to approach for this role</h3>
        ${field ? `<p class="hint" style="margin:0 0 8px">${esc(field.summary)}</p><ul class="who">${field.decision_makers.slice(0, 3).map((m) => `<li><b>${esc(m.title)}</b><span>${esc(m.why)}</span></li>`).join("")}</ul>
        <p class="hint">Channel: ${esc(field.channels.primary)}. ${esc(field.channels.timing)}</p>` : ""}
      </section>

      <section class="sec"><h3><svg><use href="#i-search"/></svg>Find the right person</h3>
        <div class="finder">${finderLinks(it).map(([l, h, i]) => `<a class="btn sm" href="${esc(h)}" target="_blank" rel="noopener"><svg><use href="#${i}"/></svg>${esc(l)}</a>`).join("")}</div>
        ${it.domain ? `<p class="hint">Common address formats at ${esc(it.domain)} (click to copy; check them before sending):</p>
        <div class="patterns">${emailPatterns(it.domain, academic).map((p) => `<button data-copy="${esc(p)}">${esc(p)}</button>`).join("")}</div>` : ""}
      </section>

      ${field ? `<section class="sec"><h3><svg><use href="#i-mail"/></svg>Outreach message</h3>
        <div class="tpl"><div class="tpl-head"><select class="select" id="dTpl" aria-label="Template">${field.templates.map((t, i) => `<option value="${i}">${esc(t.name)} · ${esc(t.channel)}</option>`).join("")}</select>
          <span style="display:flex;gap:6px"><button class="btn sm" id="dCopyTpl"><svg><use href="#i-copy"/></svg>Copy</button><a class="btn sm" id="dMail" href="#"><svg><use href="#i-mail"/></svg>Open in email</a></span></div>
          <div class="subj" id="dSubj"></div><pre id="dTplBody"></pre></div>
        <p class="hint">Fill in anything still in {{double braces}}. Set your name and background once on the Who to Approach page.</p>
      </section>` : ""}
    </div>`;
  d.hidden = false;
  $("#scrim").hidden = false;
  d.scrollTop = 0;
  d.focus();

  d.querySelector("[data-close]").onclick = closeAll;
  $("#dStage").onchange = (e) => {
    const v = e.target.value;
    if (!v) { tracker.remove(it.id); toast("Removed from tracker"); }
    else { tracker.has(it.id) ? tracker.move(it.id, v) : tracker.save(it, v); toast(`Tracker: ${v}`); }
  };
  d.querySelectorAll("[data-copy]").forEach((b) => (b.onclick = () => copy(b.dataset.copy, "Address format copied")));
  if (field) {
    const renderTpl = () => {
      const t = field.templates[+$("#dTpl").value];
      const subj = fill(t.subject || "", vars), body = fill(t.body, vars);
      $("#dSubj").textContent = subj ? `Subject: ${subj}` : "";
      $("#dTplBody").textContent = body;
      $("#dMail").href = `mailto:?subject=${encodeURIComponent(subj)}&body=${encodeURIComponent(body)}`;
      $("#dCopyTpl").onclick = () => copy((subj ? `Subject: ${subj}\n\n` : "") + body, "Message copied");
    };
    $("#dTpl").onchange = renderTpl;
    renderTpl();
  }

  const text = await loadDetail(it);
  if (openId !== it.id) return;            // another listing was opened meanwhile
  const desc = $("#dDesc");
  desc.innerHTML = text ? highlight(text) : esc(it.summary || "No description captured. Open the advert for the full details.");
  if (text && text.length > 1400) { $("#dMore").hidden = false; $("#dMore").onclick = () => { desc.classList.add("full"); $("#dMore").hidden = true; }; }
}
