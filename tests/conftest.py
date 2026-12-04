import importlib, json, os, shutil, sys
from pathlib import Path
import pytest

import tempfile
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "pipeline"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixtures_gen  # noqa: E402
FIX = fixtures_gen.write(Path(tempfile.mkdtemp(prefix="gor-fixtures-")))   # fresh dates every run


class Resp:
    def __init__(self, text="", status=200, headers=None):
        self.text, self.status_code, self.headers = text, status, headers or {}
    def json(self):
        return json.loads(self.text)
    @property
    def content(self):
        return self.text.encode()
    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            e = requests.HTTPError(f"HTTP {self.status_code}")
            e.response = self
            raise e


ROUTES = {
    "www.gov.uk/api/content/skilled-worker-visa": "govuk_skilled.json",
    "fellowship.example.org/apply": "prog_open.html",
    "api.smartrecruiters.com/v1/companies/ReachPLC/postings/744000101": "sr_detail.json",
    "api.smartrecruiters.com/v1/companies/ReachPLC/postings": "sr_list.json",
    "careers.bbc.co.uk/services/rss/job/": "bbc.xml",
    "journoresources.org.uk/journalism-jobs-internships": "journo.html",
    "w4mpjobs.org/SearchJobs.aspx": "w4mp.html",
    "boards-api.greenhouse.io/v1/boards/stripe/": "gh_stripe.json",
    "boards-api.eu.greenhouse.io/v1/boards/financialtimes33/": "gh_ft.json",
    "api.lever.co/v0/postings/spotify": "lever_spotify.json",
    "api.ashbyhq.com/posting-api/job-board/openai": "ashby_openai.json",
    "jobs.nottingham.ac.uk/RSS": "feed.xml",
    "academictransfer.com/en/jobs/": "page.html",
    "arbeitnow.com/api/job-board-api": "arbeitnow.json",
    "api.adzuna.com/v1/api/jobs/gb/search": "adzuna_gb.json",
    "api.adzuna.com/v1/api/jobs/nl/search": "adzuna_nl.json",
    "www.reed.co.uk/api/1.0/search": "reed.json",
    "remotive.com/api/remote-jobs": "remotive.json",
    "remoteok.com/api": "remoteok.json",
    "/wday/cxs/thomsonreuters/External_Career_Site/job/United-Kingdom-London/Reuters-News-Internship_JREQ1": "wd_detail.json",
    "/wday/cxs/thomsonreuters/External_Career_Site/jobs": "wd_list.json",
    "bloomberg.avature.net/careers/JobDetail/": "avature_detail.html",
    "bloomberg.avature.net/careers/SearchJobs": "avature.html",
    "ind.nl/en/public-register-recognised-sponsors/public-register-work": "ind_register.html",
    "arbeitnow.co.uk/api/job-board-api": "arbeitnow_uk.json",
    "uk.jooble.org/api/": "jooble_uk.json",
    "jsearch.p.rapidapi.com/search": "jsearch.json",
}


def make_fake(overrides=None):
    overrides = overrides or {}
    def fake_get(url, timeout=None, **kw):
        if url.endswith("/robots.txt"):
            return Resp("", 404)
        if "gov.uk/api/content/government/publications/register-of-licensed-sponsors-workers" in url:
            return Resp(json.dumps({"details": {"attachments": [{"url": "https://assets.example/register.csv"}]}}))
        if url.endswith("register.csv"):
            return Resp((FIX / "register.csv").read_text())
        for frag, name in {**ROUTES, **overrides}.items():
            if frag in url:
                if name is None:
                    return Resp("not found", 404)
                return Resp(name if name.startswith(("{", "[", "<")) else (FIX / name).read_text())
        return Resp("not found", 404)
    return fake_get


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    root = tmp_path / "site"
    (root / "public" / "data").mkdir(parents=True)
    monkeypatch.setenv("GOR_ROOT", str(root))
    monkeypatch.setenv("GOR_SOURCES", str(FIX / "sources.json"))
    monkeypatch.setenv("GOR_PROFILE", str(Path(__file__).resolve().parent / "profile_permissive.json"))   # no relevance gate
    monkeypatch.setenv("GOR_WATCHLIST", str(FIX / "watchlist.json"))
    monkeypatch.setenv("GOR_DISCOVERY", str(tmp_path / "no-discovery.json"))      # board discovery has its own tests
    for k in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "REED_API_KEY", "JOOBLE_API_KEY", "RAPIDAPI_KEY", "GOR_RUN_ALL"):
        monkeypatch.delenv(k, raising=False)
    for m in ("fetch_opportunities", "classifier", "geo", "scoring"):
        sys.modules.pop(m, None)
    mod = importlib.import_module("fetch_opportunities")
    monkeypatch.setattr(mod.S, "get", make_fake())
    monkeypatch.setattr(mod.S, "post", make_fake())
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    monkeypatch.setattr(mod.STOP, "wait", lambda s: mod.STOP.is_set())
    mod.make_fake = make_fake
    return mod
