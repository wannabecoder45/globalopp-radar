"""Pipeline tests: classifier rules, location parsing and full runs against simulated sources."""
import json

from pathlib import Path
import xml.etree.ElementTree as ET

import classifier
import focus
import geo
import scoring

REPO = Path(__file__).resolve().parent.parent
RULES = json.loads((REPO / "pipeline" / "sources.json").read_text())["settings"]["visa_rules"]


# ------------------------------------------------------------------ classifier
def item(title, text="", **kw):
    d = {"title": title, "text": text, "org": kw.pop("org", "Acme"), "remote": False}
    d.update(kw)
    return d


def test_sponsorship_badges():
    # one check is a lead, not a confirmation
    v = item("Engineer", "We offer visa sponsorship.")
    assert classifier.classify(v, {})[0] and v["badge"] == "Likely" and v["checks"] == ["Advert states visa sponsorship"] and v["clauses"]
    # two independent checks agree: confirmed
    v2 = item("Engineer", "We offer visa sponsorship.")
    assert classifier.classify(v2, {"sponsor_history": True})[0] and v2["badge"] == "Verified" and len(v2["checks"]) == 2
    v3 = item("Engineer", "Skilled Worker visa sponsorship is available.")
    v3["on_register"], v3["register_label"] = True, "On the UK licensed sponsor register"
    assert classifier.classify(v3, {})[0] and v3["badge"] == "Verified"
    # pay below the visa threshold contradicts it
    v3["visa_pay"] = {"status": "below"}
    classifier.settle(v3)
    assert v3["badge"] == "Likely" and any("below the visa threshold" in s for s in v3["signals"])
    for neg in ["Unfortunately, visa sponsorship cannot be offered for this role.", "Applicants who require sponsorship will not be considered.",
                "No sponsorship available.", "We are not in a position to offer visa sponsorship."]:
        assert classifier.classify(item("Editor", neg), {"sponsor_history": True}) == (False, "advert rules out sponsorship"), neg
    l = item("Engineer")
    assert classifier.classify(l, {"sponsor_history": True})[0] and l["badge"] == "Likely"
    c = item("Engineer")
    assert classifier.classify(c, {})[0] and c["badge"] == "Check Description"
    for neg in ["We are unable to sponsor visas.", "US citizenship required.", "This role does not offer visa sponsorship."]:
        n = item("Engineer", neg)
        assert classifier.classify(n, {"sponsor_history": True}) == (False, "advert rules out sponsorship"), neg
    for rtw in ["Applicants must be authorized to work in the US.", "You must already have the right to work in the UK."]:
        n = item("Engineer", rtw)
        assert classifier.classify(n, {"sponsor_history": True}) == (False, "asks for existing right to work"), rtw
    x = item("Editor", "Visa sponsorship is available. You must have the right to work in the UK.")
    x["on_register"] = True
    assert classifier.classify(x, {"sponsor_history": True})[0] and x["badge"] == "Likely" and x["contradiction"]
    assert "Advert states visa sponsorship" not in x["checks"]
    i = item("Editorial Intern", "We cannot offer visa sponsorship. You must have the right to work in the UK.")
    i["country"] = "GB"
    assert classifier.classify(i, {})[0] and i["visa_route"] and i["badge"] == "Check Description"
    j = item("Editorial Intern", "We cannot offer visa sponsorship.")
    j["country"] = "US"
    assert classifier.classify(j, {}) == (False, "advert rules out sponsorship")


def test_explicit_offer_requires_advert_evidence():
    cases = {
        "We can provide visa sponsorship for this role.": "offered",
        "Visa sponsorship may be considered for the right candidate.": "mentioned",
        "This role does not qualify for Skilled Worker Visa sponsorship.": "unavailable",
        "Visa Sponsorship Available: No Is a Shared Job: No": "unavailable",
        "Sponsorship: Not available.": "unavailable",
        "We offer visa sponsorship. Candidates must already hold an unrestricted right to work.": "conflicting",
        "This role is eligible for a Skilled Worker visa.": "mentioned",
        "Do you require visa sponsorship?": "mentioned",
        "We provide immigration assistance and relocation tips.": "mentioned",
        "Relocation expenses are provided.": "unstated",
    }
    for text, status in cases.items():
        evidence = focus.sponsorship(text)
        assert evidence["status"] == status
        assert bool(evidence["quote"]) == (status != "unstated")
    advert = "Part-time exam invigilator " * 20 + "Visa Sponsorship Available: No Is a Shared Job: No"
    assert "Visa Sponsorship Available: No" in focus.sponsorship(advert)["quote"]


def test_focused_topics_and_uk_hours_are_evidence_based():
    assert focus.topics(item("Open Source Reporting, Graphics"), "") == ["osint"]
    assert focus.topics(item("Integrity Investigator"), "You will oversee digital forensics.") == ["osint"]
    assert focus.topics(item("Assistant Editor, Visuals"), "") == ["data-journalism"]
    assert focus.topics(item("Video Producer"), "Our desk covers global news, and we produce visual investigations.") == []
    # checking your own copy is not verification work; checking other people's claims is
    assert focus.topics(item("Personal Finance Reporter"), "• Apply sound editorial judgement and rigorous fact-checking to ensure accuracy.") == []
    assert focus.topics(item("Reporter"), "You will fact-check viral claims and images circulating on social media.") == ["osint"]
    # a data journalist title counts even in a research company's comms team (GWI); other "journalist" roles there don't
    assert focus.topics(item("Senior Data Journalist"), "Join our PR & Comms team.") == ["data-journalism"]
    assert focus.topics(item("Content Journalist"), "Join our PR & Comms team.") == []
    assert focus.topics(item("PhD in Media and Communication Studies", category="phd"), "") == ["media-phd"]
    assert focus.topics(item("European Cross-border Grants", category="fellowship"), "Investigative reporting.") == ["journalism-funding"]
    for country, title, text, expected in [
        ("GB", "Data Journalism Intern", "Part-time. 16 to 20 hours per week.", True),
        ("GB", "Data Journalism Intern", "Part-time. 15 to 22 hours per week.", False),
        ("GB", "Data Journalism Intern", "Part-time. Two days a week.", False),
        ("GB", "OSINT Analyst", "This is a freelance contract for 15 hours per week.", False),
        ("GB", "Newsroom Intern", "Unpaid internship. 15 hours per week.", False),
        ("US", "Data Journalism Intern", "15 hours per week.", False),
    ]:
        row = item(title, text, country=country, category="internship", hours_raw=classifier.hours_of(title, text))
        focus.annotate(row, text)
        assert row["student_hours_stated"] is expected


def test_blue_card_and_h1b_signals():
    for txt in ["EU Blue Card support provided", "We sponsor H-1B visas", "Skilled Worker visa sponsorship is available"]:
        x = item("Engineer", txt)
        classifier.classify(x, {})
        assert x["checks"] == ["Advert states visa sponsorship"] and x["badge"] == "Likely", txt
    r = item("Engineer", "Relocation assistance included")            # relocation help is not visa sponsorship
    classifier.classify(r, {})
    assert r["badge"] == "Check Description"


def test_phd_funding_rules():
    v = item("PhD Studentship in AI", "Fully funded with a stipend.")
    assert classifier.classify(v, {"category": "phd"})[0] and v["badge"] == "Verified"
    l = item("PhD Studentship in history", "ESRC studentship.")
    assert classifier.classify(l, {"category": "phd"})[0] and l["badge"] == "Likely"
    s = item("PhD candidate", "", )
    assert classifier.classify(s, {"category": "phd", "salaried": True})[0] and s["badge"] == "Likely"
    assert classifier.classify(item("PhD in X", "Self-funded applicants only."), {"category": "phd"})[0] is False
    assert classifier.classify(item("PhD in X", "Fully funded, UK students only."), {"category": "phd"}) == (False, "home students only")


def test_categories_and_fields():
    assert classifier.category_of("Software Engineering Intern, Summer 2027") == "internship"
    assert classifier.category_of("Summer Analyst Programme") == "internship"
    assert classifier.category_of("PhD candidate in Media") == "phd"
    assert classifier.category_of("Data Journalist") == "job"
    assert classifier.category_of("Postdoc in media", "phd") == "job"
    assert classifier.category_of("Promovendus journalistiek", "phd") == "phd"
    assert classifier.field_of("Data Journalist") == "Data & Journalism"
    assert classifier.field_of("Quantitative Trader") == "Finance & Econ"
    assert classifier.field_of("Senior Product Designer") == "Design & Product"
    assert classifier.field_of("Policy Analyst, Elections") == "Policy & Think Tanks"
    assert classifier.field_of("Clinical Data Manager") == "Biotech & Healthcare"
    assert classifier.field_of("Machine Learning Engineer") == "Software & AI"
    assert classifier.is_fellowship("Journalism Fellowship 2027") and not classifier.is_fellowship("Research Fellow in Physics")


def test_salary_parsing():
    assert classifier.salary_of("Pay range $180,000 - $250,000 per year.") == "$180,000 - $250,000 per year"
    assert classifier.salary_of("Salary £45,000 - £55,000 per annum") == "£45,000 - £55,000 per annum"
    assert classifier.salary_of("stipend of £21,805 per annum").startswith("£21,805")
    assert classifier.salary_of("€60k–€80k") == "€60k–€80k"
    assert classifier.salary_of("Get a $5 credit") == ""


# ------------------------------------------------------------------ geo
def test_locations():
    assert geo.parse_location("London, UK") == ("GB", "UK", False)
    assert geo.parse_location("New York, NY")[:2] == ("US", "US")
    assert geo.parse_location("Toronto, ON")[:2] == ("CA", "Canada")
    assert geo.parse_location("Remote - US") == ("US", "US", True)
    assert geo.parse_location("Amsterdam")[:2] == ("NL", "EU")
    assert geo.parse_location("Bengaluru, India")[:2] == ("IN", "Asia-Pacific")
    assert geo.parse_location("Stockholm, Sweden")[:2] == ("SE", "EU")
    assert geo.parse_location("Somewhere", "DK")[:2] == ("DK", "EU")
    assert geo.parse_location("Fully remote")[2] is True
    assert geo.flag("GB") == "\U0001F1EC\U0001F1E7" and geo.flag("") == ""


# ------------------------------------------------------------------ full runs
def outputs(p):
    d = p.DATA
    return (json.loads((d / "opportunities.json").read_text()), json.loads((d / "stats.json").read_text()),
            json.loads((d / "outreach_directory.json").read_text()))


def test_full_run(pipeline):
    assert pipeline.run() == 0
    opp, stats, od = outputs(pipeline)
    t = {i["title"]: i for i in opp["items"]}

    assert t["Software Engineer, Payments"]["badge"] == "Verified"
    assert t["Software Engineer, Payments"]["region"] == "UK"
    assert "gh_src" not in t["Software Engineer, Payments"]["url"]
    assert t["Data Scientist, Risk"]["badge"] == "Likely" and t["Data Scientist, Risk"]["salary"].startswith("$180,000")
    assert t["Software Engineering Intern, Summer 2027"]["category"] == "internship"
    assert t["Software Engineering Intern, Summer 2027"]["country"] == "IE"
    assert t["Data Journalist"]["badge"] == "Likely"                                   # FT on UK register
    assert "On the UK licensed sponsor register" in t["Data Journalist"]["signals"]
    assert t["Data Journalist"]["field"] == "Data & Journalism"
    assert t["Backend Engineer"]["badge"] == "Likely" and t["Backend Engineer"]["salary"].startswith("€60,000")   # advert only: one check
    assert t["Senior UX Designer"]["remote"] and t["Senior UX Designer"]["field"] == "Design & Product"
    assert t["Research Engineer"]["salary"].startswith("$300K")
    assert t["Policy Analyst, Elections"]["badge"] == "Verified"
    assert t["PhD Studentship: Misinformation & AI in news"]["badge"] == "Verified"
    assert t["PhD Studentship: Misinformation & AI in news"]["deadline"]
    assert t["EPSRC Doctoral Landscape Award studentship in robotics"]["badge"] == "Likely"
    assert t["PhD candidate in Media and Democracy"]["org"] == "University of Amsterdam"
    assert t["PhD candidate in Media and Democracy"]["badge"] == "Verified"            # "Salary scale P" stated
    assert t["Postdoc in Computational Social Science"]["category"] == "job"          # staff post on a PhD site
    assert t["Postdoc in Computational Social Science"]["badge"] == "Check Description"   # being a university is no longer read as sponsorship
    for gone in ["Account Executive", "Hidden role", "PhD Studentship: Rural economics", "PhD Studentship: closed project"]:
        assert gone not in t, gone
    assert "Staff Engineer, Old Posting" in t      # an employer's own board lists only open jobs, so age alone doesn't remove it

    # details shard holds full text for the drawer
    shard = json.loads((pipeline.DETAILS / "greenhouse-stripe.json").read_text())
    assert "visa sponsorship" in shard[t["Software Engineer, Payments"]["id"]]["text"]
    # stats and health
    assert stats["total"] == len(opp["items"]) and stats["new_this_run"] == len(opp["items"])
    ghost = [s for s in stats["sources"] if s["name"] == "Ghost Co"][0]
    assert not ghost["ok"] and "404" in ghost["error"]
    assert stats["by_badge"]["Verified"] >= 4
    assert stats["dropped"]["advert rules out sponsorship"] == 2              # one board advert, one Arbeitnow advert
    # Arbeitnow: employer-flagged sponsorship, cross-checked with the Dutch register
    a = t["Data Analyst, Payments Insights"]
    assert a["badge"] == "Verified" and a["country"] == "NL"
    assert "Job board flags the role as visa-sponsored" in a["signals"] and a["badge"] == "Verified"   # flag + Dutch register
    assert "On the Dutch IND recognised sponsor register" in a["signals"]
    assert "Warehouse Operative" not in t
    # keyless sources report "needs a key", not a failure
    keyed = [s for s in stats["sources"] if s["type"] in ("adzuna", "reed", "jooble", "jsearch")]
    assert keyed and all(s["ok"] and s["status"] == "disabled" and "key" in s["error"] for s in keyed)
    # every listing carries a match score; RSS feeds are valid
    assert all(isinstance(i["fit"], int) for i in opp["items"])
    ET.fromstring((pipeline.DATA / "feed.xml").read_text())
    ET.fromstring((pipeline.DATA / "feed-best-matches.xml").read_text())
    # outreach directory published and complete
    assert {f["name"] for f in od["fields"]} == set(classifier.FIELDS)


def test_second_run_closes_removed_jobs_and_keeps_failed_boards(pipeline, monkeypatch):
    pipeline.run()
    first, _, _ = outputs(pipeline)
    seen = {i["id"]: i["first_seen_at"] for i in first["items"]}
    # Stripe removes the payments job; Spotify's board is down this hour
    gh = json.loads((pipeline.make_fake.__globals__["FIX"] / "gh_stripe.json").read_text())   # noqa
    gh["jobs"] = [j for j in gh["jobs"] if "Payments" not in j["title"]]
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"boards-api.greenhouse.io/v1/boards/stripe/": json.dumps(gh),
                                                               "api.lever.co/v0/postings/spotify": None,
                                                               "api.eu.lever.co/v0/postings/spotify": None}))
    pipeline.HEALTH.clear()
    pipeline.run()
    second, stats, _ = outputs(pipeline)
    titles = {i["title"] for i in second["items"]}
    assert "Software Engineer, Payments" not in titles          # closed by employer
    assert "Backend Engineer" in titles                         # board failed: kept from last run
    for i in second["items"]:
        if i["id"] in seen:
            assert i["first_seen_at"] == seen[i["id"]]
    assert stats["new_this_run"] == 0 and len(stats["history"]) == 2


def test_blocked_network_keeps_previous_data(pipeline, monkeypatch):
    pipeline.run()
    first, _, _ = outputs(pipeline)
    import requests

    def blocked(url, **kw):
        raise requests.exceptions.ProxyError("Tunnel connection failed: 403")
    monkeypatch.setattr(pipeline.S, "get", blocked)
    pipeline.HEALTH.clear()
    pipeline.run()
    second, stats, _ = outputs(pipeline)
    assert len(second["items"]) == len(first["items"])
    assert all(not s["ok"] for s in stats["sources"] if s["type"] != "register" and s["status"] != "disabled")
    assert any(s["error"] == "network blocked" for s in stats["sources"])


def test_org_name_does_not_decide_field():
    x = {"title": "Financial Times 6-month journalism fellowship", "text": "", "org": "Financial Times", "remote": False}
    classifier.classify(x, {"field": "Data & Journalism"})
    assert x["field"] == "Data & Journalism" and x["fellowship"]


# ------------------------------------------------------------------ pay, visa thresholds and personal fit
def test_pay_parsing():
    p = scoring.parse_pay("£45,000 - £55,000 per annum")
    assert (p["currency"], p["annual_min"], p["annual_max"], p["period"]) == ("GBP", 45000, 55000, "year")
    assert scoring.parse_pay("£18.50 per hour")["annual_min"] == 18.5 * 1950
    assert scoring.parse_pay("€4.500 per maand")["annual_min"] == 54000
    assert scoring.parse_pay("$150K – $200K")["annual_min"] == 150000
    assert scoring.parse_pay("£3,000 pcm")["annual_min"] == 36000
    assert scoring.parse_pay("Competitive") is None


def test_visa_pay_rules():
    job = lambda cc, salary="", **kw: {"category": "job", "country": cc, "salary": salary, **kw}
    status = lambda it: scoring.visa_pay(it, RULES)["status"]
    assert status(job("GB", "£45,000 a year")) == "meets"
    assert status(job("GB", "£35,000 a year")) == "lower-rate"               # new-entrant rate (Student/Graduate switchers)
    assert status(job("GB", "£30,000–£36,000 a year")) == "depends"
    assert status(job("GB", "£24,000 a year")) == "below"
    assert status(job("GB")) == "unknown"
    assert status(job("GB", "$90,000 a year")) == "unknown"                  # pay in another currency
    assert status(job("NL", "€6,000 per month")) == "meets"
    assert status(job("NL", "€3,500 per month")) == "lower-rate"
    assert status(job("NL", salary_min=60000, salary_max=60000)) == "lower-rate"   # annual figure from an API
    assert status(job("US", "$200,000")) == "n/a"
    assert status({"category": "phd", "country": "GB", "salary": "£20,780"}) == "n/a"
    assert "41,700" in scoring.visa_pay(job("GB", "£35,000 a year"), RULES)["label"]
    assert status(job("GB", "£2,500 a month bursary", fellowship=True)) == "n/a"   # fellowships use other routes


def test_visa_rule_amounts_are_not_salaries():
    assert classifier.salary_of("The role's occupation code is eligible with a going rate of £41,700.") == ""
    assert classifier.salary_of("Pay must meet the Skilled Worker threshold of £38,700 to be sponsored.") == ""
    assert classifier.salary_of("We offer visa sponsorship. Salary: £45,000 per annum").startswith("£45,000")


def test_profile_fit():
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    dj = {"title": "Data Journalist", "text": "Investigations desk. Python, data visualisation.", "category": "job", "country": "GB", "badge": "Likely"}
    sales = {"title": "Account Executive", "text": "Sales targets.", "category": "job", "country": "GB", "badge": "Verified"}
    eng = {"title": "Senior Backend Engineer", "text": "Python APIs, AI platform, data analysis, markets, trade.", "category": "job",
           "country": "GB", "badge": "Verified"}
    s_dj, hits = prof.score(dj)
    assert s_dj >= 70 and "data journalist" in hits
    assert prof.score(sales)[0] <= 15
    assert prof.score(eng)[0] <= 55                                            # body-only overlaps never make a strong match
    assert scoring.Profile({}).score(dj) == (None, [])


# ------------------------------------------------------------------ keyed APIs, registers, scheduling
def test_keyed_apis_registers_and_visa(pipeline, monkeypatch):
    for k in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "REED_API_KEY"):
        monkeypatch.setenv(k, "test")
    assert pipeline.run() == 0
    opp, stats, _ = outputs(pipeline)
    t = {i["title"]: i for i in opp["items"]}
    assert sum(1 for i in opp["items"] if i["title"] == "Data Journalist") == 1      # Adzuna copy of the FT advert merged
    g = t["Graduate Data Reporter"]
    assert g["badge"] == "Likely" and "On the UK licensed sponsor register" in g["signals"]
    assert g["visa_pay"]["status"] == "meets" and "utm_source" not in g["url"]
    assert t["Junior Research Analyst"]["visa_pay"]["status"] == "below"
    assert t["Policy Researcher"]["visa_pay"]["status"] == "unknown" and not t["Policy Researcher"]["salary"]   # Adzuna's predicted pay ignored
    nl = t["Payments Data Scientist"]
    assert nl["country"] == "NL" and nl["badge"] == "Likely" and "On the Dutch IND recognised sponsor register" in nl["signals"]
    assert nl["visa_pay"]["status"] == "lower-rate"
    r = t["Graduate Data Journalist"]
    assert r["visa_pay"]["status"] == "lower-rate" and r["deadline"] and r["fit"] >= 60
    assert not any(i["title"] == "Editorial Assistant" and i["org"] == "Old Co" for i in opp["items"])   # Reed advert past its closing date
    assert {s["status"] for s in stats["sources"] if s["type"] in ("adzuna", "reed")} == {"ok"}
    assert stats["by_visa_pay"]["meets"] >= 1 and stats["strong_matches"] >= 1
    best = ET.fromstring((pipeline.DATA / "feed-best-matches.xml").read_text())
    assert any("Graduate Data Journalist" in (i.findtext("title") or "") for i in best.iter("item"))


def test_slow_sources_run_on_schedule(pipeline, monkeypatch):
    for k in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "REED_API_KEY"):
        monkeypatch.setenv(k, "test")
    pipeline.run()
    for a in pipeline.CFG["apis"]:
        a["every_hours"] = 6
    monkeypatch.setattr(pipeline, "NOW", pipeline.NOW.replace(hour=13))
    assert not pipeline.due({"every_hours": 6}) and pipeline.due({"every_hours": 1})
    calls, fake = [], pipeline.make_fake()
    monkeypatch.setattr(pipeline.S, "get", lambda url, **kw: calls.append(url) or fake(url, **kw))
    pipeline.HEALTH.clear()
    pipeline.run()
    second, stats, _ = outputs(pipeline)
    assert not any(h in u for u in calls for h in ("adzuna", "reed.co.uk", "arbeitnow"))     # quota-limited APIs not called
    assert "Graduate Data Journalist" in {i["title"] for i in second["items"]}                # but their listings are kept
    assert {s["status"] for s in stats["sources"] if s["type"] in ("adzuna", "reed", "arbeitnow")} == {"scheduled"}
    monkeypatch.setenv("GOR_RUN_ALL", "1")
    assert pipeline.due({"every_hours": 6})


def test_profile_change_rescores_carried_listings(pipeline, monkeypatch):
    pipeline.run()
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"api.lever.co/v0/postings/spotify": None,
                                                               "api.eu.lever.co/v0/postings/spotify": None}))
    monkeypatch.setattr(pipeline, "PROFILE", pipeline.scoring.Profile({"interests": ["Backend"], "weights": {"interests": 4}}))
    pipeline.HEALTH.clear()
    pipeline.run()
    second, _, _ = outputs(pipeline)
    carried = next(i for i in second["items"] if i["title"] == "Backend Engineer")             # Spotify board down: carried over
    assert carried["fit_terms"] == ["Backend"]


def test_dutch_register_text_layout(pipeline, monkeypatch):
    rows = "".join(f"<div><span>Bedrijf {i} B.V.</span><span>{20000000 + i}</span></div>" for i in range(60))
    page = f"<html><body><div>Organisation</div><div>KVK number</div><div><span>Adyen N.V.</span><span>34259528</span></div>{rows}</body></html>"
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"ind.nl/en/public-register-recognised-sponsors/public-register-work": page}))
    names = pipeline.load_nl()
    assert "adyen" in names and len(names) == 61
    assert pipeline.on_register("Adyen N.V.", names) and not pipeline.on_register("Adyen Bank of Nowhere", names)


def test_switched_off_source_is_skipped(pipeline, monkeypatch):
    for k in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        monkeypatch.setenv(k, "test")
    for a in pipeline.CFG["apis"]:
        if a["type"] == "adzuna":
            a["enabled"] = False
    calls, fake = [], pipeline.make_fake()
    monkeypatch.setattr(pipeline.S, "get", lambda url, **kw: calls.append(url) or fake(url, **kw))
    pipeline.run()
    _, stats, _ = outputs(pipeline)
    assert not any("adzuna" in u for u in calls)
    assert {s["status"] for s in stats["sources"] if s["type"] == "adzuna"} == {"off"}
    real = json.loads((REPO / "pipeline" / "sources.json").read_text())
    assert all(a.get("enabled") is False for a in real["apis"] if a["type"] == "adzuna")    # paid now, so off by default


def test_arbeitnow_uk_jooble_jsearch_and_keys_never_leak(pipeline, monkeypatch):
    monkeypatch.setenv("JOOBLE_API_KEY", "jooble-secret-1234")
    monkeypatch.setenv("RAPIDAPI_KEY", "rapid-secret-5678")
    assert pipeline.run() == 0
    opp, stats, _ = outputs(pipeline)
    t = {i["title"]: i for i in opp["items"]}
    m = t["Graduate Data Analyst"]                                              # Arbeitnow UK
    assert m["country"] == "GB" and m["badge"] == "Likely" and m["source_key"] == "api-arbeitnow-gb"   # board flag only
    j = t["Data Journalist & Analyst"]                                          # Jooble: entities decoded
    assert j["org"] == "Northern News Ltd" and j["country"] == "GB" and j["posted_at"]
    assert j["visa_pay"]["status"] == "lower-rate"                              # £34,000 meets the new-entrant rate only
    r = t["Data Reporter"]                                                      # JSearch
    assert r["badge"] == "Likely" and r["salary"].startswith("£42,000") and r["visa_pay"]["status"] == "meets"   # advert only: one check
    assert {s["status"] for s in stats["sources"] if s["type"] in ("jooble", "jsearch")} == {"ok"}
    # the keys appear nowhere in the published data
    for f in pipeline.DATA.rglob("*"):
        if f.is_file():
            body = f.read_text()
            assert "jooble-secret-1234" not in body and "rapid-secret-5678" not in body, f.name
    assert pipeline.scrub("refused: https://uk.jooble.org/api/jooble-secret-1234") == "refused: https://uk.jooble.org/api/***"


def test_iso_handles_long_fractions():
    import importlib, sys
    fo = sys.modules.get("fetch_opportunities") or importlib.import_module("fetch_opportunities")
    assert fo.iso("2026-11-30T09:15:00.0000000") == "2026-11-30T09:15:00Z"
    assert fo.iso("30/11/2026") == "2026-11-30T00:00:00Z"


def test_listing_page_cards_with_empty_links(pipeline, monkeypatch):
    page = ("<html><body>"
            "<div class='card'><a href='/en/jobs/365868/assistant-professor-in-accounting/'></a><h3>Assistant Professor in Accounting</h3><p>Maastricht University</p></div>"
            "<div class='card'><a href='/en/jobs/365886/phd-project-does-interest-rate-risk-matter/'></a><p>Details</p></div>"
            "</body></html>")
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"academictransfer.com/en/jobs/": page}))
    src = {"name": "AcademicTransfer", "url": "https://www.academictransfer.com/en/jobs/", "key": "page-at", "kind": "page",
           "link_regex": "academictransfer\\.com/(en|nl)/jobs/\\d+/"}
    _, items = pipeline.fetch_page(src)
    assert [i["title"] for i in items] == ["Assistant Professor in Accounting", "Phd project does interest rate risk matter"]


def test_malformed_feed_is_still_read(pipeline, monkeypatch):
    bad = ('<?xml version="1.0"?><rss><channel><item><title>PhD fellowship in Media Studies</title>'
           '<link>https://employment.ku.dk/phd/?show=123</link><description>Fully funded. Closing date: 15 Jan 2099 \x0b a stray < here</description>'
           '<pubDate>Mon, 30 Nov 2026 10:00:00 GMT</pubDate></item></channel></rss>')
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"employment.ku.dk": bad}))
    src = {"name": "KU", "url": "https://employment.ku.dk/rss", "key": "feed-ku", "kind": "rss"}
    _, items = pipeline.fetch_feed(src)
    assert len(items) == 1
    it = items[0]
    assert it["title"] == "PhD fellowship in Media Studies" and it["url"].startswith("https://employment.ku.dk/phd")
    assert it["posted_at"].startswith("2026-11-30") and it["deadline"] == "2099-01-15" and "Fully funded" in it["text"]


def test_moved_board_reports_the_useful_error(pipeline, monkeypatch):
    import requests
    fake = pipeline.make_fake()

    def get(url, **kw):
        if "boards-api.eu.greenhouse.io" in url:
            raise requests.ConnectionError("HTTPSConnectionPool(host='boards-api.eu.greenhouse.io', port=443): Max retries exceeded")
        return fake(url, **kw)
    monkeypatch.setattr(pipeline.S, "get", get)
    pipeline.run()
    _, stats, _ = outputs(pipeline)
    ghost = [s for s in stats["sources"] if s["name"] == "Ghost Co"][0]
    assert "404" in ghost["error"]


def test_profile_keeps_compliance_and_quant_roles_down():
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    comp = {"title": "Compliance, International Investigations Associate", "category": "job", "country": "IE", "badge": "Likely",
            "text": "Investigate financial crime, AML and sanctions risk across markets."}
    quant = {"title": "Graduate Quantitative Researcher (2027 Start)", "category": "job", "country": "GB", "badge": "Verified",
             "text": "Research trading strategies with Python and statistics."}
    reporter = {"title": "Investigations Reporter", "category": "job", "country": "GB", "badge": "Likely",
                "text": "Investigative journalism, data analysis and FOI requests for our newsroom."}
    assert prof.score(comp)[0] < 40 and prof.score(quant)[0] < 40 and prof.score(reporter)[0] >= 70


# ------------------------------------------------------------------ journalism sources, honest badges, the relevance gate
def test_journalism_sources(pipeline):
    pipeline.run()
    opp, stats, _ = outputs(pipeline)
    t = {i["title"]: i for i in opp["items"]}
    r = t["Reporter"]                                                           # Reach plc via SmartRecruiters
    assert r["org"] == "Reach PLC" and r["url"].startswith("https://jobs.smartrecruiters.com/ReachPLC/744000101") and r["country"] == "GB"
    b = t["Snr Journalist Team Manager, BBC Verify"]                            # BBC Careers RSS
    assert b["location"] == "London, GB" and b["country"] == "GB"
    assert b["badge"] == "Likely" and "On the UK licensed sponsor register" in b["signals"]   # via register_name
    assert t["Junior Journalist Apprenticeship - BBC Radio Orkney"]["country"] == "GB"
    p = t["Reporter, The Pharmacist"]                                           # Journo Resources: "Title, Employer"
    assert p["org"] == "Cogora"
    assert t["Editorial Assistant"]["url"] == "https://www.totaljobs.com/job/editorial-assistant/acme-job108302798"
    intern = t["Journalism Intern"]
    assert intern["category"] == "internship" and intern["url"] == "https://uk.indeed.com/viewjob?jk=20b3fb63b28835bf"
    w = t["Parliamentary Researcher"]                                           # W4MP
    assert w["org"] == "Office of an MP" and w["location"] == "London" and w["salary"].startswith("£30,000") and w["deadline"]
    assert {s["status"] for s in stats["sources"] if s["type"] in ("smartrecruiters", "journoresources", "w4mp")} == {"ok"}


def test_relevance_gate_with_real_profile(pipeline, monkeypatch):
    monkeypatch.setattr(pipeline, "PROFILE", scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text())))
    pipeline.run()
    opp, stats, _ = outputs(pipeline)
    titles = {i["title"] for i in opp["items"]}
    for kept in ("Data Journalist", "Reporter", "Parliamentary Researcher", "Journalism Intern", "Editorial Assistant",
                 "Policy Analyst, Elections"):                  # Washington, DC, but the employer has sponsored visas before
        assert kept in titles, kept
    for gone in ("Backend Engineer", "Senior UX Designer", "Software Engineer, Payments", "Research Engineer", "Account Executive",
                 "Software Engineering Intern, Summer 2027"):
        assert gone not in titles, gone
    assert "Snr Journalist Team Manager, BBC Verify" in titles      # a team-manager post is a stretch now, shown lower down
    d = stats["dropped"]
    assert d.get("abroad, and nothing says the employer sponsors visas", 0) >= 1
    assert sum(d.get(k, 0) for k in ("a different profession (law, sales, engineering, design, finance)", "job title doesn't match your profile",
                                     "abroad, and nothing says the employer sponsors visas")) >= 6


def test_phd_gate_keeps_only_your_fields():
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    ok = {"title": "PhD Studentship: Misinformation and AI in news", "category": "phd", "country": "GB", "badge": "Verified", "text": "Fully funded."}
    farm = {"title": "Funded PhD: Soil microbiology and crop yield", "category": "phd", "country": "GB", "badge": "Verified", "text": "Agricultural science project."}
    assert prof.relevant(ok)[0]
    assert prof.relevant(farm) == (False, "PhD topic outside your fields")


# ------------------------------------------------------------------ international students first; "Coming up"
def test_international_signals_and_ranking():
    item = {"title": "Funded PhD in political communication", "org": "Cardiff University", "location": "Cardiff", "country": "GB",
            "text": "Fully funded studentship covering fees and stipend. International students are welcome to apply.", "salary": ""}
    keep, _ = classifier.classify(item, {"category": "phd", "field": "Academia & PhDs"})
    assert keep and item["intl"] and "Open to international students" in item["signals"]
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    base = {"title": "Data Analyst", "text": "", "category": "job", "country": "GB"}   # a mid-range score, well below the 100 cap
    stated, silent = dict(base, badge="Verified"), dict(base, badge="Check Description")
    assert prof.score(stated)[0] >= prof.score(silent)[0] + 10


def test_watchlist_and_archive(pipeline, monkeypatch):
    pipeline.run()
    w = json.loads((pipeline.DATA / "watchlist.json").read_text())
    visa = w["visa"][0]
    assert visa["updated_at"] and visa["note"] == "Updated salary thresholds." and visa["url"] == "https://www.gov.uk/skilled-worker-visa"
    prog = w["programmes"][0]
    assert prog["status"] == "open" and "deadline for applications is 15 January" in prog["evidence"] and prog["changed_at"] == ""
    # next day: the programme closes, and Spotify's board drops its listings
    closed = "<html><body><h1>Example Fellowship</h1><p>Applications have now closed. The next round opens in September.</p></body></html>"
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"fellowship.example.org/apply": closed, "api.lever.co/v0/postings/spotify": "[]"}))
    monkeypatch.setenv("GOR_RUN_ALL", "1")
    pipeline.HEALTH.clear()
    pipeline.run()
    prog = json.loads((pipeline.DATA / "watchlist.json").read_text())["programmes"][0]
    assert prog["status"] == "upcoming" and prog["opens"] == "September" and prog["changed_at"]   # closed, next round announced
    arch = json.loads((pipeline.DATA / "archive.json").read_text())["items"]
    gone = [a for a in arch if a["title"] == "Backend Engineer"]
    assert gone and gone[0]["last_seen"] and gone[0]["first_seen"]


def test_phd_gate_follows_the_dissertation():
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    phd = lambda title, text="Fully funded studentship.": {"title": title, "category": "phd", "country": "GB", "badge": "Verified", "text": text}
    assert prof.relevant(phd("PhD: Generative AI, platform claims and news coverage"))[0]
    assert prof.relevant(phd("Funded PhD: multilingual fairness and token limits in large language models"))[0]
    assert prof.relevant(phd("ESRC studentship in digital inequality and consumer protection"))[0]
    assert not prof.relevant(phd("PhD in robotics: language models for warehouse automation"))[0]
    assert not prof.relevant(phd("PhD in soil chemistry and crop yield"))[0]


def test_spam_language_and_blocked_advertisers():
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    base = lambda **kw: dict({"title": "Data Analyst Trainee", "org": "Acme", "category": "job", "country": "GB", "badge": "Check Description",
                              "text": "Analyse newsroom audience data with SQL."}, **kw)
    assert prof.relevant(base(org="ITOL Recruit")) == (False, "blocked advertiser (course seller)")
    spam = base(text="No experience needed (Ref: 6901). Our training provider will fund your course fees.")
    classifier.classify(spam, {})
    assert spam["spam"] and prof.relevant(spam) == (False, "training-course advert, not a job")
    ko = base(title="Producer", text="Fluent Korean is essential.")
    classifier.classify(ko, {})
    assert ko["langs"] == ["Korean"] and prof.relevant(ko) == (False, "needs a language you don't speak")
    bn = base(title="Journalist, BBC Bengali", text="Report for BBC Bengali audiences.")
    classifier.classify(bn, {})
    plain = base(title="Journalist", text="Report for BBC audiences.")
    classifier.classify(plain, {})
    assert bn["langs"] == ["Bengali"] and prof.relevant(bn)[0] and prof.match(bn)[0] > prof.match(plain)[0]
    fr = base(title="Stage en Communication", text=("Nous recherchons un stagiaire pour notre équipe. Vous êtes curieux et motivé, et vous avez une bonne "
                                                     "maîtrise des outils. La mission est basée à Paris avec une équipe dynamique pour les clients et les marques du groupe."))
    classifier.classify(fr, {})
    assert prof.relevant(fr) == (False, "advert not in English")


def test_world_locations():
    assert geo.parse_location("Riga, GB", "GB")[:2] == ("LV", "EU")           # BBC writes 'GB' after foreign bureaux
    assert geo.parse_location("Abuja, NG")[:2] == ("NG", "Other")
    assert geo.parse_location("Jerusalem") == ("", "Other", False)
    assert geo.parse_location("Dublin, Ohio, United States")[0] == "US"
    assert geo.parse_location("LU12BQ", "GB")[0] == "GB"


def test_programme_pages_listings_hours_and_collapse(pipeline, monkeypatch):
    monkeypatch.setenv("REED_API_KEY", "test")
    pipeline.run()
    items = {i["title"]: i for i in json.loads((pipeline.DATA / "opportunities.json").read_text())["items"]}
    f = items["Example Fellowship"]
    assert f["category"] == "fellowship" and f["badge"] == "Verified" and f["source_key"].startswith("prog-") and f["intl"]
    assert "deadline for applications is 15 January" in f["evidence"]
    court = items["Court Reporter"]
    assert court["also"] == 1 and {v["location"] for v in court["variants"]} == {"Leeds", "Birmingham"}
    intern = items["Editorial Intern"]
    assert intern["visa_route"] and intern["hours"]["status"] == "full" and "Sept 2027" not in intern["hours"]["label"]   # permissive profile
    remote = items["Remote Research Intern"]
    assert remote["remote"] and remote["hours"]["status"] == "fits"
    # the programme closes: its listing goes, and Coming up shows it as closed
    closed = "<html><body><h1>Example Fellowship</h1><p>Applications have now closed. The next round opens in September.</p></body></html>"
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"fellowship.example.org/apply": closed}))
    monkeypatch.setenv("GOR_RUN_ALL", "1")
    pipeline.HEALTH.clear()
    pipeline.run()
    titles = {i["title"] for i in json.loads((pipeline.DATA / "opportunities.json").read_text())["items"]}
    assert "Example Fellowship" not in titles
    prog = json.loads((pipeline.DATA / "watchlist.json").read_text())["programmes"][0]
    assert prog["status"] == "upcoming" and prog["opens"] == "September"


def test_programme_status_reads_dates(pipeline):
    nxt = pipeline.NOW.year + 1
    st = pipeline.programme_status(f"The 2027 fellowship is open. The deadline for applications is 15 January {nxt}.")
    assert st["status"] == "open" and st["deadline"] == f"{nxt}-01-15"
    st = pipeline.programme_status(f"Applications closed on 1 March {pipeline.NOW.year - 1}. Applications will open in January.")
    assert st["status"] == "upcoming" and st["opens"].startswith("January") and st["last_deadline"]
    st = pipeline.programme_status("Applications are now closed.")
    assert st["status"] == "closed"


def test_hours_rules():
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    h = lambda text, cat="internship": prof.hours_check({"category": cat, "hours_raw": classifier.hours_of("Intern", text)})
    assert h("Paid internship, 37.5 hours per week")["status"] == "full" and "Sept 2027" in h("37.5 hours per week")["label"]
    assert h("Part-time, 16 hours a week")["status"] == "fits"
    assert h("Two days per week")["status"] == "check" and h("3 days a week")["status"] == "check"
    assert h("Contracted weekly hours: 15–18\nSalary given as a full-time equivalent.")["h"] == 18
    assert h("At least 15 hours a week.")["status"] == "check"
    assert h("Working pattern: Full-time.\nYou will spend 10 hours a week writing briefs.")["status"] == "full"
    assert h("15 hours a week in December and 25 hours a week thereafter.")["status"] == "full"
    assert h("Full-time summer internship")["status"] == "full" and h("Flexible")["status"] == "unknown"
    assert h("Full-time role", cat="job") is None and h("Part-time, 12 hours a week", cat="job")["status"] == "fits"


def test_remote_internship_boards(pipeline):
    pipeline.run()
    items = {i["title"]: i for i in json.loads((pipeline.DATA / "opportunities.json").read_text())["items"]}
    w = items["Content Writing Intern"]
    assert w["remote"] and w["category"] == "internship" and w["hours"]["status"] == "fits" and "Worldwide" in w["location"]
    assert items["Research Intern"]["remote"] and "Europe" in items["Research Intern"]["location"]
    assert "Senior Editor" not in items                        # remote boards: internships only
    assert not any(i["title"] == "Editorial Intern" and "USA" in i["location"] for i in items.values())   # US-only roles dropped
    assert pipeline.remote_geo_ok("Worldwide") and pipeline.remote_geo_ok("") and pipeline.remote_geo_ok("Americas, Europe")
    assert not pipeline.remote_geo_ok("USA Only") and not pipeline.remote_geo_ok("LATAM")


def test_company_career_sites(pipeline):
    pipeline.run()
    items = {i["title"]: i for i in json.loads((pipeline.DATA / "opportunities.json").read_text())["items"]}
    r = items["Reuters News Internship Program 2027 - Finance & Markets, London"]
    assert r["category"] == "internship" and r["country"] == "GB" and r["org"] == "Reuters (Thomson Reuters)"
    assert r["hours"]["status"] == "full" and r["url"].startswith("https://thomsonreuters.wd5.myworkdayjobs.com/External_Career_Site/job/")
    assert r["posted_at"] and items["Desk Editor, AI News Production"]["country"] == "IN"
    b = items["2027 Summer News Internship"]
    assert b["org"] == "Bloomberg" and b["also"] == 1 and {v["location"] for v in b["variants"]} == {"London, United Kingdom", "New York, New York, United States of America"}
    assert pipeline.wd_posted("Posted 3 Days Ago") < pipeline.wd_posted("Posted Today")


def test_links_and_repeats(pipeline):
    assert not pipeline.deep_link("https://www.surrey.ac.uk/") and not pipeline.deep_link("https://www.surrey.ac.uk/postgraduate")
    assert pipeline.deep_link("https://www.surrey.ac.uk/fees-and-funding/studentships/ai-and-society-phd")
    assert pipeline.deep_link("https://www.businessinsider.com/work-at-business-insider?gh_jid=123")
    assert pipeline.title_key("Broadcast and Media Systems Technical Operator Apprenticeship - Level 3 - Belfast") == \
        pipeline.title_key("Broadcast and Media Systems Technical Operator Apprenticeship - Level 3 - Inverness - Gaelic")
    mk = lambda t, org, url, loc: {"id": url, "title": t, "org": org, "url": url, "location": loc, "badge": "Likely", "fit": 50}
    out = pipeline.collapse([mk("FT Sir Samuel Brittan Fellowship", "Financial Times", "https://www.journoresources.org.uk/job/x/", "London"),
                             mk("Sir Samuel Brittan Fellowship", "Financial Times", "https://journoresources.org.uk/job/x", "London"),
                             mk("Local News Multimedia Journalist (MMJ)", "Hearst", "https://h.example/1", "Greenville, SC"),
                             mk("Local News Multimedia Journalist", "Hearst", "https://h.example/2", "Westbrook, ME")], {})
    assert len(out) == 2


def test_jsearch_leaves_out_aggregator_only_jobs_and_merges_copies(pipeline, monkeypatch):
    """A job Google only knows through sign-up-walled aggregators (JobLeads, Jobrapido, BeBee) has no official page to send
    anyone to, and those copies go stale: it is left out, never linked to a Google search. Reworded copies of one advert
    with real links become one listing."""
    monkeypatch.setenv("RAPIDAPI_KEY", "k")
    desc = ("Join our newsroom as a data visualisation journalist, building interactive graphics, maps and charts "
            "that explain national news stories to millions of readers every day across print and digital.")
    rows = [
        {"job_title": "Data Visualisation Journalist", "employer_name": "News UK", "job_city": "London", "job_country": "GB",
         "job_publisher": "JobLeads", "job_apply_link": "https://www.jobleads.com/uk/job/1", "job_apply_is_direct": False,
         "apply_options": [{"publisher": "Jobrapido", "apply_link": "https://uk.jobrapido.com/1", "is_direct": False}], "job_description": desc},
        {"job_title": "Data Journalist", "employer_name": "Financial Times", "job_city": "London", "job_country": "GB",
         "job_publisher": "LinkedIn", "job_apply_link": "https://www.linkedin.com/jobs/view/9", "apply_options": [],
         "job_description": desc},
        {"job_title": "Data Journalist: Build Interactive Stories", "employer_name": "Financial Times", "job_city": "London",
         "job_country": "GB", "job_publisher": "FT careers", "job_apply_link": "https://ft.example.com/careers/9", "job_apply_is_direct": True,
         "apply_options": [], "job_description": desc},
    ]

    class Reply:
        def json(self):
            return {"status": "OK", "data": rows}
    monkeypatch.setattr(pipeline, "polite_get", lambda *a, **k: Reply())
    src = {"key": "jsearch", "type": "jsearch", "name": "JSearch", "country": "gb", "queries": ["data journalist jobs in United Kingdom"]}
    _, out = pipeline.fetch_jsearch(src)
    assert [(i["title"], i["url"]) for i in out] == [("Data Journalist: Build Interactive Stories", "https://ft.example.com/careers/9")]   # the employer's own page wins
    assert not any("google." in i["url"] for i in out)
    assert src["_diag"] == ('searches today (rows found): "data journalist jobs in United Kingdom" 3; '
                            "1 left out: only on sign-up-walled aggregators, with no link to the employer's own page; 1 duplicate copies merged")


def test_official_link_takes_the_employers_advert_from_a_job_board_page(pipeline):
    page = """<html><body><nav><a href="/find-a-job/jobs-board/">Jobs board</a><a href="https://www.nctj.com/courses/">Courses</a></nav>
      <h1>Data Journalist, Ignites and BoardIQ</h1><p>Employer: Financial Times</p>
      <a href="https://twitter.com/intent/tweet?url=https://www.nctj.com/jobs/x">Share</a>
      <a href="https://www.facebook.com/sharer.php?u=x">Share</a>
      <a href="https://www.ft.com/">FT homepage</a>
      <a href="https://uk.jobrapido.com/jobpreview/123">Also on Jobrapido</a>
      <a class="button" href="https://job-boards.eu.greenhouse.io/financialtimes33/jobs/5057317101">Apply for this job</a></body></html>"""
    link = pipeline.official_link(page, "https://www.nctj.com/jobs/data-journalist-ignites-and-boardiq-3")
    assert link == "https://job-boards.eu.greenhouse.io/financialtimes33/jobs/5057317101"
    # no button labelled Apply: a link to an applicant tracking system still counts; share links and homepages never do
    plain = page.replace("Apply for this job", "Financial Times careers")
    assert pipeline.official_link(plain, "https://www.nctj.com/jobs/x") == "https://job-boards.eu.greenhouse.io/financialtimes33/jobs/5057317101"
    assert pipeline.official_link(page.split('<a class="button"')[0], "https://www.nctj.com/jobs/x") == ""


def test_reed_keeps_the_employers_own_application_page(pipeline, monkeypatch, tmp_path):
    monkeypatch.setenv("REED_API_KEY", "reed-key")
    search = {"results": [{"jobId": 1, "jobTitle": "Data Journalist", "employerName": "Acme News", "locationName": "London",
                           "jobDescription": "Short.", "jobUrl": "https://www.reed.co.uk/jobs/data-journalist/1"},
                          {"jobId": 2, "jobTitle": "Data Reporter", "employerName": "Beta Media", "locationName": "London",
                           "jobDescription": "Short.", "jobUrl": "https://www.reed.co.uk/jobs/data-reporter/2"}]}
    details = {1: {"jobDescription": "A long advert about the data desk. " * 10, "externalUrl": "https://acme.workable.com/j/ABC123"},
               2: {"jobDescription": "A long advert about reporting. " * 10, "externalUrl": "https://www.reed.co.uk/jobs/data-reporter/2"}}

    class Reply:
        def __init__(self, data):
            self.data = data

        def json(self):
            return self.data
    monkeypatch.setattr(pipeline, "polite_get", lambda url, **kw: Reply(search if url.endswith("/search") else details[int(url.rsplit("/", 1)[1])]))
    src = {"key": "api-reed-gb", "name": "Reed (UK)", "type": "reed", "terms": ["data journalist"]}
    _, out = pipeline.fetch_reed(src)
    t = {i["title"]: i for i in out}
    assert t["Data Journalist"]["apply_url"] == "https://acme.workable.com/j/ABC123"
    assert t["Data Journalist"]["url"] == "https://www.reed.co.uk/jobs/data-journalist/1"         # the listing keeps its id
    assert t["Data Reporter"]["apply_url"] == ""                                                    # applied for on Reed itself
    # next run: the cached advert carries the link, so Reed isn't asked again
    pipeline.DETAILS.mkdir(parents=True, exist_ok=True)
    (pipeline.DETAILS / "api-reed-gb.json").write_text(json.dumps({
        pipeline.make_id(i["url"], i["title"], i["org"]): {"text": i["text"], "apply_url": i["apply_url"]} for i in out}))
    monkeypatch.setattr(pipeline, "polite_get", lambda url, **kw: Reply(search) if url.endswith("/search") else 1 / 0)
    _, again = pipeline.fetch_reed(src)
    assert {i["title"]: i["apply_url"] for i in again} == {"Data Journalist": "https://acme.workable.com/j/ABC123", "Data Reporter": ""}


def test_board_copy_and_employer_listing_become_one_row_with_the_employers_link(pipeline):
    nctj = {"id": "a", "title": "Data Journalist, Ignites and BoardIQ", "org": "Financial Times", "location": "London", "country": "GB",
            "url": "https://www.nctj.com/jobs/data-journalist-ignites", "apply_url": "https://job-boards.eu.greenhouse.io/financialtimes33/jobs/5",
            "source_key": "page-nctj", "badge": "Likely", "fit": 90}
    own = {"id": "b", "title": "Data Journalist (Ignites)", "org": "FT Specialist", "location": "London", "country": "GB",
           "url": "https://job-boards.eu.greenhouse.io/financialtimes33/jobs/5", "source_key": "greenhouse-financialtimes33", "badge": "Likely", "fit": 80}
    out = pipeline.collapse([nctj, own], {})
    assert len(out) == 1 and (out[0].get("apply_url") or out[0]["url"]) == "https://job-boards.eu.greenhouse.io/financialtimes33/jobs/5"
    # two separate openings with the same title at one employer stay apart in their links: neither lends its link to the other
    a = {"id": "c", "title": "Regional Editor", "org": "Newsquest", "location": "Glasgow", "country": "GB", "url": "https://careers.newsquest.co.uk/en/postings/1",
         "source_key": "disc-pinpoint-newsquest", "badge": "Likely", "fit": 70}
    b = dict(a, id="d", location="Bristol", url="https://careers.newsquest.co.uk/en/postings/2")
    [row] = pipeline.collapse([a, b], {})
    assert "apply_url" not in row and {v["url"] for v in row["variants"]} == {a["url"], b["url"]}


def test_carried_listings_lose_links_lent_by_an_earlier_merge(pipeline):
    reed = {"type": "reed"}
    lent = {"url": "https://www.reed.co.uk/jobs/senior-press-officer/1", "apply_url": "https://www.reed.co.uk/jobs/senior-press-officer/2"}
    pipeline.keep_apply_url(lent, reed)
    assert "apply_url" not in lent                                            # another Reed posting, not the employer
    own = {"url": "https://www.reed.co.uk/jobs/data-journalist/1", "apply_url": "https://acme.workable.com/j/ABC"}
    pipeline.keep_apply_url(own, reed)
    assert own["apply_url"] == "https://acme.workable.com/j/ABC"
    other = {"url": "https://boards.greenhouse.io/x/jobs/1", "apply_url": "https://acme.workable.com/j/ABC"}
    pipeline.keep_apply_url(other, {"type": "greenhouse"})                    # this source never sets one
    assert "apply_url" not in other
    nctj = {"url": "https://www.nctj.com/jobs/x", "apply_url": "https://job-boards.eu.greenhouse.io/financialtimes33/jobs/5"}
    pipeline.keep_apply_url(nctj, {"official_links": True})
    assert nctj["apply_url"].startswith("https://job-boards")


def test_strict_sources_never_run_twice_in_their_interval(pipeline):
    src = {"name": "JSearch (Google for Jobs)", "every_hours": 24}
    ago = lambda h: (pipeline.NOW - pipeline.dt.timedelta(hours=h)).isoformat(timespec="seconds").replace("+00:00", "Z")
    assert pipeline.ran_lately(src, {"JSearch (Google for Jobs)": ago(11)})        # forced last night: today's noon turn waits
    assert not pipeline.ran_lately(src, {"JSearch (Google for Jobs)": ago(20)})
    assert not pipeline.ran_lately(src, {})


def test_fantastic_jobs_reads_employer_career_sites_within_its_quota(pipeline, monkeypatch):
    import pytest
    import requests
    import types
    monkeypatch.setenv("FANTASTIC_JOBS_API_KEY", "zpka_test_secret")
    job = {"id": 1, "title": "Data Visualisation Intern", "url": "https://job-boards.eu.greenhouse.io/financialtimes33/jobs/123",
           "source": "greenhouse", "source_type": "ats", "date_created": "2026-12-04T10:00:00", "date_posted": "2026-12-03T09:00:00",
           "date_valid_through": "2026-12-20T23:59:00", "organization": "Financial Times", "locations_derived": ["London, England, United Kingdom"],
           "countries_derived": ["United Kingdom"], "location_type": None, "ai_work_arrangement": "Hybrid", "ai_employment_type": ["INTERN", "PART_TIME"],
           "ai_salary_currency": "GBP", "ai_salary_min_value": 35000, "ai_salary_max_value": 40000, "ai_salary_unit_text": "YEAR",
           "description_text": "Help the data desk build charts and graphics."}
    calls = []

    class Reply:
        def __init__(self, rows):
            self.rows = rows

        def json(self):
            return self.rows

    def fake(url, params=None, headers=None, **kw):
        calls.append((url, dict(params), dict(headers)))
        return Reply([job] if "journalist" in params["title"] else [])
    monkeypatch.setattr(pipeline, "polite_get", fake)
    src = {"key": "api-fantastic-x", "name": "Fantastic.jobs", "type": "fantastic",
           "searches": [{"label": "data journalism", "title": '"data journalist"', "limit": 15, "first_limit": 40},
                        {"label": "internships", "title": "media", "ai_employment_type": "INTERN", "limit": 15, "first_limit": 40}]}
    _, out = pipeline.fetch_fantastic(src)
    url, params, headers = calls[0]
    assert url == "https://data.fantastic.jobs/v1/active-ats" and headers == {"Authorization": "Bearer zpka_test_secret"}
    assert params["time_frame"] == "7d" and params["limit"] == 40 and params["location"] == '"United Kingdom"'   # first run: a week back
    assert calls[1][1]["ai_employment_type"] == "INTERN"
    [it] = out
    assert it["url"] == "https://job-boards.eu.greenhouse.io/financialtimes33/jobs/123" and it["org"] == "Financial Times"   # the employer's own advert
    assert it["location"] == "London, England, United Kingdom" and it["salary"] == "£35,000–£40,000 a year" and it["deadline"] == "2026-12-20"
    assert it["part_time_hint"] and src["_diag"] == "first run, past 7d: data journalism 1, internships 0"
    # once its adverts are saved, runs ask only for jobs new in the past day, with the smaller caps
    pipeline.DETAILS.mkdir(parents=True, exist_ok=True)
    (pipeline.DETAILS / "api-fantastic-x.json").write_text("{}")
    calls.clear()
    pipeline.fetch_fantastic(src)
    assert calls[0][1]["time_frame"] == "24h" and calls[0][1]["limit"] == 15
    # a refused key: reported, with the key masked
    def refuse(url, **kw):
        raise requests.HTTPError(response=types.SimpleNamespace(status_code=401, text="invalid key zpka_test_secret"))
    monkeypatch.setattr(pipeline, "polite_get", refuse)
    with pytest.raises(RuntimeError, match=r"HTTP 401: invalid key \*\*\*"):
        pipeline.fetch_fantastic(src)
    monkeypatch.delenv("FANTASTIC_JOBS_API_KEY")
    with pytest.raises(pipeline.NotConfigured):
        pipeline.fetch_fantastic(src)


def test_us_jobs_without_a_visa_offer_stay_as_long_shots():
    import scoring
    p = scoring.Profile({"roles": ["data journalist"], "gate": {"min_score": 1},
                         "reach": {"job_countries": ["GB"], "advert_only_countries": ["US"], "long_shot_countries": ["US"]}})
    us = {"title": "Data Journalist", "category": "job", "country": "US", "region": "US", "text": "Data journalist on our desk.", "checks": []}
    assert p.relevant(us)[0] and us["long_shot"]                     # kept, flagged, ranked low on the site
    uk = {"title": "Data Journalist", "category": "job", "country": "GB", "text": "Data journalist on our desk."}
    assert p.relevant(uk)[0] and not uk.get("long_shot")
    de = {"title": "Data Journalist", "category": "job", "country": "DE", "region": "EU", "text": "Data journalist on our desk."}
    assert not p.relevant(de)[0]                                      # elsewhere abroad with nothing about a visa: still left out


def test_workable_search_news_uk_sitemap_creative_access_and_charityjob(pipeline, monkeypatch):
    import requests
    import types

    class Reply:
        def __init__(self, text="", data=None, status=200):
            self.text, self.data, self.status_code = text, data, status

        def json(self):
            return self.data

    # Workable's cross-employer search: employer, place, part-time flag; stops at the first refusal and keeps what it found
    page1 = {"totalSize": 3, "nextPageToken": "abc", "jobs": [
        {"id": "1", "title": "Project Manager - OSINT", "state": "published", "url": "https://jobs.workable.com/view/AAA/osint",
         "locations": ["London, England, United Kingdom"], "company": {"title": "Centre for Information Resilience"}, "employmentType": "Full-time",
         "workplace": "hybrid", "created": "2026-12-01T10:00:00Z", "description": "<p>Lead OSINT investigations.</p>", "department": "Projects"}]}
    page2 = {"totalSize": 3, "jobs": [
        {"id": "2", "title": "Research Intern", "state": "published", "url": "https://jobs.workable.com/view/BBB/intern",
         "locations": ["Remote, United Kingdom"], "company": {"title": "Acme Research"}, "employmentType": "Part-time", "workplace": "remote",
         "created": "2026-12-02T10:00:00Z", "description": "<p>Two days a week.</p>"}]}
    calls = []

    def workable(url, params=None, **kw):
        calls.append(dict(params))
        if params["query"] == "journalist":
            raise requests.HTTPError(response=types.SimpleNamespace(status_code=429, text="slow down"))
        return Reply(data=page2 if params.get("pageToken") else page1)
    monkeypatch.setattr(pipeline, "polite_get", workable)
    src = {"key": "api-workable_search-uk", "name": "Workable search", "type": "workable_search", "queries": ["OSINT", "journalist", "editor"], "pages": 2}
    _, out = pipeline.fetch_workable_search(src)
    t = {i["title"]: i for i in out}
    assert t["Project Manager - OSINT"]["org"] == "Centre for Information Resilience" and t["Project Manager - OSINT"]["location"] == "London, England, United Kingdom"
    assert t["Research Intern"]["location"] == "Remote, United Kingdom" and t["Research Intern"]["part_time_hint"]
    assert calls[1]["pageToken"] == "abc" and [c["query"] for c in calls] == ["OSINT", "OSINT", "journalist"]     # stopped at the refusal
    assert src["_diag"] == "searches (jobs found): OSINT 2, journalist 0; stopped after a refusal (HTTP 429)"

    # News UK: the live-jobs sitemap, read on the careers site, with department, place and closing date from each advert
    sitemap = """<urlset><url><loc>https://newsukweb.eploy.net/vacancies/4583/data-journalist-the-times.html</loc></url>
      <url><loc>https://newsukweb.eploy.net/vacancies/4629/finance-manager.html</loc></url></urlset>"""
    advert = """<html><body><h1>Data Journalist, The Times</h1><p>Location: London Department The Times Salary Range: Not Specified
      Advertising End Date: 20 Dec 2026</p><p>Find stories in data.</p></body></html>"""
    fetched = []
    monkeypatch.setattr(pipeline, "robots_ok", lambda url: True)
    monkeypatch.setattr(pipeline, "polite_get", lambda url, **kw: fetched.append(url) or Reply(text=sitemap if url.endswith(".xml") else advert))
    src = {"key": "site-sitemap-news-uk", "name": "News UK", "type": "sitemap", "org": "News UK", "url": "https://www.newscareers.co.uk/live-jobs.xml",
           "link_regex": "/vacancies/\\d+/", "rewrite_host": "www.newscareers.co.uk",
           "org_rx": "Department\\s*:?\\s*(The Sunday Times|The Times|The Sun)", "location_rx": "Location\\s*:?\\s*([A-Z][A-Za-z ,]{2,40}?)\\s+(?:Department|Salary)",
           "deadline_rx": "Advertising End Date\\s*:?\\s*(\\d{1,2} \\w+ \\d{4})"}
    _, out = pipeline.fetch_sitemap(src)
    [it] = out                                                                    # the finance manager advert isn't even opened
    assert fetched[1] == "https://www.newscareers.co.uk/vacancies/4583/data-journalist-the-times.html" and len(fetched) == 2
    assert (it["title"], it["org"], it["location"], it["deadline"]) == ("Data Journalist, The Times", "The Times", "London", "2026-12-20")

    # Creative Access: listings from the page's own JSON
    data = {"props": {"pageProps": {"data": {"jobs": {"pages": [
        {"id": 49120, "title": "Editorial Assistant", "organization": "The Bookseller", "absoluteUrl": "https://opportunities.creativeaccess.org.uk/job/editorial-assistant-49126",
         "expiration": "2026-12-19T23:59:00", "address": {"locality": "London", "administrativeArea": "England"}, "salaryRange": "£26,000 per year",
         "published": "2026-12-01T09:00:00", "occupationalField": "Journalism"}]}}}}}
    page = f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></html>'
    monkeypatch.setattr(pipeline, "polite_get", lambda url, **kw: Reply(text=page))
    _, out = pipeline.fetch_creativeaccess({"key": "site-creativeaccess", "name": "Creative Access", "url": "https://opportunities.creativeaccess.org.uk/jobs"})
    [it] = out
    assert (it["title"], it["org"], it["location"], it["deadline"], it["salary"]) == ("Editorial Assistant", "The Bookseller", "London, England", "2026-12-19", "£26,000 per year")

    # CharityJob: the employer comes from the advert's address
    board = """<html><body><div class="job"><a href="https://www.charityjob.co.uk/jobs/the-runnymede-trust/research-and-policy-associate/1090720">
      Research and Policy Associate</a></div></body></html>"""
    monkeypatch.setattr(pipeline, "polite_get", lambda url, **kw: Reply(text=board))
    _, out = pipeline.fetch_page({"key": "page-charityjob", "name": "CharityJob", "url": "https://www.charityjob.co.uk/research-jobs",
                                  "link_regex": "charityjob\\.co\\.uk/jobs/[^/]+/[^/]+/\\d+", "org": "", "org_from_path": 1, "min_title": 8})
    [it] = out
    assert it["org"] == "The Runnymede Trust" and it["title"].startswith("Research and Policy Associate")


def test_reliefweb_feed_items_name_their_country_organisation_and_closing_date(pipeline, monkeypatch):
    feed = """<rss><channel><item>
      <title>Research and Communications Officer</title>
      <link>https://reliefweb.int/job/4241437/research-and-communications-officer</link>
      <pubDate>Fri, 04 Dec 2026 15:55:42 +0000</pubDate>
      <description>&lt;div class="tag country"&gt;Country: United Kingdom of Great Britain and Northern Ireland&lt;/div&gt;
        &lt;div class="tag source"&gt;Organization: Sightsavers&lt;/div&gt;
        &lt;div class="date closing"&gt;Closing date: 13 Dec 2026&lt;/div&gt;
        &lt;p&gt;&lt;strong&gt;Location:&lt;/strong&gt; United Kingdom (Remote working within the UK)&lt;br&gt;&lt;strong&gt;Contract:&lt;/strong&gt; 12 months&lt;/p&gt;</description>
      </item><item>
      <title>Field Data Officer</title><link>https://reliefweb.int/job/2/field-data-officer</link><pubDate>Fri, 04 Dec 2026 10:00:00 +0000</pubDate>
      <description>&lt;div&gt;Country: South Sudan&lt;/div&gt;&lt;div&gt;Organization: IOM&lt;/div&gt;</description></item></channel></rss>"""

    class Reply:
        text = feed
    monkeypatch.setattr(pipeline, "robots_ok", lambda url: True)
    monkeypatch.setattr(pipeline, "polite_get", lambda url, **kw: Reply())
    _, out = pipeline.fetch_reliefweb({"key": "page-reliefweb", "name": "ReliefWeb", "url": "https://reliefweb.int/jobs/rss.xml", "searches": ["research", "data"]})
    t = {i["title"]: i for i in out}
    assert len(out) == 2                                                    # the same items from two searches count once
    uk = t["Research and Communications Officer"]
    assert (uk["org"], uk["default_country"], uk["deadline"]) == ("Sightsavers", "GB", "2026-12-13")
    assert uk["location"].startswith("United Kingdom (Remote working within the UK)")
    assert t["Field Data Officer"]["org"] == "IOM" and "South Sudan" in t["Field Data Officer"]["location"]


def test_switching_a_source_off_removes_its_listings(pipeline, monkeypatch):
    assert pipeline.run() == 0
    first, _, _ = outputs(pipeline)
    journo = [i for i in first["items"] if i["source_key"].startswith("page-journo")]
    assert journo                                                    # page listings normally persist between runs
    cfg = json.loads(json.dumps(pipeline.CFG))
    for p in cfg["pages"]:
        if p["name"].startswith("Journo Resources"):
            p["enabled"] = False
    monkeypatch.setattr(pipeline, "CFG", cfg)
    pipeline.HEALTH.clear()
    assert pipeline.run() == 0
    second, stats, _ = outputs(pipeline)
    assert not [i for i in second["items"] if i["source_key"].startswith("page-journo")]


def test_placement_staff_roles_are_jobs_and_conflict_research_internships_stay():
    import scoring
    assert classifier.category_of("Work Experience Officer") == "job" and classifier.category_of("Placement Year Officer") == "job"
    assert classifier.category_of("Newsroom work experience") == "internship" and classifier.category_of("Editorial Intern") == "internship"
    p = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    hrw = {"title": "Crisis, Conflict and Arms Division Intern", "category": "internship", "country": "GB", "badge": "",
           "text": "Research military uses of AI, monitor the news and maintain research databases. 16 hours per week."}
    s, _, th = p.match(hrw)
    assert p.relevant(hrw, s, th)[0]


def test_more_newsroom_data_titles_count_as_data_journalism():
    item = lambda t: {"title": t, "category": "job", "org": "News Org"}
    for t in ["Senior Journalist, Data & Forensics", "Statistics Correspondent", "Data Desk Reporter", "Senior Data Producer",
              "Data Visualisation Designer", "Information Designer", "Lead Data Scientist, Newsroom Analytics"]:
        assert "data-journalism" in focus.topics(item(t), ""), t
    for t in ["Data Team Lead", "Information Developer", "Statistical Reporting Analyst", "Data Engineer"]:
        assert "data-journalism" not in focus.topics(item(t), ""), t


def test_arbeitnow_whole_uk_feed_takes_the_employers_link_from_each_advert(pipeline, monkeypatch):
    feed = {"data": [{"title": "Data Journalist", "url": "https://www.arbeitnow.co.uk/jobs/companies/acme/data-journalist-1", "company_name": "Acme News",
                      "location": "London", "remote": False, "description": "<p>Find stories in data.</p>", "created_at": 1764900000,
                      "tags": ["Media"], "job_types": ["full time"]},
                     {"title": "Forklift Driver", "url": "https://www.arbeitnow.co.uk/jobs/companies/acme/forklift-2", "company_name": "Acme Logistics",
                      "location": "Leeds", "remote": False, "description": "", "created_at": 1764900000, "tags": [], "job_types": []}],
            "links": {"next": None}}
    page = """<html><body><a href="https://www.arbeitnow.co.uk/jobs">All jobs</a>
      <a class="btn" href="https://jobs.smartrecruiters.com/AcmeNews/744000098765-data-journalist">Apply now</a></body></html>"""
    asked = []

    class Reply:
        def __init__(self, data=None, text=""):
            self.data, self.text = data, text

        def json(self):
            return self.data
    monkeypatch.setattr(pipeline, "robots_ok", lambda url: True)
    monkeypatch.setattr(pipeline, "polite_get", lambda url, **kw: asked.append(url) or (Reply(data=feed) if "api/job-board-api" in url else Reply(text=page)))
    src = {"key": "api-arbeitnow-uk-all", "name": "Arbeitnow UK (all)", "type": "arbeitnow", "base": "https://www.arbeitnow.co.uk/api/job-board-api",
           "country": "gb", "visa_only": False, "pages": 1, "official_links": True}
    _, out = pipeline.fetch_arbeitnow(src)
    assert asked[0] == "https://www.arbeitnow.co.uk/api/job-board-api?&page=1"                      # no visa-only filter
    t = {i["title"]: i for i in out}
    assert t["Data Journalist"]["apply_url"] == "https://jobs.smartrecruiters.com/AcmeNews/744000098765-data-journalist"
    assert not t["Data Journalist"].get("visa_feed") and "apply_url" not in t["Forklift Driver"]   # not worth opening
    assert len(asked) == 2


def test_veto_title_rules_out_warehouse_data_reporters():
    import scoring
    p = scoring.Profile({"roles": ["data reporter"], "gate": {"min_score": 1}, "veto_title": ["warehouse administrator", "4on/4off"]})
    keep, why = p.relevant({"title": "Warehouse Administrator & Data Reporter (4on/4off)", "category": "job", "country": "GB",
                            "text": "Data reporter for our warehouse."})
    assert not keep and why == "title ruled out (veto_title: warehouse or shift work)"
    # a data journalism tag doesn't rescue it as a targeted lead (an ordinary title mismatch would be)
    assert not focus.keep_as_targeted_lead({"topics": ["data-journalism"], "category": "job"}, why)
    assert p.relevant({"title": "Data Reporter", "category": "job", "country": "GB", "text": "Data reporter for our newsroom."})[0]


def test_rotating_search_keeps_earlier_finds_and_reports_each_search(pipeline, monkeypatch):
    monkeypatch.setenv("RAPIDAPI_KEY", "rapid-secret-5678")
    assert pipeline.run() == 0
    first, _, _ = outputs(pipeline)
    assert "Data Reporter" in {i["title"] for i in first["items"]}                 # found by JSearch
    # the next day's searches find nothing, and the API says why (an empty answer can be a refusal sent with HTTP 200)
    empty = '{"status": "OK", "message": "No results for key rapid-secret-5678", "data": []}'
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"jsearch.p.rapidapi.com/search": empty}))
    pipeline.HEALTH.clear()
    assert pipeline.run() == 0
    second, stats, _ = outputs(pipeline)
    assert "Data Reporter" in {i["title"] for i in second["items"]}                # not searched for today is not closed
    js = next(s for s in stats["sources"] if s["type"] == "jsearch")
    assert js["status"] == "ok" and js["count"] == 0
    assert js["error"] == 'searches today (rows found): "data journalist visa sponsorship in United Kingdom" 0 (No results for key ***)'


def test_remote_anywhere_walled_links_and_programmes(pipeline):
    assert geo.parse_location("Anywhere (Remote)", "GB")[0] == ""            # not tied to the board's country
    assert geo.parse_location("Work from home", "GB")[0] == "GB"              # a UK board's home-based role stays UK
    j = {"job_apply_link": "https://uk.bebee.com/job/123", "job_apply_is_direct": False,
         "apply_options": [{"publisher": "beBee", "apply_link": "https://uk.bebee.com/job/123", "is_direct": False},
                           {"publisher": "LinkedIn", "apply_link": "https://www.linkedin.com/jobs/view/456", "is_direct": False}]}
    assert pipeline.jsearch_link(j) == "https://www.linkedin.com/jobs/view/456"
    assert pipeline.jsearch_link({"job_apply_link": "https://uk.bebee.com/job/1", "apply_options": []}) == ""
    it = {"title": "Journalism, Publishing, & Media Internships", "org": "targetjobs UK",
          "text": "Through our international journalism internships you will learn... apply to our award-winning internship program today."}
    classifier.classify(it, {})
    assert it["spam"]


def test_phd_breadth_and_scholarship_rounds():
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    mk = lambda title, cc, **kw: dict({"title": title, "org": "X", "category": "phd", "country": cc, "badge": "Verified", "text": ""}, **kw)
    for title, cc in [("PhD position in Media and Communication Studies", "SE"), ("ESRC studentship in Political Science", "GB"),
                      ("PhD Research Fellow in Sociolinguistics", "NO"), ("Doctoral scholarship: AI regulation and consumer law", "AU")]:
        it = mk(title, cc)
        assert prof.relevant(it)[0], title
    assert not prof.relevant(mk("PhD studentship in Organic Chemistry", "GB"))[0]
    general = mk("University of Auckland Doctoral Scholarships", "NZ", general_scholarship=True)
    assert prof.relevant(general)[0]                       # a scholarship round open to all fields
    assert classifier.category_of("Stipendiat i medievitenskap", "job") == "phd"


def test_phd_quality_rules(pipeline):
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    keep = lambda title: (lambda it: classifier.classify(it, {"category": "phd"})[0] and prof.relevant(it)[0])(
        {"title": title, "text": "", "org": "X", "country": "GB", "badge": "Verified"})
    assert classifier.category_of("Postdoctoral Research Associate in AI", "phd") == "job"
    assert not keep("AI-Guided Design of Molecular Interfaces for Next-Generation Solar Cells")
    assert not keep("Fully Funded PhDs in Secure Networks, AI & Cybersecurity")
    assert keep("PhD Studentship: Human Contact, AI, and the New Digital Inequalities")
    assert keep("Doctoral student in Organisational implications of artificial intelligence")
    nxt = pipeline.recurring_deadlines("Closing date: 1 February, 1 May, 1 August, 1 November")
    assert nxt and nxt[0][0] >= pipeline.NOW.date()
    assert pipeline.recurring_deadlines("Round 1 International: Closing 31 August each year")
    assert not pipeline.recurring_deadlines("Applications closed on 1 March.")


def test_nordic_adverts_and_deadlines(pipeline):
    sv = ("Vi söker en doktorand som vill arbeta med oss inom medie- och kommunikationsvetenskap. Du kommer att ingå i en forskargrupp "
          "som är internationell och har ett starkt fokus på journalistik. Anställningen är på fyra år och du ska ha en examen på avancerad nivå "
          "eller ha fullgjort kurser om minst 240 högskolepoäng. Vi erbjuder en stimulerande miljö vid universitetet och vår avdelning.")
    assert classifier.advert_language(sv) == "sv"
    en = ("We are looking for a doctoral student in media and communication studies. You will join a research group with a strong focus on "
          "journalism and the platforms that shape the news. The position is for four years and you will be employed on the doctoral salary scale.")
    assert classifier.advert_language(en) == "en"
    assert classifier.category_of("Doctoral Researcher or Postdoctoral Researcher, SUSCON project") == "phd"
    assert classifier.category_of("Postdoktor i sociologi med inriktning mot AI") == "job"
    assert pipeline.deadline_in("Aalborg Deadline: 13.04.2027 Department of Culture and Communication") == "2027-04-13"
    assert pipeline.deadline_in("Application period ends: 2027-01-18 23:59") == "2027-01-18"
    assert pipeline.deadline_in("Søknadsfrist: 24. mai 2027") == "2027-05-24"
    assert pipeline.deadline_in("Deadline 24 Aug 23:59 CEST") == ""
    assert pipeline.english_half("Väitöskirjatutkija / Doctoral Researcher (Media and Platforms)") == "Doctoral Researcher (Media and Platforms)"
    assert not pipeline.recurring_deadlines("Round 1 (for Domestic applicants only) | Closing 31 October each year")


def test_wordpress_vacancy_posts(pipeline):
    src = {"name": "NordMedia", "key": "page-nordmedia", "taxonomy": "country"}
    rows = [{"date_gmt": "2026-11-20T10:00:00", "link": "https://nordmedianetwork.org/latest/vacant-positions/phd-fellowship-in-journalism/",
             "title": {"rendered": "PhD Fellowship in Journalism &amp; Media Studies"}, "country": [24],
             "content": {"rendered": "<p>Oslo Metropolitan University invites applications. Application deadline: 15 January 2027.</p>"
                                     "<p><a href='https://www.jobbnorge.no/en/available-jobs/job/301234/phd-fellowship'>Apply here</a></p>"}},
            {"date_gmt": "2026-11-21T10:00:00", "link": "https://nordmedianetwork.org/latest/vacant-positions/lecturer/",
             "title": {"rendered": "Lecturer in Media and Communication"}, "content": {"rendered": "<p>Aarhus University is hiring.</p>"}}]
    a, b = pipeline.wp_items(src, rows, {24: "Norway"})
    assert a["title"] == "PhD Fellowship in Journalism & Media Studies" and a["deadline"] == "2027-01-15"
    assert "jobbnorge.no" in a["url"] and a["location"] == "Norway" and a["org"] == "Oslo Metropolitan University"
    assert b["url"].startswith("https://nordmedianetwork.org/") and b["org"] == "Aarhus University" and not b.get("deadline")


def test_deadline_in_any_advert(pipeline):
    assert pipeline.deadline_in("The deadline for applications is Friday 11th December 2026 at 1700GMT") == "2026-12-11"
    assert pipeline.deadline_in("Closes: 12th January 2027") == "2027-01-12"
    assert pipeline.deadline_in("You will thrive in a deadline-driven newsroom and meet tight deadlines.") == ""


# ------------------------------------------------------------------ what you can realistically get (December 2026)
def test_reach_level_and_field_rules():
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    def keep(title, cc="GB", cat="job", **kw):
        it = dict({"title": title, "category": cat, "country": cc, "text": "", "badge": "Likely"}, **kw)
        s, _, th = prof.match(it)
        return prof.relevant(it, s, th)[0]
    # where you can work: the UK, remote work open to UK residents, a role in a language you speak, or abroad with sponsorship
    assert keep("Data Journalist") and not keep("Junior Data Analyst", "NL")
    assert keep("Junior Data Analyst", "NL", checks=["On the Dutch IND recognised sponsor register"])
    assert not keep("Reporter", "HK")
    assert keep("Editorial Intern", "US", "internship")                 # the US: kept as a long shot, ranked low
    assert keep("Content Writer", "", remote=True, location="Remote (Worldwide)")
    assert keep("Content Writer", "US", remote=True, location="Remote, USA")
    assert keep("Broadcast Journalist, BBC Bangla", "IN", langs=["Bengali"])
    # level: management and academic staff posts go; 'senior' newsroom roles fit seven years in newsrooms, other 'senior'
    # roles are allowed but ranked lower
    for t in ("Head of Newsletters", "Postdoctoral Researcher in Media", "Lecturer in Journalism", "Director of Communications"):
        assert not keep(t), t
    # lead and managing roles are a stretch after seven years in newsrooms: shown, but ranked below the plain role
    for t in ("Lead Data Journalist", "Managing Editor", "Snr Journalist Team Manager, BBC Verify"):
        assert keep(t), t
    assert prof.match({"title": "Lead Data Journalist", "category": "job", "country": "GB", "text": ""})[0] < \
        prof.match({"title": "Data Journalist", "category": "job", "country": "GB", "text": ""})[0]
    score = lambda t: prof.match({"title": t, "category": "job", "country": "GB", "text": ""})[0]
    assert keep("Senior Reporter") and score("Senior Reporter") == score("Reporter")
    assert score("Senior Investing Editor") == score("Investing Editor")
    assert score("Senior Policy Officer") < score("Policy Officer")
    # newsroom internships named after a desk stay, even when the desk sounds like another profession
    assert keep("Reuters News Internship Program 2027 - Finance & Markets, London", cat="internship")
    # other professions and lab jobs go, unless the title is a newsroom one
    for t in ("Legal Editor", "Senior AI Engineer", "UX Researcher", "Research Assistant (Biochemistry)", "Account Executive",
              "Video Editor", "Paid Media Manager", "HR Coordinator"):
        assert not keep(t), t
    assert not keep("Machine Learning Research Intern", cat="internship")
    assert keep("Legal Affairs Correspondent") and keep("Research Assistant, Media and Democracy")
    assert keep("Data Analyst – visa sponsorship available")       # 'sponsorship' is not a profession
    assert prof.level_and_field({"title": "HTML Email Producer", "category": "job"})[0]


def test_phd_fields_you_asked_for():
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    phd = lambda title, cc="GB": {"title": title, "category": "phd", "country": cc, "badge": "Verified", "text": "Fully funded studentship."}
    for t in ("PhD in Commercial Law", "PhD in Economics", "PhD in Film Studies", "Rhetoric and Persuasion PhD", "PhD in Linguistics",
              "ESRC studentship in Criminology", "AHRC Doctoral Landscape Award: Film history", "PhD studentship"):
        assert not prof.relevant(phd(t))[0], t
    for t in ("PhD Studentship: Media Law and Platform Regulation", "ESRC NWSSDTP studentships 2027", "PhD in Political Theory",
              "Film, Television and Media Studies at UEA", "PhD in History of Journalism", "Computational analysis of political communication and democracy"):
        assert prof.relevant(phd(t))[0], t
    assert not prof.relevant(phd("PhD Fellowship in Journalism", "HK"))[0]          # outside the countries on your list
    assert prof.relevant(phd("PhD position in Media and Communication Studies", "SE"))[0]
    assert not prof.relevant(phd("Formulation of Injectable Nanosuspensions Using Wet Media Milling"))[0]


def test_parallel_fetch_keeps_order_and_time_limit(pipeline, monkeypatch):
    import threading
    release = threading.Event()
    real = dict(pipeline.FETCHERS)

    def slow_w4mp(src):              # still running when the time is up
        release.wait(5)
        return real["w4mp"](src)
    monkeypatch.setitem(pipeline.FETCHERS, "w4mp", slow_w4mp)
    monkeypatch.setitem(pipeline.SET, "fetch_budget_s", 1.0)
    try:
        assert pipeline.run() == 0
    finally:
        release.set()
    opp, stats, _ = outputs(pipeline)
    names = [s["name"] for s in stats["sources"] if s["type"] != "register"]
    assert names == [s["name"] for s in pipeline.build_sources()]            # health in the configured order
    w = next(s for s in stats["sources"] if s["type"] == "w4mp")
    assert w["status"] == "scheduled" and "put off" in w["error"]
    assert "Reporter" in {i["title"] for i in opp["items"]}                  # the other sources still published
    pipeline.STOP.clear()


def test_polite_spacing_per_host_with_threads(pipeline, monkeypatch):
    import threading
    calls, lock = [], threading.Lock()

    def fake(url, timeout=None, **kw):
        with lock:
            calls.append(url)
        return pipeline.make_fake()(url)
    monkeypatch.setattr(pipeline.S, "get", fake)
    ts = [threading.Thread(target=pipeline.polite_get, args=(f"https://w4mpjobs.org/SearchJobs.aspx?n={i}",), name=f"fetch_{i}") for i in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(calls) == 6 and pipeline._host_lock("w4mpjobs.org") is pipeline._host_lock("w4mpjobs.org")


def test_feed_employer_lines_and_short_titles(pipeline, monkeypatch):
    rss = ("<rss><channel>"
           "<item><title>Communications Officer</title><link>https://jobs.example.org/job/123/communications-officer</link>"
           "<description>Employer: Full Fact | Location: London | Salary: £32,000</description></item>"
           "<item><title>PhD position</title><link>https://ecrea.example.eu/page-18206/1001</link>"
           "<description>University of Salzburg. Funded PhD position in communication studies. Deadline: 30 January 2027.</description></item>"
           "</channel></rss>")
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"jobs.example.org/rss": rss}))
    jobs = pipeline.fetch_feed({"name": "t", "key": "feed-t", "url": "https://jobs.example.org/rss", "org_from_text": True, "title_add_org": True})[1]
    a, b = jobs
    assert a["org"] == "Full Fact" and a["location"] == "London" and a["title"] == "Communications Officer, Full Fact"
    assert b["org"] == "University of Salzburg" and b["title"] == "PhD position, University of Salzburg"


def test_remote_boards_keep_writing_and_research_roles(pipeline, monkeypatch):
    board = json.dumps({"jobs": [
        {"title": "Junior Editor", "url": "https://remotive.com/remote-jobs/writing/junior-editor-1", "company_name": "Newsy",
         "candidate_required_location": "Worldwide", "description": "Edit news copy.", "publication_date": "2026-12-01T10:00:00"},
        {"title": "Account Executive", "url": "https://remotive.com/remote-jobs/sales/ae-2", "company_name": "SaaS",
         "candidate_required_location": "Worldwide", "description": "Sales.", "publication_date": "2026-12-01T10:00:00"}]})
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"remotive.com/api/remote-jobs": board}))
    src = {"name": "Remotive", "key": "api-remote-remotive", "provider": "remotive", "searches": ["editor"], "categories": ["writing"],
           "roles_regex": r"\beditor\b|writer|research"}
    titles = [i["title"] for i in pipeline.fetch_remote(src)[1]]
    assert "Junior Editor" in titles and "Account Executive" not in titles


def test_hour_offsets_spread_slow_sources(pipeline, monkeypatch):
    monkeypatch.delenv("GOR_RUN_ALL", raising=False)
    hour = pipeline.NOW.hour
    assert pipeline.due({"every_hours": 6, "hour_offset": hour % 6})
    assert not pipeline.due({"every_hours": 6, "hour_offset": (hour + 1) % 6})
    monkeypatch.setenv("GOR_RUN_ALL", "1")
    assert pipeline.due({"every_hours": 6, "hour_offset": (hour + 1) % 6})


def test_real_sources_file_is_sound():
    cfg = json.loads((REPO / "pipeline" / "sources.json").read_text())
    import fetch_opportunities as fo
    names = [s.get("name") or s["org"] for k in ("ats", "apis", "sites", "feeds", "pages") for s in cfg.get(k, [])]
    assert len(names) == len(set(names)), "two sources share a name"
    for s in cfg.get("pages", []):
        if s.get("link_regex"):
            __import__("re").compile(s["link_regex"])
        assert s.get("parser", "page") in fo.FETCHERS
    assert sum(1 for s in cfg["ats"] if s.get("sponsor_history")) >= 30     # employers known to sponsor visas
    assert sum(1 for s in cfg["pages"] if s.get("category") == "phd") >= 40


def test_second_round_of_realism_fixes(pipeline, monkeypatch):
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    job = lambda title, org="X": {"title": title, "org": org, "category": "job", "country": "GB", "text": ""}
    assert not prof.level_and_field(job("Research Associate in Online Harms"))[0]           # UK research associates need a PhD
    assert not prof.level_and_field(job("Research Assistant", "Institute of Dentistry"))[0]  # the employer's name gives the field away
    assert prof.level_and_field(job("Research Assistant", "Department of Politics"))[0]
    assert not prof.level_and_field(dict(job("Data Scientist Intern", "Hudson River Trading"), category="internship"))[0]
    assert not prof.relevant(job("Freelance Writer", "IAPWE"))[0]
    assert classifier.category_of("Post Doctoral Research Development Fellow in Social Science", "phd") == "job"
    assert classifier.category_of("PhD Studentship in Political Communication", "phd") == "phd"
    # feeds that mix vacancies with conference calls keep only titles that look like positions
    rss = ("<rss><channel><item><title>Journalism Studies Symposium: Shifting boundaries</title><link>https://ecrea.example.eu/page-18206/1</link>"
           "<description>Conference in Vienna.</description></item><item><title>PhD position</title><link>https://ecrea.example.eu/page-18206/2</link>"
           "<description>University of Salzburg. Funded.</description></item></channel></rss>")
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"ecrea.example.eu/RSS": rss}))
    src = {"name": "ECREA", "key": "feed-ecrea", "url": "https://ecrea.example.eu/RSS", "org_from_text": True, "title_add_org": True,
           "title_must": r"ph\.?d|doctor|position|vacanc"}
    assert [i["title"] for i in pipeline.fetch_feed(src)[1]] == ["PhD position, University of Salzburg"]
    # a keyword search with no results today is fine; a broken listing page is not
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"jobs.example.ac.uk/search": "<html><body>No results</body></html>"}))
    page = {"name": "s", "key": "page-s", "url": "https://jobs.example.ac.uk/search?q=x", "link_regex": r"/job/\d+"}
    assert pipeline.fetch_page(dict(page, may_be_empty=True))[1] == []
    try:
        pipeline.fetch_page(page)
        assert False, "should report a layout change"
    except RuntimeError:
        pass


def test_reed_reads_a_second_page_only_when_the_first_is_full(pipeline, monkeypatch):
    seen = []
    def fake(url, timeout=None, params=None, **kw):
        seen.append((params or {}).get("keywords"))
        full = (params or {}).get("keywords") == "journalist" and not (params or {}).get("resultsToSkip")
        n = 100 if full else 3
        rows = [{"jobId": i + (params or {}).get("resultsToSkip", 0), "jobTitle": "Reporter", "employerName": "Acme", "locationName": "London",
                 "jobUrl": f"https://www.reed.co.uk/jobs/reporter/{i + (params or {}).get('resultsToSkip', 0)}", "date": "01/12/2026"} for i in range(n)]
        return pipeline.make_fake({"www.reed.co.uk/api/1.0/search": json.dumps({"results": rows})})(url)
    monkeypatch.setenv("REED_API_KEY", "k")
    monkeypatch.setattr(pipeline.S, "get", fake)
    src = {"name": "Reed", "key": "api-reed-x", "terms": ["journalist", "editor"], "pages": 2, "detail_limit": 0}
    pipeline.fetch_reed(src)
    assert seen.count("journalist") == 2 and seen.count("editor") == 1


def test_third_round_fixes(pipeline, monkeypatch):
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    j = lambda title, text="", cat="job": {"title": title, "org": "X", "category": cat, "country": "GB", "text": text}
    assert not prof.level_and_field(j("Research Assistant", "Join our cancer biology lab studying protein folding."))[0]
    assert prof.level_and_field(j("Research Assistant", "Support a project on local news and democracy."))[0]
    assert not prof.level_and_field(j("London Data Science PhD Intern - Summer 2027", cat="internship"))[0]
    assert not prof.level_and_field(j("Research Assistant in Archaeological Science"))[0]
    phd = {"title": "PhD Studentships with the South West Biosciences Doctoral Training Partnership", "category": "phd", "country": "GB",
           "text": "", "badge": "Verified"}
    assert not prof.relevant(phd)[0]


def test_fourth_round_fixes():
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    phd = lambda t: {"title": t, "category": "phd", "country": "GB", "badge": "Verified", "text": "Fully funded."}
    assert not prof.relevant(phd("PhD Studentship: Economics: ESRC Welsh Graduate School for the Social Sciences"))[0]
    assert prof.relevant(phd("PhD Studentship: Journalism: ESRC Welsh Graduate School for the Social Sciences"))[0]
    assert prof.relevant(phd("ESRC Welsh Graduate School for the Social Sciences studentships 2027"))[0]
    j = lambda t: {"title": t, "org": "X", "category": "job", "country": "GB", "text": ""}
    for t in ("Research Officer in Gravitational Wave Cosmology", "Photo Assigning Editor, Contract", "Supported Internship Instructor"):
        assert not prof.level_and_field(j(t))[0], t
    assert classifier.category_of("UM Macao Fellow in Faculty of Information Science", "phd") != "phd"
    fel = {"title": "UM Macao Fellow in Information Science", "category": "fellowship", "country": "MO", "badge": "Likely",
           "text": "Applicants must hold a PhD in data science or a related field. Digital technology research."}
    assert prof.relevant(fel) == (False, "needs a PhD you don't have yet")
    assert geo.parse_location("Macau", "GB")[0] == "MO"



# ------------------------------------------------------------------ sponsorship and Student-visa hours (December 2026, round 2)
def test_sponsored_jobs_abroad_come_back():
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    def keep(title, cc, cat="job", checks=(), **kw):
        it = dict({"title": title, "category": cat, "country": cc, "text": "", "checks": list(checks),
                   "badge": "Likely" if checks else "Check Description"}, **kw)
        s, _, th = prof.match(it)
        return prof.relevant(it, s, th)
    assert keep("Data Journalist", "DE", checks=["Job board flags the role as visa-sponsored"])[0]
    assert keep("Communications Officer", "NL", checks=["Employer has sponsored visas before"])[0]
    # in the US only an advert that offers a visa makes a job workable (H-1B visas are drawn by lottery): without one it stays
    # on the site as a long shot, ranked low
    us = {"title": "Communications Officer", "category": "job", "country": "US", "text": "", "checks": ["Employer has sponsored visas before"], "badge": "Likely"}
    assert prof.relevant(us, *[prof.match(us)[i] for i in (0, 2)])[0] and us["long_shot"]
    offer = {"title": "Communications Officer", "category": "job", "country": "US", "text": "", "checks": ["Advert states visa sponsorship"], "badge": "Likely"}
    assert prof.relevant(offer, *[prof.match(offer)[i] for i in (0, 2)])[0] and not offer.get("long_shot")
    assert keep("Research Analyst", "IE", intl=True)[0]
    assert keep("Data Journalist", "DE") == (False, "abroad, and nothing says the employer sponsors visas")
    # internships abroad need the advert itself to offer sponsorship: a licence or past staff visas say nothing about interns
    assert keep("Communications Intern", "US", "internship", checks=["Employer has sponsored visas before"])[0]   # a long shot
    assert not keep("Communications Intern", "JP", "internship", checks=["Employer has sponsored visas before"])[0]
    assert keep("Communications Intern", "FR", "internship", checks=["Advert states visa sponsorship"])[0]


def test_part_time_uk_work_fits_the_student_visa(pipeline):
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    def run(title, text, cc="GB"):
        it = {"title": title, "text": text, "org": "Acme", "country": cc, "url": "https://example.org/job/1"}
        ok, why = classifier.classify(it, {"category": "job"})
        if not ok:
            return ok, why, it
        s, _, th = prof.match(it)
        ok, why = prof.relevant(it, s, th)
        it["hours"] = prof.hours_check(it)
        return ok, why, it
    # 'right to work in the UK' no longer rules out a part-time UK job: the Student visa gives that right for 20 hours a week
    ok, _, it = run("Research Assistant (part-time)", "Part-time, 15 hours per week. You must have the right to work in the UK.")
    assert ok and it["visa_route"] and it["hours"]["status"] == "fits"
    # a full-time UK job that asks for existing right to work stays too: the Graduate visa (from September 2027) gives that right
    ok, why, it = run("Research Assistant", "Full-time, 37 hours per week. You must have the right to work in the UK.")
    assert ok and it["grad_only"] and it["visa_route"] and it["badge"] == "Check Description"
    assert not run("Research Assistant", "Full-time. You must have the right to work in Germany.", "DE")[0]
    # part-time UK work passes with a wider set of titles; other professions still don't
    assert run("Student Ambassador", "Part-time, 10 hours per week, flexible around your studies.")[0]
    assert not run("Student Ambassador", "Full-time, 37.5 hours per week.")[0]
    assert not run("Part-time Sales Assistant", "Part-time, 16 hours per week.")[0]
    # a stated 20 hours or less is checked even without the word 'part-time'
    assert run("Content Writer", "Working 18 hours a week from our Cardiff office.")[2]["hours"]["status"] == "fits"


def test_part_time_hints_and_reed_filters(pipeline, monkeypatch):
    seen = []
    def fake(url, timeout=None, params=None, **kw):
        seen.append(dict(params or {}))
        rows = [{"jobId": 7, "jobTitle": "Social Media Assistant", "employerName": "Acme", "locationName": "Cardiff",
                 "jobUrl": "https://www.reed.co.uk/jobs/social-media-assistant/7", "date": "01/12/2026", "jobDescription": "Help with posts."}]
        return pipeline.make_fake({"www.reed.co.uk/api/1.0/search": json.dumps({"results": rows})})(url)
    monkeypatch.setenv("REED_API_KEY", "k")
    monkeypatch.setattr(pipeline.S, "get", fake)
    src = {"name": "Reed (UK part-time)", "key": "api-reed-pt", "kind": "reed", "terms": ["social media"], "params": {"partTime": "true"},
           "part_time_hint": True, "detail_limit": 0, "country": "GB"}
    items = pipeline.fetch_reed(src)[1]
    assert seen[0]["partTime"] == "true"
    it = items[0]
    keep, why = pipeline.normalise(it, src, {})
    assert "Listed as part-time by Reed" in it["text"] and it["hours"]["status"] == "check" and keep, why


def test_half_failed_sources_never_wipe_out_listings(pipeline, monkeypatch):
    def board(n):
        def fetch(src):
            return src["url"], [pipeline.new_item(src, f"Parliamentary Researcher {k}", f"https://www.w4mpjobs.org/JobDetails.aspx?jobid={9000 + k}",
                                                   org=f"Office of MP {k}", text="Research for an MP in Westminster.", location="London")
                                for k in range(n)]
        return fetch
    monkeypatch.setitem(pipeline.FETCHERS, "w4mp", board(25))
    assert pipeline.run() == 0
    first, _, _ = outputs(pipeline)
    had = len([i for i in first["items"] if i["title"].startswith("Parliamentary Researcher ")])
    assert had >= 20
    monkeypatch.setitem(pipeline.FETCHERS, "w4mp", board(2))     # the board answers, but with almost nothing
    assert pipeline.run() == 0
    second, stats, _ = outputs(pipeline)
    assert len([i for i in second["items"] if i["title"].startswith("Parliamentary Researcher ")]) == had
    h = [s for s in stats["sources"] if s["type"] == "w4mp"][-1]               # this run's entry
    assert "far fewer listings" in h["error"]


def test_reed_reports_a_mostly_refused_run(pipeline, monkeypatch):
    calls = {"n": 0}
    def fake(url, timeout=None, params=None, **kw):
        calls["n"] += 1
        if calls["n"] > 1:                         # everything after the first search is refused
            return pipeline.make_fake({"www.reed.co.uk/api/1.0/search": "<html>rate limit</html>"})("https://x.invalid/none")
        rows = [{"jobId": 1, "jobTitle": "Reporter", "employerName": "Acme", "locationName": "London",
                 "jobUrl": "https://www.reed.co.uk/jobs/reporter/1", "date": "01/12/2026"}]
        return pipeline.make_fake({"www.reed.co.uk/api/1.0/search": json.dumps({"results": rows})})(url)
    monkeypatch.setenv("REED_API_KEY", "k")
    monkeypatch.setattr(pipeline.S, "get", fake)
    try:
        pipeline.fetch_reed({"name": "Reed", "key": "api-reed-x", "terms": ["a", "b", "c"], "detail_limit": 0})
        assert False, "a mostly refused run must be reported, so last run's listings are kept"
    except RuntimeError as e:
        assert "refused" in str(e)



def test_every_real_source_has_its_own_key(monkeypatch):
    # three Reed searches once shared one key, so two of them were never read and their listings were thrown away
    import fetch_opportunities as fo
    cfg = json.loads((REPO / "pipeline" / "sources.json").read_text())
    monkeypatch.setattr(fo, "CFG", cfg)
    keys = [s["key"] for s in fo.build_sources()]
    assert len(keys) == len(set(keys))
    reed = [s["key"] for s in fo.build_sources() if s["kind"] == "reed"]
    assert reed[0] == "api-reed-x" and len(set(reed)) == 3



def test_hybrid_office_days_are_not_working_days():
    h = classifier.hours_of("Senior Data Analyst", "Hybrid role: 2 days a week in our London office, the rest from home.")
    assert h["per_week"] is None
    h = classifier.hours_of("Data Analyst", "Full-time. Three days per week on-site.")
    assert h["per_week"] is None
    h = classifier.hours_of("Research Assistant", "Part-time, 2 days per week, flexible around your studies.")
    assert h["per_week"] == 14 and h["part_time"]


def test_more_countries_gulf_rule_and_himalayas(pipeline, monkeypatch):
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    def keep(title, cc, cat="job"):
        it = {"title": title, "category": cat, "country": cc, "text": "", "checks": [], "badge": "Check Description"}
        s, _, th = prof.match(it)
        return prof.relevant(it, s, th)[0]
    assert keep("Sub-Editor", "AE") and keep("Digital Producer", "QA")    # Gulf: the employer sponsors every foreign hire
    assert not keep("Sub-Editor", "DE")                                   # elsewhere a sign of sponsorship is still needed
    assert not keep("Editorial Intern", "AE", "internship")
    cfg = json.loads((REPO / "pipeline" / "sources.json").read_text())
    assert all(s.get("sponsor_history") or s.get("country") == "GB" for s in cfg["sites"] if not s.get("focus_only"))
    assert all(not s.get("sponsor_history") for s in cfg["sites"] if s.get("focus_only"))
    page = json.dumps({"jobs": [
        {"title": "Junior Editor", "companyName": "Newsy", "applicationLink": "https://himalayas.app/companies/newsy/jobs/junior-editor-1",
         "locationRestrictions": [], "description": "<p>Edit stories.</p>", "pubDate": 1764720000, "employmentType": "Full Time",
         "minSalary": 30000, "maxSalary": 36000, "currency": "GBP"},
        {"title": "Account Executive", "companyName": "SaaS", "applicationLink": "https://himalayas.app/companies/saas/jobs/ae-2",
         "locationRestrictions": [{"alpha2": "US", "name": "United States"}], "description": "Sales.", "pubDate": 1764720000}]})
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"himalayas.app/jobs/api/search": page}))
    src = {"name": "Himalayas", "key": "api-remote-himalayas", "provider": "himalayas", "searches": ["editor"], "open_to": "GB",
           "roles_regex": r"\beditor\b|writer"}
    jobs = pipeline.fetch_remote(src)[1]
    assert [j["title"] for j in jobs] == ["Junior Editor"]
    assert jobs[0]["url"].startswith("https://himalayas.app/") and jobs[0]["posted_at"].startswith("2025-12-03") and "30,000" in jobs[0]["salary"]


# ---------------------------------------------------------------- December 2026: more official APIs
class _Reply:
    def __init__(self, data=None, text="", headers=None):
        self.data, self.text, self.headers = data, text, headers or {}

    def json(self):
        return self.data


def test_media_contacts_job_api_lists_open_vacancies_with_the_agency_as_advertiser(pipeline, monkeypatch):
    # The open listing is exactly 400 days old. Exercise both edges of the
    # inclusive cut-off independently of the day the scheduled suite runs.
    monkeypatch.setattr(pipeline, "NOW", pipeline.dt.datetime(2026, 12, 12, tzinfo=pipeline.dt.timezone.utc))
    rows = [{"date_gmt": "2025-11-07T13:37:26", "link": "https://www.media-contacts.co.uk/job/lead-data-journalist-ma/",
             "title": {"rendered": "Lead Data Journalist, M&#038;A"}, "content": {"rendered": "<p>Ref: 35468</p><p>Build data visualisations.</p>"},
             "meta": {"_job_location": "London", "_company_name": "Media Contacts Ltd", "_filled": 0, "_remote_position": 0,
                      "_job_salary_display": "£50,000 - £80,000"}},
            {"date_gmt": "2026-10-23T09:08:01", "link": "https://www.media-contacts.co.uk/job/filled/", "title": {"rendered": "Filled role"},
             "content": {"rendered": ""}, "meta": {"_filled": 1}},
            {"date_gmt": "2026-10-23T09:08:01", "link": "https://www.media-contacts.co.uk/job/pr/", "title": {"rendered": "PR Account Manager"},
             "content": {"rendered": ""}, "meta": {}},
            {"date_gmt": "2025-11-06T23:59:59", "link": "https://www.media-contacts.co.uk/job/old/", "title": {"rendered": "Reporter"},
             "content": {"rendered": ""}, "meta": {}}]
    monkeypatch.setattr(pipeline, "robots_ok", lambda url: True)
    monkeypatch.setattr(pipeline, "polite_get", lambda url, params=None, **kw: _Reply(rows, headers={"X-WP-TotalPages": "1"}))
    src = {"key": "api-wp_job_manager-media-contacts", "name": "Media Contacts", "base": "https://www.media-contacts.co.uk",
           "org": "Media Contacts (recruitment agency)", "agency": "Media Contacts", "country": "GB",
           "title_must": "journalis|reporter|editor|analyst|data", "max_age_days": 400}
    api, out = pipeline.fetch_wp_job_manager(src)
    assert api == "https://www.media-contacts.co.uk/wp-json/wp/v2/job-listings"
    [it] = out                                    # the filled vacancy, the PR role and the stale listing are left out
    assert it["title"] == "Lead Data Journalist, M&A" and it["org"] == "Media Contacts (recruitment agency)"
    assert it["url"].startswith("https://www.media-contacts.co.uk/job/lead-data-journalist-ma")
    assert it["location"] == "London" and it["salary"] == "£50,000 - £80,000" and it["posted_at"].startswith("2025-11-07")
    assert "data visualisations" in it["text"] and it["default_country"] == "GB"


def test_nhs_jobs_api_names_employer_place_salary_and_closing_date(pipeline, monkeypatch):
    xml = ("<?xml version='1.0' encoding='UTF-8'?><nhsJobs><vacancyDetails><id>5768254</id><reference>C9196-26-00050</reference>"
           "<title>Population Health Data Analyst &amp;amp; Insight</title><description>Band 7, part-time ...</description>"
           "<employer>Guy's and St Thomas' NHS Foundation Trust</employer><type>Fixed-Term</type><salary>£58133.00 to £65261.00</salary>"
           "<closeDate>2026-12-10</closeDate><postDate>2026-12-03T11:54:49.978783906</postDate>"
           "<url>https://beta.jobs.nhs.uk/candidate/jobadvert/C9196-26-00050</url><locations><location>London, SE1 7NJ</location></locations>"
           "</vacancyDetails><totalPages>1</totalPages></nhsJobs>")
    seen = []

    def fake(url, params=None, **kw):
        seen.append(url)
        if "search_xml" in url:
            return _Reply(text=xml)
        return _Reply(text="<html><body><h1>Population Health Data Analyst</h1><p>Applications from job seekers who require "
                           "Skilled Worker sponsorship are welcome.</p></body></html>")
    monkeypatch.setattr(pipeline, "polite_get", fake)
    src = {"key": "api-nhs_jobs-uk", "name": "NHS Jobs", "searches": ["data analyst", "information analyst"], "max_pages": 2}
    _, out = pipeline.fetch_nhs_jobs(src)
    [it] = out                                    # the same vacancy from two searches is listed once
    assert it["url"] == "https://www.jobs.nhs.uk/candidate/jobadvert/C9196-26-00050" and it["title"] == "Population Health Data Analyst & Insight"
    assert it["org"] == "Guy's and St Thomas' NHS Foundation Trust" and it["location"] == "London, SE1 7NJ"
    assert it["salary"] == "£58133 to £65261" and it["deadline"] == "2026-12-10" and it["part_time_hint"]
    assert "Skilled Worker sponsorship" in it["text"]          # the full advert was read
    assert seen.count("https://www.jobs.nhs.uk/candidate/jobadvert/C9196-26-00050") == 1


def test_amazon_google_tiktok_and_un_careers_apis(pipeline, monkeypatch):
    amazon = {"jobs": [{"id_icims": "10618743", "title": "Intelligence Analyst, Europe, Global Security Intel",
                        "job_path": "/en/jobs/10618743/intelligence-analyst", "normalized_location": "London, England, GBR", "country_code": "GBR",
                        "posted_date": "December  2, 2026", "company_name": "Amazon UK Services Ltd.", "job_schedule_type": "full-time",
                        "description": "Open-source research on threats.", "basic_qualifications": "- Degree", "preferred_qualifications": ""}]}
    job = ["98316252388172486", "Tactical Intelligence Manager, Data Centers", "https://www.google.com/about/careers/applications/signin?jobId=x",
           [None, "<ul><li>Run threat analysis.</li></ul>"], [None, "<p>Bachelor's degree.</p>"], "projects/x", None, "Google", "en-US",
           [["London, UK", ["123 Buckingham Palace Rd"], "London", "SW1W 9SH", "England", "GB"], ["Dublin, Ireland", [], "Dublin", None, "D", "IE"]],
           [None, "<p>Security is at the core.</p>"], [2], [1796342909, 632000000]]
    page = ("<script>AF_initDataCallback({key: 'ds:1', hash: '2', data:" + json.dumps([[job], None, 62, 20]) + ", sideChannel: {}});</script>")
    tiktok = {"data": {"count": 1, "job_post_list": [{"id": "7668572675920808197", "title": "Threat Intelligence Analyst, Trust and Safety",
              "description": "Investigate coordinated networks.", "requirement": "Fluent English.",
              "city_info": {"en_name": "London", "parent": {"en_name": "England", "parent": {"en_name": "United Kingdom"}}},
              "recruit_type": {"en_name": "Intern"}, "job_category": {"en_name": "Trust & Safety"}}]}}
    un = {"data": {"count": 1, "list": [{"jobId": 289640, "postingTitle": "Public Information Intern", "dutyStation": [{"description": "GENEVA"}],
          "dept": {"name": "United Nations Information Service"}, "startDate": "2026-12-04T05:00:00.000Z", "endDate": "2027-01-04T04:59:59.000Z",
          "jobDescription": "<p>Support press releases.</p>"}]}}

    def get(url, params=None, **kw):
        return _Reply(amazon) if "amazon.jobs" in url else _Reply(text=page)

    def post(url, json=None, headers=None, **kw):
        return _Reply(tiktok) if "lifeattiktok" in url else _Reply(un)
    monkeypatch.setattr(pipeline, "polite_get", get)
    monkeypatch.setattr(pipeline, "polite_post", post)
    monkeypatch.setattr(pipeline, "robots_ok", lambda url: True)

    _, [a] = pipeline.fetch_amazon_jobs({"key": "api-amazon_jobs-uk", "name": "Amazon", "org": "Amazon", "searches": ["intelligence analyst", "investigator"]})
    assert a["url"] == "https://www.amazon.jobs/en/jobs/10618743/intelligence-analyst" and a["org"] == "Amazon"
    assert a["posted_at"].startswith("2026-12-02") and a["default_country"] == "GB" and "Basic qualifications: - Degree" in a["text"]

    _, [g] = pipeline.fetch_google_careers({"key": "api-google_careers-uk", "name": "Google", "searches": ["intelligence"]})
    assert g["url"] == ("https://www.google.com/about/careers/applications/jobs/results/98316252388172486-"
                        "tactical-intelligence-manager-data-centers")
    assert g["location"] == "London, UK" and g["default_country"] == "GB" and g["posted_at"].startswith("2026-12-04")
    assert "Run threat analysis." in g["text"] and "Security is at the core." in g["text"]

    _, [t] = pipeline.fetch_tiktok_careers({"key": "api-tiktok_careers-london", "name": "TikTok", "searches": ["intelligence"]})
    assert t["url"] == "https://lifeattiktok.com/search/7668572675920808197" and t["location"] == "London, United Kingdom"
    assert t["default_country"] == "GB" and t["category_hint"] == "internship" and "Fluent English." in t["text"]

    _, [u] = pipeline.fetch_un_careers({"key": "api-un_careers-un", "name": "UN careers", "searches": ["public information"]})
    assert u["url"] == "https://careers.un.org/jobSearchDescription/289640?language=en" and u["location"] == "Geneva, Switzerland"
    assert u["org"] == "United Nations (United Nations Information Service)" and u["deadline"] == "2027-01-04" and u["default_country"] == "CH"


def test_times_higher_education_feed_splits_employer_from_title_and_reads_the_place(pipeline, monkeypatch):
    rss = ("<rss><channel><item><title>LIVERPOOL JOHN MOORES UNIVERSITY: Research Assistant Education and Psychology</title>"
           "<description>\r\nCompetitive salary:\r\n\r\nLIVERPOOL JOHN MOORES UNIVERSITY:\r\nWe seek a research assistant ...\r\nLiverpool, United Kingdom\r\n"
           "</description><link>https://www.timeshighereducation.com/unijobs/listing/417999/research-assistant/</link>"
           "<pubDate>Mon, 23 Nov 2026 07:16:00 +0000</pubDate></item></channel></rss>")
    monkeypatch.setattr(pipeline, "polite_get", lambda url, **kw: _Reply(text=rss))
    _, [it] = pipeline.fetch_feed({"key": "feed-the", "name": "THE", "url": "https://www.timeshighereducation.com/unijobs/jobsrss/?keywords=x",
                                   "title_org_prefix": True, "location_last_line": True})
    assert it["title"] == "Research Assistant Education and Psychology" and it["org"] == "Liverpool John Moores University"
    assert it["location"] == "Liverpool, United Kingdom"


def test_fantastic_backfill_asks_weekly_for_every_open_job_in_rare_searches(pipeline, monkeypatch):
    monkeypatch.setenv("FANTASTIC_JOBS_API_KEY", "zpka_test_secret")
    calls = []

    def fake(url, params=None, headers=None, **kw):
        calls.append(dict(params))
        return _Reply([{"title": "Data Journalist", "url": "https://jobs.lever.co/ion/abc", "organization": "ION Analytics",
                        "date_posted": "2026-08-01T09:00:00", "locations_derived": ["London, England, United Kingdom"],
                        "countries_derived": ["United Kingdom"]}] if "journalist" in params["title"] else [])
    monkeypatch.setattr(pipeline, "polite_get", fake)
    pipeline.DETAILS.mkdir(parents=True, exist_ok=True)
    (pipeline.DETAILS / "api-fantastic-x.json").write_text("{}")          # not the first run
    pipeline.FANTASTIC_STATE.unlink(missing_ok=True)
    src = {"key": "api-fantastic-x", "name": "Fantastic.jobs", "type": "fantastic",
           "searches": [{"label": "data journalism", "title": '"data journalist"', "limit": 15, "backfill": "6m", "backfill_limit": 60},
                        {"label": "data analyst", "title": '"data analyst"', "limit": 10}]}
    _, [it] = pipeline.fetch_fantastic(src)
    assert calls[0]["time_frame"] == "6m" and calls[0]["limit"] == 60          # every open job posted in the past six months
    assert calls[1]["time_frame"] == "24h" and calls[1]["limit"] == 10
    assert it["checked_open_at"] == pipeline.NOW_ISO and "(every open job posted in the past 6m)" in src["_diag"]
    assert json.loads(pipeline.FANTASTIC_STATE.read_text())["backfilled"]["data journalism"] == pipeline.NOW_ISO
    calls.clear()
    pipeline.fetch_fantastic(src)                                               # within the week: the daily window only
    assert [c["time_frame"] for c in calls] == ["24h", "24h"]

    # a weekly-only search (a wider region) makes no request between its backfills
    src["searches"].append({"label": "data journalism (US long shot)", "title": '"data journalist"', "backfill": "6m", "backfill_only": True,
                            "backfill_limit": 30, "location": '"United States"'})
    calls.clear()
    pipeline.fetch_fantastic(src)
    assert [(c["time_frame"], c["location"]) for c in calls] == [("24h", '"United Kingdom"'), ("24h", '"United Kingdom"'), ("6m", '"United States"')]
    calls.clear()
    pipeline.fetch_fantastic(src)
    assert len(calls) == 2
def test_employer_links_preserve_pa_vacancies_and_collapse_cnn_duplicates(pipeline):
    pa = "https://pamediagroup.livevacancies.co.uk/#/applicant/"
    first, second = (pipeline.canonical(pa + vac) for vac in ("1738", "1739"))
    assert pipeline.deep_link(first) and pipeline.link_key(first) != pipeline.link_key(second)
    wbd = "https://careers.wbd.com/global/en/job/WAMEGLOBALR000110066EXTERNALENGLOBAL/CNN-London-News-Desk-Reporting-Intern"
    workday = "https://warnerbros.wd5.myworkdayjobs.com/global/job/London/CNN-London-News-Desk-Reporting-Intern_R000110066-1"
    assert pipeline.link_key(wbd) == pipeline.link_key(workday)


def test_rolling_grant_reads_main_content_after_an_article_preview(pipeline, monkeypatch):
    src = {"name": "Reporting grants", "key": "page-reporting-grants", "title": "Data Journalism Reporting Grant",
           "url": "https://grants.example.org/reporting"}
    raw = """<article>Data Journalism Reporting Grant</article><main>
        <p>The grant opportunity is now open. We review applications on a first come, rolling basis.</p>
        </main>"""
    monkeypatch.setattr(pipeline, "robots_ok", lambda url: True)
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({src["url"]: raw}))
    _, rows = pipeline.FETCHERS["funding_call"](src)
    assert len(rows) == 1 and rows[0]["category_hint"] == "fellowship"
