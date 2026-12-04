"""Board discovery, the new job-board platforms and the new APIs (December 2026)."""
import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def outputs(p):
    d = p.DATA
    feed = json.loads((d / "opportunities.json").read_text())
    feed["items"] = [{**feed["metadata"][row["id"]], **row} for row in feed["items"]]
    return feed, json.loads((d / "stats.json").read_text())


def gh_jobs(n=2, where="London, UK"):
    return json.dumps({"jobs": [{"title": f"Data Journalist {i}", "absolute_url": f"https://job-boards.greenhouse.io/tortoisemedia/jobs/{i}",
                                 "location": {"name": where}, "first_published": "2026-12-01T09:00:00Z",
                                 "content": "&lt;p&gt;Join Tortoise Media's newsroom as a data journalist. Visa sponsorship is available.&lt;/p&gt;"} for i in range(1, n + 1)]})


def use_discovery(pipeline, tmp_path, employers, settings=None):
    f = tmp_path / "discovery.json"
    f.write_text(json.dumps({"settings": dict({"probe_per_run": 500, "slugs_per_employer": 3}, **(settings or {})), "employers": employers}))
    pipeline.DISCOVERY_FILE = f
    pipeline._DISC = None


# ------------------------------------------------------------------ discovery
def test_slug_guesses_are_distinctive(pipeline):
    assert pipeline.slug_guesses("Tortoise Media") == ["tortoisemedia", "tortoise-media"]
    assert pipeline.slug_guesses("Der Spiegel") == ["derspiegel", "der-spiegel"]
    assert pipeline.slug_guesses("Bolt") == []                         # too short to tell apart from other companies
    assert pipeline.slug_guesses("Agence France-Presse (AFP)") == ["agencefrancepresse", "agence-france-presse"]


def test_same_employer(pipeline):
    assert pipeline.same_employer("POLITICO", "Politico Europe")
    assert pipeline.same_employer("Tortoise Media Ltd", "Tortoise Media")
    assert not pipeline.same_employer("Guardian Life Insurance", "Tortoise Media")


def test_discovery_finds_checks_and_remembers_boards(pipeline, tmp_path, monkeypatch):
    use_discovery(pipeline, tmp_path, [{"org": "Tortoise Media", "country": "GB", "sponsor_history": True},
                                       {"org": "Bellingcat", "country": "NL", "slugs": ["bellingcat"]},
                                       {"org": "Correctiv", "country": "DE", "slugs": ["correctiv"]}])
    routes = {
        "greenhouse.io/v1/boards/tortoisemedia/jobs": gh_jobs(),
        "greenhouse.io/v1/boards/tortoisemedia": json.dumps({"name": "Tortoise Media"}),
        "apply.workable.com/api/v1/widget/accounts/bellingcat": json.dumps({"name": "Bellingcat Plumbing Supplies", "jobs": [
            {"title": "Plumber", "shortcode": "AB1", "url": "https://apply.workable.com/bellingcat/j/AB1/", "city": "Leeds", "country": "United Kingdom"}]}),
        "correctiv.jobs.personio.de/xml": "<?xml version='1.0'?><workzag-jobs></workzag-jobs>",
    }
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake(routes))
    pipeline.run()
    state = json.loads((pipeline.DATA / "discovery_state.json").read_text())["boards"]
    assert state["greenhouse:tortoisemedia"]["status"] == "ok"
    assert state["workable:bellingcat"]["status"] == "mismatch"          # a board, but another company's
    assert state["personio:correctiv"]["status"] == "empty"              # exists, nothing to judge it by yet
    assert state["lever:tortoisemedia"]["status"] == "missing"
    opp, stats = outputs(pipeline)
    assert any(i["source_key"] == "disc-greenhouse-tortoisemedia" for i in opp["items"])
    assert not any(s["type"] == "probe" for s in stats["sources"])       # one summary line, not hundreds
    line = next(s for s in stats["sources"] if s["name"] == "Job-board discovery")
    assert "boards found for 1 of 3 employers" in line["error"]

    # next run: the found board is a regular source and Tortoise's other addresses aren't tried again
    pipeline.HEALTH.clear()
    pipeline._DISC = None
    working, batch, _, _ = pipeline.discovery()
    assert [s["key"] for s in working] == ["disc-greenhouse-tortoisemedia"]
    assert not any(s["org"] == "Tortoise Media" for s in batch)
    assert not any(s["cid"] in state for s in batch)                     # nothing is tried twice inside a month
    pipeline.run()
    opp2, _ = outputs(pipeline)
    assert any(i["source_key"] == "disc-greenhouse-tortoisemedia" for i in opp2["items"])


def test_board_without_company_name_needs_the_name_in_adverts_and_the_right_country(pipeline):
    src = {"org": "The Guardian", "country": "GB", "platform": "lever"}
    us = [{"title": "Claims Adjuster", "text": "Guardian Life is hiring.", "location": "New York, NY"}]
    uk = [{"title": "Data Journalist", "text": "Join the Guardian's data desk.", "location": "London"}]
    other = [{"title": "Data Journalist", "text": "Join our newsroom.", "location": "London"}]
    assert pipeline.verify_board(dict(src), us) == "mismatch"
    assert pipeline.verify_board(dict(src), uk) == "ok"
    assert pipeline.verify_board(dict(src), other) == "mismatch"
    assert pipeline.verify_board(dict(src), []) == "empty"


def test_probe_failures(pipeline):
    import requests
    r = type("R", (), {"status_code": 404})()
    e = requests.HTTPError("HTTP 404")
    e.response = r
    assert pipeline.probe_failure(e) == "missing"
    assert pipeline.probe_failure(pipeline.NotABoard("x")) == "missing"
    assert pipeline.probe_failure(requests.ConnectionError("timed out")) == "error"


def test_real_discovery_list_is_sound():
    d = json.loads((REPO / "pipeline" / "discovery.json").read_text())
    orgs = [e["org"] for e in d["employers"]]
    assert len(orgs) == len(set(orgs)) and len(orgs) >= 300
    assert all(len(s) >= 3 for e in d["employers"] for s in e.get("slugs", []))
    assert d["settings"]["probe_per_run"] <= 1000


# ------------------------------------------------------------------ the new platforms
def test_platform_fetchers(pipeline, monkeypatch):
    routes = {
        "apply.workable.com/api/v1/widget/accounts/telegraph": json.dumps({"name": "The Telegraph", "jobs": [
            {"title": "Newsletter Editor", "shortcode": "114F6DAC57", "url": "https://apply.workable.com/telegraph/j/114F6DAC57/",
             "locations": [{"city": "London", "country": "United Kingdom"}], "published_on": "2026-12-01", "description": "<p>Newsletters.</p>"}]}),
        "dutchnews.recruitee.com/api/offers": json.dumps({"offers": [
            {"title": "Reporter", "careers_url": "https://dutchnews.recruitee.com/o/reporter", "company_name": "DutchNews", "city": "Amsterdam",
             "country": "Netherlands", "employment_type_code": "parttime_permanent", "min_hours": 16, "max_hours": 20,
             "description": "<p>Write news in English.</p>", "published_at": "2026-12-01 10:00:00 UTC"}]}),
        "correctiv.jobs.personio.de/xml": ("<?xml version='1.0'?><workzag-jobs><position><id>42</id><subcompany>CORRECTIV</subcompany>"
                                           "<office>Berlin</office><name>Data Reporter (English)</name><schedule>full-time</schedule>"
                                           "<createdAt>2026-12-01T10:00:00+00:00</createdAt><jobDescriptions><jobDescription><name>Role</name>"
                                           "<value>&lt;p&gt;Investigations.&lt;/p&gt;</value></jobDescription></jobDescriptions></position></workzag-jobs>"),
        "zetland.teamtailor.com/jobs.rss": ("<rss><channel><title>Jobs at Zetland</title><item><title>English Editor</title>"
                                            "<link>https://zetland.teamtailor.com/jobs/1-english-editor</link><description>&lt;p&gt;Edit.&lt;/p&gt;</description>"
                                            "<pubDate>Tue, 01 Dec 2026 10:00:00 +0000</pubDate></item></channel></rss>"),
        "fullfact.bamboohr.com/careers/list": json.dumps({"result": [{"id": "7", "jobOpeningName": "Fact Checker", "departmentLabel": "Editorial",
                                                                      "location": {"city": "London", "state": "England"}}]}),
        "fullfact.bamboohr.com/careers/7/detail": json.dumps({"result": {"jobOpening": {"description": "<p>Check claims.</p>"}}}),
        "lighthouse.breezy.hr/json": json.dumps([{"name": "OSINT Researcher", "url": "https://lighthouse.breezy.hr/p/abc-osint-researcher",
                                                  "published_date": "2026-12-01T10:00:00Z", "location": {"name": "Amsterdam, NL"},
                                                  "company": {"name": "Lighthouse Reports"}, "type": {"name": "Full-Time"}}]),
    }
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake(routes))
    base = {"name": "x", "key": "k"}
    j = pipeline.fetch_workable(dict(base, slug="telegraph"))[1]
    assert j[0]["title"] == "Newsletter Editor" and j[0]["org"] == "The Telegraph" and "London" in j[0]["location"]
    r = pipeline.fetch_recruitee(dict(base, slug="dutchnews"))[1]
    assert r[0]["org"] == "DutchNews" and r[0]["text"].startswith("Part-time.") and "16-20 hours" in r[0]["text"]
    p = pipeline.fetch_personio(dict(base, slug="correctiv"))[1]
    assert p[0]["url"] == "https://correctiv.jobs.personio.de/job/42" and "Investigations" in p[0]["text"] and p[0]["location"] == "Berlin"
    t = pipeline.fetch_teamtailor(dict(base, slug="zetland", probe=True))[1]
    assert t[0]["org"] == "Zetland" and t[0]["posted_at"].startswith("2026-12-01")
    b = pipeline.fetch_bamboohr(dict(base, slug="fullfact"))[1]
    assert b[0]["url"] == "https://fullfact.bamboohr.com/careers/7" and "Check claims" in b[0]["text"]
    z = pipeline.fetch_breezy(dict(base, slug="lighthouse"))[1]
    assert z[0]["org"] == "Lighthouse Reports" and z[0]["location"].startswith("Amsterdam")
    # a careers address that redirects to the platform's sales page is not a board
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"nobody.bamboohr.com/careers/list": "<html>BambooHR: HR software</html>"}))
    try:
        pipeline.fetch_bamboohr(dict(base, slug="nobody"))
        assert False, "should not be read as a board"
    except Exception as e:
        assert pipeline.probe_failure(e) == "missing"


# ------------------------------------------------------------------ the new APIs and pages
def test_the_muse_and_jobtech(pipeline, monkeypatch):
    muse = json.dumps({"page": 0, "page_count": 1, "results": [
        {"name": "Newsletters Assistant Editor, London", "publication_date": "2026-12-01T10:00:00Z", "contents": "<p>The 7 newsletter.</p>",
         "locations": [{"name": "London, United Kingdom"}], "levels": [{"name": "Mid Level"}], "categories": [{"name": "Writing and Editing"}],
         "refs": {"landing_page": "https://www.themuse.com/jobs/thewashingtonpost/newsletters-assistant-editor-london"},
         "company": {"name": "The Washington Post"}}]})
    jt = json.dumps({"hits": [{"headline": "PhD student in Media and Communication", "webpage_url": "https://arbetsformedlingen.se/platsbanken/annonser/123",
                               "employer": {"name": "Lund University"}, "workplace_address": {"municipality": "Lund"},
                               "description": {"text": "Doctoral studentship, four years, salaried."}, "publication_date": "2026-12-01T09:00:00",
                               "application_deadline": "2027-01-15T23:59:59", "working_hours_type": {"label": "Heltid"}}]})
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"themuse.com/api/public/jobs": muse, "jobsearch.api.jobtechdev.se/search": jt}))
    m = pipeline.fetch_themuse({"name": "The Muse", "key": "api-themuse", "searches": [{"locations": ["London, United Kingdom"], "pages": 2}]})[1]
    assert m[0]["org"] == "The Washington Post" and m[0]["url"].startswith("https://www.themuse.com/jobs/") and "Mid Level" in m[0]["text"]
    s = pipeline.fetch_jobtech({"name": "JobTech", "key": "api-jobtech", "searches": ["PhD student communication"]})[1]
    assert s[0]["org"] == "Lund University" and s[0]["deadline"] == "2027-01-15" and "Lund" in s[0]["location"]


def test_jsearch_query_sets_rotate_and_ask_for_pages(pipeline, monkeypatch):
    seen = []

    def fake(url, timeout=None, params=None, **kw):
        seen.append(dict(params or {}))
        from conftest import Resp
        return Resp(json.dumps({"data": []}))
    monkeypatch.setenv("RAPIDAPI_KEY", "k")
    monkeypatch.setattr(pipeline.S, "get", fake)
    sets = [[{"q": "a", "pages": 3}], [{"q": "b"}], [{"q": "c", "country": "de", "pages": 2}]]
    pipeline.fetch_jsearch({"name": "JSearch", "key": "api-jsearch-gb", "country": "gb", "query_sets": sets})
    want = sets[pipeline.NOW.toordinal() % 3][0]
    assert seen[0]["query"] == want["q"] and seen[0]["num_pages"] == want.get("pages", 1) and seen[0]["country"] == want.get("country", "gb")


def test_job_board_page_reads_employer_and_place(pipeline, monkeypatch):
    listing = ('<html><ul><li><a href="https://www.nctj.com/jobs/news-sub-editor-news-uk-london/">News sub-editor</a></li>'
               '<li><a href="https://www.nctj.com/jobs/video-journalist-sky-news/">Video Journalist - Sky News</a></li></ul></html>')
    advert = ("<html><h1>News sub-editor</h1><p>Employer</p><p>News UK</p><p>Location</p><p>London</p>"
              "<p>Sub-edit copy for The Times. Application deadline: 9 Jan 2027</p></html>")
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({"nctj.com/find-a-job/jobs-board": listing, "nctj.com/jobs/": advert}))
    cfg = json.loads((REPO / "pipeline" / "sources.json").read_text())
    src = dict(next(p for p in cfg["pages"] if p["name"].startswith("NCTJ jobs board")), key="page-nctj", kind="page")
    jobs = pipeline.fetch_page(src)[1]
    assert len(jobs) == 2 and jobs[0]["org"] == "News UK" and jobs[0]["location"] == "London"


def test_newsroom_sources_are_listed():
    cfg = json.loads((REPO / "pipeline" / "sources.json").read_text())
    orgs = {s["org"] for s in cfg["ats"]} | {s["org"] for s in cfg["sites"]}
    for o in ("The New York Times", "The Telegraph", "Financial Times", "Newsweek", "Reuters (Thomson Reuters)", "Bloomberg"):
        assert o in orgs, o
    names = " ".join(p["name"] for p in cfg["pages"] + cfg["feeds"] + cfg["apis"])
    for n in ("NCTJ jobs board", "News UK careers", "BBC Careers", "The Muse", "Arbetsförmedlingen"):
        assert n in names, n


def test_pinpoint_smartrecruiters_probe_and_oracle(pipeline, monkeypatch):
    pin = json.dumps({"data": [{"id": "9", "title": "Researcher", "url": "https://fullfact.pinpointhq.com/en/postings/abc",
                                "location": {"name": "London"}, "employment_type_text": "Part Time", "workplace_type_text": "Hybrid",
                                "description": "<p>Research claims.</p>", "deadline_at": "2027-01-10T23:59:00Z"}]})
    oracle_list = json.dumps({"items": [{"TotalJobsCount": 1, "requisitionList": [
        {"Id": "21", "Title": "Communications Analyst", "PrimaryLocation": "Brussels, Belgium", "PostedDate": "2026-12-01"}]}]})
    oracle_detail = json.dumps({"items": [{"ExternalDescriptionStr": "<p>Information integrity programme.</p>", "PrimaryLocation": "Brussels, Belgium"}]})
    monkeypatch.setattr(pipeline.S, "get", pipeline.make_fake({
        "fullfact.pinpointhq.com/postings.json": pin,
        "api.smartrecruiters.com/v1/companies/nobodyhere/postings": json.dumps({"content": [], "totalFound": 0}),
        "recruitingCEJobRequisitionDetails": oracle_detail, "recruitingCEJobRequisitions": oracle_list}))
    p = pipeline.fetch_pinpoint({"name": "x", "key": "k", "slug": "fullfact"})[1]
    assert p[0]["url"] == "https://fullfact.pinpointhq.com/en/postings/abc" and p[0]["text"].startswith("Part Time.") and p[0]["deadline"] == "2027-01-10"
    try:
        pipeline.fetch_smartrecruiters({"name": "x", "key": "k", "slug": "nobodyhere", "org": "Nobody", "probe": True})
        assert False
    except Exception as e:
        assert pipeline.probe_failure(e) == "missing"
    o = pipeline.fetch_oracle_hcm({"name": "UNDP", "key": "site-oracle-undp", "host": "estm.fa.em2.oraclecloud.com", "org": "UNDP",
                                   "searches": ["communication"]})[1]
    assert o[0]["url"].endswith("/sites/CX_1/job/21") and "Information integrity" in o[0]["text"] and o[0]["location"] == "Brussels, Belgium"


def test_nationals_only_posts_and_engineering_phds_go():
    import classifier
    import scoring
    it = {"title": "Communications Intern (Nationals only)", "text": "", "org": "UNDP", "location": "Ulan Bator, Mongolia"}
    assert classifier.classify(it, {"category": "job"}) == (False, "only for nationals of that country or internal staff")
    it = {"title": "Policy Analyst [Open to Tier 1 & 2 applicants]", "text": "", "org": "UNDP", "location": "Kampala"}
    assert not classifier.classify(it, {"category": "job"})[0]
    prof = scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))
    phd = {"title": "PhD student in Reactive Multiphase Flow modeling with AI integration", "category": "phd", "country": "SE",
           "badge": "Likely", "text": "The project develops a digital platform for communication between models."}
    assert not prof.relevant(phd)[0]
