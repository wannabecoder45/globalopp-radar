"""
GlobalOpp Radar: hourly data engine.

Fetches employer job boards (Greenhouse, Lever, Ashby), job-search APIs (Arbeitnow without a key;
Adzuna and Reed with free keys), PhD and research feeds (RSS/Atom) and public listing pages.
Normalises, classifies (sponsorship / funding badge), checks pay against visa salary rules,
scores personal fit, de-duplicates and prunes. Writes:
  public/data/opportunities.json      the feed the site loads
  public/data/details/<source>.json   full descriptions, loaded when a listing is opened
  public/data/stats.json              counts, source health and run history
  public/data/outreach_directory.json "Who to Approach" playbooks (validated copy)
  public/data/feed.xml                RSS: newest listings
  public/data/feed-best-matches.xml   RSS: newest strong matches for your profile

Free throughout. Run:  python pipeline/fetch_opportunities.py
"""
import csv
import datetime as dt
import hashlib
import html
import io
import json
import os
import re
import sys
import threading
import time
import urllib.robotparser
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from pathlib import Path
from urllib.parse import quote, parse_qsl, urlencode, urljoin, urlparse, urlunparse
from xml.sax.saxutils import escape as xml_escape

import requests
from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import classifier  # noqa: E402
import geo  # noqa: E402
import focus  # noqa: E402
from targeted_sources import academictransfer, adverts, careers, early_careers, funding, jobbnorge, open_boards, rotation, serpapi  # noqa: E402
import scoring  # noqa: E402

ROOT = Path(os.getenv("GOR_ROOT", HERE.parent))
SOURCES_FILE = Path(os.getenv("GOR_SOURCES", HERE / "sources.json"))
PROFILE_FILE = Path(os.getenv("GOR_PROFILE", HERE / "profile.json"))
OUTREACH_SRC = HERE / "outreach_directory.json"
DATA = ROOT / "public" / "data"
DETAILS = DATA / "details"
CACHE = ROOT / ".cache"

CFG = json.loads(SOURCES_FILE.read_text())
SET = CFG.get("settings", {})
PROFILE = scoring.Profile(json.loads(PROFILE_FILE.read_text()) if PROFILE_FILE.exists() else {})
NOW = dt.datetime.now(dt.timezone.utc)
NOW_ISO = NOW.isoformat(timespec="seconds").replace("+00:00", "Z")
T0 = time.time()

S = requests.Session()
S.headers.update({"User-Agent": CFG.get("user_agent", "GlobalOppRadar/1.0"), "Accept": "application/json, text/html;q=0.9, */*;q=0.5"})
HEALTH = []
LANG_DROPS = {}         # language -> listings dropped because they need it
_last_hit = {}


class NotConfigured(Exception):
    """An optional source that needs a key the owner hasn't added. Reported as 'needs a key', not as a failure."""


# ======================================================================== http
SLOW_HOSTS = {"myworkdayjobs.com": 2.5, "avature.net": 1.5, "reed.co.uk": 0.7, "recruitee.com": 0.4, "personio.de": 1.0, "pinpointhq.com": 0.5,
              "personio.com": 1.0, "teamtailor.com": 0.5, "bamboohr.com": 0.6, "breezy.hr": 0.5, "workable.com": 6.0}    # career platforms that rate-limit quickly (seen: Workday 429)


_host_locks, _locks_guard = {}, threading.Lock()
STOP = threading.Event()        # set when the run's time is up: fetchers still going stop at their next request


class TimeUp(BaseException):
    """Raised inside a fetcher still running when the time budget is spent (a BaseException, so a fetcher's own
    'except Exception' can't swallow it and keep looping)."""


def _host_lock(host):
    with _locks_guard:
        return _host_locks.setdefault(host, threading.Lock())


def polite(method, url, tries=3, **kw):
    """GET/POST with a per-host delay and exponential backoff on 429/5xx. Sources are fetched in parallel, but each host
    gets one request at a time, spaced by the delay. Platforms in SLOW_HOSTS share one, slower pace across all their
    employer sites, because they rate-limit by caller rather than by site."""
    host = urlparse(url).netloc
    delay = SET.get("request_delay_s", 0.6)
    for dom, d in SLOW_HOSTS.items():
        if host.endswith(dom):
            host, delay = dom, d
    last = None
    send = S.post if method == "POST" else S.get
    lock = _host_lock(host)
    for attempt in range(tries):
        if STOP.is_set() and threading.current_thread().name.startswith("fetch"):
            raise TimeUp("the run's time limit was reached")      # only source fetchers stop; the watchlist still runs
        try:
            with lock:
                wait = delay - (time.time() - _last_hit.get(host, 0))
                if wait > 0:
                    time.sleep(wait)
                try:
                    r = send(url, timeout=30, **kw)
                finally:
                    _last_hit[host] = time.time()
            if r.status_code == 429 or r.status_code >= 500:
                retry = r.headers.get("Retry-After", "")
                time.sleep(min(int(retry), 60) if retry.isdigit() else 2 ** attempt * 5)
                last = requests.HTTPError(f"HTTP {r.status_code}")
                continue
            r.raise_for_status()
            return r
        except requests.exceptions.ProxyError:
            raise
        except requests.RequestException as e:
            last = e
            if getattr(getattr(e, "response", None), "status_code", 0) in (400, 401, 403, 404, 410):
                break
            time.sleep(2 ** attempt * 2)
    raise last


def polite_get(url, tries=3, **kw):
    return polite("GET", url, tries, **kw)


def polite_post(url, tries=3, **kw):
    return polite("POST", url, tries, **kw)


SECRET_ENV = ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "REED_API_KEY", "JOOBLE_API_KEY", "RAPIDAPI_KEY", "SERPAPI_KEY", "FANTASTIC_JOBS_API_KEY")


def scrub(text):
    """Never let an API key reach the public data files (error messages can contain request URLs)."""
    text = str(text)
    for name in SECRET_ENV:
        v = os.getenv(name)
        if v and len(v) >= 4:
            text = text.replace(v, "***")
    return text


_robots = {}


def robots_ok(url):
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = S.get(base + "/robots.txt", timeout=15)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException:
            rp.parse([])
        _robots[base] = rp
    return _robots[base].can_fetch(S.headers["User-Agent"], url)


def health(name, kind, ok, count=0, error="", ms=0, url="", status=None, ran_at=None):
    err, url = scrub(error), scrub(url)
    if "ProxyError" in err or "Tunnel connection failed" in err:
        err = "network blocked"
    elif "404" in err:
        err = "HTTP 404: board or page not found (check the slug or URL)"
    elif "429" in err:
        err = "HTTP 429: rate limited"
    elif "401" in err or "403" in err:
        err = "HTTP 401/403: refused (check the API key)" if kind in ("adzuna", "reed", "jooble", "jsearch", "serpapi") else "HTTP 403: refused"
    HEALTH.append({"name": name, "type": kind, "ok": ok, "status": status or ("ok" if ok else "failed"), "count": count,
                   "error": err[:180], "ms": ms, "url": url, "ran_at": NOW_ISO if ran_at is None else ran_at})
    print(f"[{(status or ('ok' if ok else 'ERR'))[:4]:4}] {kind:9} {name}: {count} {err}", flush=True)


# ======================================================================== text helpers
def text_of(raw_html):
    """Readable plain text from HTML (keeps paragraph breaks)."""
    if not raw_html:
        return ""
    raw_html = html.unescape(raw_html) if "&lt;" in raw_html else raw_html
    soup = BeautifulSoup(raw_html, "html.parser")
    for br in soup.find_all(["br"]):
        br.replace_with("\n")
    for blk in soup.find_all(["p", "li", "h1", "h2", "h3", "h4", "div", "tr", "article", "section", "ul", "ol"]):
        blk.insert_before("\n")
        blk.insert_after("\n")
    for li in soup.find_all("li"):
        li.insert_before("• ")
    t = soup.get_text("")
    t = re.sub(r"[ \t ]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n\n", t)
    return t.strip()


def one_line(t, n):
    t = re.sub(r"\s+", " ", t or "").strip()
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


GENERIC_PATHS = {"", "jobs", "job", "careers", "career", "vacancies", "vacancy", "postgraduate", "research", "phd", "phds", "study",
                 "opportunities", "work-with-us", "join-us", "en", "en-gb", "home", "index.html", "index.php", "apply", "about", "funding"}
ID_PARAM = re.compile(r"(^|&)(gh_jid|jobid|job_id|jobId|id|ref|jk|vacancy|vacancyid|req|reqid|requisition|jid|pid|show|positionid|vacancyId)=", re.I)
PA_VACANCY_HOST = "pamediagroup.livevacancies.co.uk"
PA_VACANCY_ID = re.compile(r"/applicant/\d+/?$")


def deep_link(url):
    """True when the link points at one opening (a path below the site's job index, or an id parameter), not a homepage."""
    try:
        p = urlparse(url or "")
    except ValueError:
        return False
    if not p.netloc:
        return False
    if ID_PARAM.search(p.query or "") or (p.hostname == PA_VACANCY_HOST and PA_VACANCY_ID.fullmatch(p.fragment)):
        return True
    segs = [s for s in (p.path or "").split("/") if s]
    return bool(segs) and not (len(segs) == 1 and segs[0].lower() in GENERIC_PATHS)


def canonical(url):
    if not url:
        return ""
    p = urlparse(url.strip())
    # drop tracking parameters only; ids such as ?ref=ENG422 or ?gh_jid=123 identify the listing
    q = [(k, v) for k, v in parse_qsl(p.query) if not re.match(r"(utm_|gh_src$|lever-(source|origin)|fbclid$|gclid$|mc_cid$|mc_eid$|srsltid$)", k, re.I)]
    host = p.netloc.lower()
    if host.endswith("indeed.com"):
        q = [(k, v) for k, v in q if k == "jk"]
    elif host.endswith("totaljobs.com"):
        q = []
    fragment = p.fragment.rstrip("/") if host == PA_VACANCY_HOST and PA_VACANCY_ID.fullmatch(p.fragment) else ""
    return urlunparse(((p.scheme or "https").lower(), host, p.path.rstrip("/") or "/", "", urlencode(q), fragment))


def iso(value):
    """Best-effort ISO timestamp (UTC) from the many date formats feeds use."""
    if value in (None, ""):
        return ""
    if isinstance(value, (int, float)):
        return dt.datetime.fromtimestamp(value / 1000 if value > 1e11 else value, dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    v = str(value).strip()
    fmts = ["%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d", "%a, %d %b %Y %H:%M:%S %Z", "%a, %d %b %Y %H:%M:%S %z", "%d/%m/%Y", "%d %b %Y", "%d %B %Y"]
    for f in fmts:
        try:
            d = dt.datetime.strptime(v.replace("Z", "+0000") if "%z" in f else v, f)
            if d.tzinfo is None:
                d = d.replace(tzinfo=dt.timezone.utc)
            return d.astimezone(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        except ValueError:
            continue
    try:                                   # e.g. 2026-11-30T09:15:00.0000000 (7-digit fractions)
        d = dt.datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", v).replace("Z", "+00:00"))
        d = d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    except ValueError:
        return ""


def make_id(*parts):
    return hashlib.sha1("|".join(str(p).lower().strip() for p in parts).encode()).hexdigest()[:14]


def host_domain(url):
    h = urlparse(url or "").netloc.lower()
    return re.sub(r"^(www|jobs|careers|employment|vacatures|werkenbij|api|boards|job-boards)\.", "", h)


def norm_org(name):
    n = (name or "").lower().replace("&", " and ")
    n = re.sub(r"[.']", "", n)
    n = re.sub(r"[^a-z0-9 ]", " ", n)
    n = re.sub(r"\b(ltd|limited|plc|llp|lp|llc|inc|uk|group|the|co|company|holdings|bv|b v|nv|n v|gmbh|sa)\b", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def new_item(source, title, url, org="", location="", text="", posted="", salary="", team="", **extra):
    it = {"title": one_line(title, 180), "org": one_line(org or source.get("org", ""), 120), "location": one_line(location, 120),
          "url": canonical(url), "text": text or "", "posted_at": iso(posted), "salary": salary or "", "team": one_line(team, 80),
          "source": source["name"], "source_key": source["key"], "domain": source.get("domain") or ""}
    it.update(extra)
    return it


def money(cur, lo, hi=None, per=""):
    s = {"GBP": "£", "EUR": "€", "USD": "$"}.get(cur, (cur + " ") if cur else "")
    out = f"{s}{int(lo):,}" + (f"–{s}{int(hi):,}" if hi and int(hi) != int(lo) else "")
    return out + (f" {per}" if per else "")


# ======================================================================== employer boards
def fetch_greenhouse(src):
    hosts = ["https://boards-api.eu.greenhouse.io", "https://boards-api.greenhouse.io"] if src.get("eu") else \
            ["https://boards-api.greenhouse.io", "https://boards-api.eu.greenhouse.io"]
    first = None
    for h in hosts:
        url = f"{h}/v1/boards/{src['slug']}/jobs?content=true"
        try:
            jobs = polite_get(url, tries=2).json().get("jobs")
            if not isinstance(jobs, list):
                raise ValueError("invalid Greenhouse job response")
            return url, [new_item(src, j.get("title"), j.get("absolute_url"), location=(j.get("location") or {}).get("name", ""),
                                  text=text_of(j.get("content", "")), posted=j.get("first_published") or j.get("updated_at"),
                                  team=", ".join(d.get("name", "") for d in (j.get("departments") or [])[:2])) for j in jobs
                         if not src.get("rotation") or rotation.candidate(j.get("title"))]
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            first = first or e
    raise first


def fetch_lever(src):
    last = None
    for h in ("https://api.lever.co", "https://api.eu.lever.co"):
        url = f"{h}/v0/postings/{src['slug']}?mode=json"
        try:
            data = polite_get(url, tries=2).json()
            out = []
            if not isinstance(data, list):
                raise ValueError("invalid Lever job response")
            for j in data:
                if src.get("rotation") and not rotation.candidate(j.get("text")):
                    continue
                c = j.get("categories") or {}
                sal, sr = "", j.get("salaryRange") or {}
                if sr.get("min"):
                    per = ("per " + re.sub(r"^per-|-(salary|wage)$", "", sr["interval"]).replace("-", " ")) if sr.get("interval") else ""
                    sal = money(sr.get("currency", "USD"), sr["min"], sr.get("max"), per)
                body = j.get("descriptionPlain") or text_of(j.get("description", ""))
                for lst in j.get("lists") or []:
                    body += f"\n\n{lst.get('text', '')}\n" + text_of(lst.get("content", ""))
                body += "\n\n" + (j.get("additionalPlain") or "")
                locs = c.get("allLocations") or [c.get("location", "")]
                loc = " / ".join(l for l in locs if l) + (" (Remote)" if (j.get("workplaceType") or "").lower() == "remote" else "")
                out.append(new_item(src, j.get("text"), j.get("hostedUrl"), location=loc, text=adverts.with_schedule(body.strip(), c.get("commitment")), posted=j.get("createdAt"),
                                    salary=sal, team=c.get("team") or c.get("department") or ""))
            return url, out
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            last = e
    raise last


def fetch_ashby(src):
    url = f"https://api.ashbyhq.com/posting-api/job-board/{src['slug']}?includeCompensation=true"
    data = polite_get(url).json()
    out = []
    if not isinstance(data.get("jobs"), list):
        raise ValueError("invalid Ashby job response")
    for j in data["jobs"]:
        if j.get("isListed") is False or (src.get("rotation") and not rotation.candidate(j.get("title"))):
            continue
        loc = j.get("location") or ""
        sec = [s.get("location", "") for s in (j.get("secondaryLocations") or []) if isinstance(s, dict)]
        if sec:
            loc = " / ".join([loc] + sec[:3])
        if j.get("isRemote"):
            loc += " (Remote)"
        out.append(new_item(src, j.get("title"), j.get("jobUrl"), location=loc, text=adverts.with_schedule(j.get("descriptionPlain") or text_of(j.get("descriptionHtml", "")), j.get("employmentType")),
                            posted=j.get("publishedAt"), salary=(j.get("compensation") or {}).get("compensationTierSummary") or "",
                            team=j.get("department") or j.get("team") or ""))
    return url, out


# ======================================================================== job-search APIs
def fetch_arbeitnow(src):
    visa_only = src.get("visa_only", True)
    base = src.get("base", "https://www.arbeitnow.com/api/job-board-api") + ("?visa_sponsorship=true" if visa_only else "?")
    out = []
    for page in range(1, src.get("pages", 3) + 1):
        data = polite_get(f"{base}&page={page}").json()
        rows = data.get("data", [])
        for j in rows:
            loc = (j.get("location") or "") + (" (Remote)" if j.get("remote") else "")
            out.append(new_item(src, j.get("title"), j.get("url"), org=j.get("company_name", ""), location=loc,
                                text=text_of(j.get("description", "")), posted=j.get("created_at"),
                                team=", ".join((j.get("tags") or [])[:3]), visa_feed=visa_only,
                                job_types=", ".join(j.get("job_types") or []), default_country=src.get("country", "").upper()))
        if not rows or not (data.get("links") or {}).get("next"):
            break
    budget = src.get("detail_limit", 40) if src.get("official_links") else 0
    for it in out:                       # each advert page links to the employer's own system (SmartRecruiters, Teamtailor...)
        if budget <= 0:
            break
        if not worth_reading(it["title"]) or not robots_ok(it["url"]):
            continue
        budget -= 1
        try:
            apply = official_link(polite_get(it["url"]).text, it["url"])
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            continue
        if apply:
            it["apply_url"] = canonical(apply)
    return base, out


def fetch_adzuna(src):
    app_id, key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not (app_id and key):
        raise NotConfigured("needs a free key: add the ADZUNA_APP_ID and ADZUNA_APP_KEY secrets (see README)")
    cc = src["country"]
    cur = {"gb": "GBP", "nl": "EUR", "de": "EUR", "fr": "EUR", "ie": "EUR", "us": "USD"}.get(cc, "")
    out, errors = [], 0
    for term in src["terms"]:
        url = f"https://api.adzuna.com/v1/api/jobs/{cc}/search/1"
        try:
            r = polite_get(url, params={"app_id": app_id, "app_key": key, "what_phrase": term, "results_per_page": 50,
                                        "max_days_old": 14, "content-type": "application/json"})
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            errors += 1
            continue
        for j in r.json().get("results", []):
            real = str(j.get("salary_is_predicted", "0")) == "0" and j.get("salary_min")
            sal = money(cur, j["salary_min"], j.get("salary_max"), "a year") if real else ""
            out.append(new_item(src, j.get("title"), j.get("redirect_url"), org=(j.get("company") or {}).get("display_name", ""),
                                location=(j.get("location") or {}).get("display_name", ""), text=text_of(j.get("description", "")),
                                posted=j.get("created"), salary=sal, team=(j.get("category") or {}).get("label", ""),
                                salary_min=j.get("salary_min") if real else None, salary_max=j.get("salary_max") if real else None,
                                default_country=cc.upper()))
    if errors == len(src["terms"]):
        raise RuntimeError("every Adzuna request failed (check the keys or the daily quota)")
    return "https://api.adzuna.com/v1/api/jobs/" + cc, out


def fetch_reed(src):
    key = os.getenv("REED_API_KEY")
    if not key:
        raise NotConfigured("needs a free key: add the REED_API_KEY secret (see README)")
    out, errors = [], 0
    calls = [(t, p) for t in src["terms"] for p in range(int(src.get("pages", 1)))]
    short, ok_calls = set(), 0             # terms whose first page wasn't full get no second page
    for term, page in calls:
        if term in short:
            continue
        try:
            r = polite_get("https://www.reed.co.uk/api/1.0/search", params={"keywords": term, "resultsToTake": 100, "resultsToSkip": page * 100,
                                                                             **(src.get("params") or {})}, auth=(key, ""))
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            errors += 1
            continue
        results = r.json().get("results", [])
        ok_calls += 1
        if len(results) < 100:
            short.add(term)
        for j in results:
            lo, hi = j.get("minimumSalary"), j.get("maximumSalary")
            out.append(new_item(src, j.get("jobTitle"), j.get("jobUrl"), org=j.get("employerName", ""), location=j.get("locationName", ""),
                                text=text_of(j.get("jobDescription", "")), posted=iso(j.get("date")),
                                salary=money("GBP", lo, hi, "a year") if lo else "", salary_min=lo, salary_max=hi,
                                deadline=(iso(j.get("expirationDate")) or "")[:10], default_country="GB", job_id=j.get("jobId")))
    if errors and not ok_calls:
        raise RuntimeError("every Reed request failed (check the key)")
    if errors > ok_calls:                  # a half-failed run must not replace what was there: report it, so last run's listings stay
        raise RuntimeError(f"Reed refused {errors} of {errors + ok_calls} searches (probably its rate limit); last run's listings are kept")
    if errors:
        src["_diag"] = f"{errors} of {errors + ok_calls} searches failed"
    # Search results carry only the first ~450 characters of the advert, where sponsorship lines are rarely found:
    # fetch the full advert for roles whose title fits the profile (reusing last run's copy when there is one).
    seen, uniq = set(), []
    for it in out:
        if it.get("job_id") not in seen:
            seen.add(it.get("job_id"))
            uniq.append(it)
    try:
        prev = json.loads((DETAILS / f"{src['key']}.json").read_text())
    except (OSError, ValueError):
        prev = {}
    budget, refresh = src.get("detail_limit", 150), src.get("refresh_limit", 30)
    for it in uniq:
        if budget <= 0 or not it.get("job_id"):
            continue
        if any(b in (it["org"] or "").lower() for b in PROFILE.blocked) or not PROFILE.match({"title": it["title"], "text": ""})[2]:
            continue
        cached = prev.get(make_id(it["url"], it["title"], it["org"])) or {}
        old = cached.get("text", "")
        if len(old) > len(it["text"]) + 50 and ("apply_url" in cached or refresh <= 0):
            it["text"] = old
            if "apply_url" in cached:        # '' means read before: applied for on Reed itself
                it["apply_url"] = "" if same_site(cached["apply_url"], it["url"]) else cached["apply_url"]
            continue
        if len(old) > len(it["text"]) + 50:
            refresh -= 1                     # read before Reed's external links were kept: read once more, a few a run
        budget -= 1
        try:
            d = polite_get(f"https://www.reed.co.uk/api/1.0/jobs/{it['job_id']}", auth=(key, "")).json()
            full = text_of(d.get("jobDescription", ""))
            if len(full) > len(it["text"]):
                it["text"] = full
            if bool(d.get("partTime")) != bool(d.get("fullTime")):
                it["text"] = adverts.with_schedule(it["text"], "Part-time" if d.get("partTime") else "Full-time")
            ext = (d.get("externalUrl") or "").strip()
            ok = ext.startswith("http") and deep_link(ext) and not WALLED.search(ext) and not same_site(ext, it["url"])
            it["apply_url"] = canonical(ext) if ok else ""     # Reed sometimes gives its own advert as the "external" link
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            pass
    return "https://www.reed.co.uk/api/1.0/search", uniq


def fetch_jooble(src):
    """Jooble REST API: POST https://<country>.jooble.org/api/<key>. Free key on request (jooble.org/api/about)."""
    key = os.getenv("JOOBLE_API_KEY")
    if not key:
        raise NotConfigured("needs a free key: request one at jooble.org/api/about, then add the JOOBLE_API_KEY secret (see README)")
    host = src.get("host", "uk.jooble.org")
    out, errors = [], 0
    for term in src["terms"]:
        try:
            r = polite_post(f"https://{host}/api/{key}", json={"keywords": term, "location": src.get("location", ""),
                                                              "page": "1", "ResultOnPage": str(src.get("per_term", 50))})
            rows = r.json().get("jobs") or []
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            errors += 1
            continue
        for j in rows:
            out.append(new_item(src, html.unescape(j.get("title") or ""), j.get("link"), org=j.get("company", ""),
                                location=j.get("location", ""), text=text_of(j.get("snippet", "")), posted=j.get("updated"),
                                salary=html.unescape(j.get("salary") or ""), team=j.get("type", ""),
                                default_country=src.get("country", "").upper()))
    if errors == len(src["terms"]):
        raise RuntimeError("every Jooble request failed (check the key, or whether it works on this country's site)")
    return f"https://{host}/api/", out


# Aggregators that copy adverts and hide them behind a sign-up wall (beBee showed a "targetjobs" internship this way).
WALLED = re.compile(r"bebee\.|jooble\.|talent\.com|jobrapido\.|jora\.com|careerjet\.|learn4good\.|jobilize\.|recruit\.net|jobsora\.|"
                    r"whatjobs\.|adzuna\.|jobleads\.|joblift\.|trabajo\.org|simplyhired\.|ziprecruiter\.|jobtome\.|jobisjob\.|neuvoo\.|"
                    r"getwork\.|jobcase\.|monster\.|tarta\.ai|lensa\.|grabjobs\.|jobgether\.|hiringcafe\.|bandana\.", re.I)
TRUSTED = re.compile(r"linkedin\.com|indeed\.|glassdoor\.|reed\.co\.uk|totaljobs\.|guardian|jobs\.ac\.uk|greenhouse\.io|lever\.co|ashbyhq\.|"
                     r"workable\.|myworkdayjobs\.|smartrecruiters\.|icims\.|successfactors|taleo\.|teamtailor\.|recruitee\.|bamboohr\.|"
                     r"pinpointhq\.|careers\.|jobs\.", re.I)


def jsearch_pick(j):
    """The best link for a Google for Jobs result and how good it is: 0 the employer's own page, 1 a trusted board,
    2 another open site. A result that only sits on sign-up-walled aggregators (JobLeads, Jobrapido, BeBee) gets no link:
    those copies are often out of date, and a search page is no substitute for the advert, so it is left out. The
    employer's own careers site, scraped as a source of its own, is where such jobs should come from."""
    opts = [o for o in (j.get("apply_options") or []) if isinstance(o, dict) and o.get("apply_link")]
    main = j.get("job_apply_link") or ""
    if main and j.get("job_apply_is_direct") and not WALLED.search(main):
        return main, 0
    for o in opts:
        if o.get("is_direct") and not WALLED.search(o["apply_link"]):
            return o["apply_link"], 0
    for link in [main] + [o["apply_link"] for o in opts]:
        if link and TRUSTED.search(link) and not WALLED.search(link):
            return link, 1
    for link in [main] + [o["apply_link"] for o in opts]:
        if link and not WALLED.search(link):
            return link, 2
    return "", 3


def jsearch_link(j):
    return jsearch_pick(j)[0]


_WORD_RX = re.compile(r"[a-z]{4,}")
_TITLE_FLUFF = {"with", "your", "build", "drive", "join", "role", "roles", "team", "london", "remote", "hybrid", "full", "time"}


def _same_job(a, b):
    """Aggregators copy one advert several times under reworded titles ("Data Visualisation Journalist", "Data Viz
    Journalist: Build Interactive Stories"). Same employer and mostly the same advert text, or nearly the same title words."""
    if a["emp"] != b["emp"] or not a["emp"]:
        return False
    if a["words"] and b["words"] and len(a["words"] & b["words"]) / len(a["words"] | b["words"]) >= 0.45:
        return True
    return bool(a["tw"] and b["tw"]) and len(a["tw"] & b["tw"]) / len(a["tw"] | b["tw"]) >= 0.6


def fetch_jsearch(src):
    """JSearch on RapidAPI (Google for Jobs results). The free plan allows about 200 requests a month."""
    key = os.getenv("RAPIDAPI_KEY")
    if not key:
        raise NotConfigured("needs a free key: subscribe to JSearch's free plan on RapidAPI, then add the RAPIDAPI_KEY secret (see README)")
    host = "jsearch.p.rapidapi.com"
    per = {"year": "a year", "month": "a month", "week": "a week", "day": "a day", "hour": "an hour"}
    out, errors, first_error = [], 0, ""
    kept_meta, walled, merged = [], 0, 0          # one entry per kept listing, for merging aggregator copies
    searched = []                                  # rows each search returned, for the source health note
    # several sets of searches, one set a day in turn: more coverage for the same monthly quota
    if src.get("query_sets"):
        queries = src["query_sets"][NOW.toordinal() % len(src["query_sets"])]
    else:
        queries = src.get("queries_alt") if src.get("queries_alt") and NOW.toordinal() % 2 else src["queries"]
    for q in queries:
        q = q if isinstance(q, dict) else {"q": q}
        params = {"query": q["q"], "num_pages": int(q.get("pages", 1)), "date_posted": q.get("date_posted", src.get("date_posted", "week")),
                  "country": q.get("country", src.get("country", "gb"))}
        if q.get("remote"):
            params["work_from_home"] = "true"
        if q.get("types"):
            params["employment_types"] = q["types"]
        try:
            # JSearch v5: GET /search-v2 (the old /search endpoint no longer answers)
            r = polite_get(f"https://{host}/search-v2", params=params, headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": host})
            payload = r.json()
            data = payload.get("data") or []
            rows = data.get("jobs", []) if isinstance(data, dict) else data
            said = ""
            if not rows:     # an empty answer can be a refusal sent with HTTP 200: keep what the API said
                err = payload.get("error")
                said = payload.get("message") or (err.get("message") if isinstance(err, dict) else err) or \
                    ("" if payload.get("status") in (None, "OK") else payload.get("status"))
            searched.append(f'"{q["q"]}" {len(rows)}' + (f" ({one_line(scrub(said), 90)})" if said else ""))
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            errors += 1
            resp = getattr(e, "response", None)
            first_error = first_error or (f"HTTP {resp.status_code}: {one_line(resp.text, 120)}" if resp is not None else str(e)[:160])
            continue
        for j in rows:
            if not isinstance(j, dict):
                continue
            cc = (j.get("job_country") or src.get("country", "")).upper()
            cur = j.get("job_salary_currency") or {"GB": "GBP", "NL": "EUR", "IE": "EUR", "DE": "EUR", "US": "USD"}.get(cc, "")
            lo, hi = j.get("job_min_salary"), j.get("job_max_salary")
            sal = money(cur, lo, hi, per.get((j.get("job_salary_period") or "").lower(), "")) if lo and cur else (j.get("job_salary_string") or "")
            loc = j.get("job_location") or ", ".join(x for x in (j.get("job_city"), j.get("job_state"), j.get("job_country")) if x)
            if j.get("job_is_remote"):
                loc += " (Remote)"
            link, quality = jsearch_pick(j)
            if not link:
                walled += 1       # only on sign-up-walled aggregators: no official or open page to send anyone to
                continue
            meta = {"emp": re.sub(r"[^a-z]", "", (j.get("employer_name") or "").lower()), "quality": quality,
                    "words": set(_WORD_RX.findall((j.get("job_description") or "").lower())[:150]),
                    "tw": set(_WORD_RX.findall((j.get("job_title") or "").lower())) - _TITLE_FLUFF,
                    "title_len": len(j.get("job_title") or "")}
            twin = next((k for k, m in enumerate(kept_meta) if _same_job(m, meta)), None)
            if twin is not None:
                merged += 1
                old = kept_meta[twin]
                if (quality, meta["title_len"]) >= (old["quality"], old["title_len"]):
                    continue      # the copy already kept has as good a link and a plainer title
            pt = q.get("types") == "PARTTIME" or (j.get("job_employment_type") or "").upper() == "PARTTIME"
            team = j.get("job_publisher", "")
            item = new_item(src, j.get("job_title"), link, org=j.get("employer_name", ""),
                            location=loc, text=j.get("job_description", ""), posted=j.get("job_posted_at_datetime_utc") or j.get("job_posted_at_timestamp"),
                            salary=sal, team=team, default_country=cc)
            if pt:
                item["part_time_hint"] = True
            if twin is not None:
                out[twin], kept_meta[twin] = item, meta
            else:
                out.append(item)
                kept_meta.append(meta)
    if errors == len(queries):
        raise RuntimeError(f"every JSearch request failed ({first_error})")
    notes = [f"searches today (rows found): {', '.join(searched)}"] if searched else []
    if walled:
        notes.append(f"{walled} left out: only on sign-up-walled aggregators, with no link to the employer's own page")
    if merged:
        notes.append(f"{merged} duplicate copies merged")
    if notes:
        src["_diag"] = "; ".join(notes)
    return f"https://{host}/search", out


FANTASTIC_STATE = DATA / "fantastic_state.json"     # when each Fantastic.jobs search last asked for every open job


def fetch_fantastic(src):
    """Fantastic.jobs: jobs read straight from employers' own career sites (Greenhouse, Workday, Lever, Ashby, iCIMS,
    SmartRecruiters and about 50 more applicant tracking systems, polled hourly). Each job's url is the advert on the
    employer's own site. Plans count requests and jobs returned (the free trial: 50 requests and 500 jobs a week), so
    the searches are few and capped: the first run looks back first_time_frame (7 days), later runs ask only for jobs
    indexed since (time_frame, 24 hours), and carry_days keeps earlier finds listed."""
    key = os.getenv("FANTASTIC_JOBS_API_KEY")
    if not key:
        raise NotConfigured("needs a key: add the FANTASTIC_JOBS_API_KEY secret (see README)")
    first = not (DETAILS / f"{src['key']}.json").exists()
    window = src.get("first_time_frame", "7d") if first else src.get("time_frame", "24h")
    per = {"YEAR": "a year", "MONTH": "a month", "WEEK": "a week", "DAY": "a day", "HOUR": "an hour"}
    out, found, errors, first_error, budget = [], [], 0, "", int(src.get("max_jobs", 200))
    try:
        state = json.loads(FANTASTIC_STATE.read_text())
    except (OSError, ValueError):
        state = {}
    backfilled = dict(state.get("backfilled") or {})
    for q in src["searches"]:
        label = q.get("label") or q.get("title", "")[:40]
        # rare roles stay open for weeks, longer than the daily window: a search with "backfill" asks, once a week,
        # for every job still open that was posted in the past six months
        every = float(q.get("backfill_every_days", 7))
        stale = (NOW - dt.timedelta(days=every)).isoformat(timespec="seconds").replace("+00:00", "Z")
        refill = bool(q.get("backfill")) and backfilled.get(label, "") < stale
        if q.get("backfill_only") and not refill:
            continue                    # a weekly-only search (wider regions): no daily request between its backfills
        frame = q["backfill"] if refill else window
        limit = min(int(q.get("backfill_limit" if refill else "first_limit" if first else "limit", q.get("limit", 25))), budget)
        if limit <= 0:
            break
        params = {"time_frame": frame, "limit": limit, "location": q.get("location", src.get("location", '"United Kingdom"')),
                  "description_format": "text"}
        for name in ("title", "description", "ai_employment_type", "ai_work_arrangement", "ai_experience_level", "exclude_source"):
            if q.get(name):
                params[name] = q[name]
        try:
            r = polite_get("https://data.fantastic.jobs/v1/active-ats", params=params, headers={"Authorization": f"Bearer {key}"})
            rows = r.json()
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            errors += 1
            resp = getattr(e, "response", None)
            first_error = first_error or scrub(f"HTTP {resp.status_code}: {one_line(resp.text, 120)}" if resp is not None else str(e)[:160])
            continue
        rows = rows if isinstance(rows, list) else (rows.get("jobs") or rows.get("data") or []) if isinstance(rows, dict) else []
        budget -= len(rows)
        if refill:
            backfilled[label] = NOW_ISO
        found.append(f"{label} {len(rows)}" + (f" (every open job posted in the past {frame})" if refill else ""))
        for j in rows:
            url = (j.get("url") or "").strip() if isinstance(j, dict) else ""
            if not url.startswith("http") or WALLED.search(url):
                continue
            places = j.get("locations_derived") or []
            loc = places[0] if places else ""
            remote = j.get("location_type") == "TELECOMMUTE" or (j.get("ai_work_arrangement") or "").startswith("Remote")
            if remote and "remote" not in loc.lower():
                loc = f"{loc} (Remote)".strip()
            cur, lo, hi = j.get("ai_salary_currency") or "", j.get("ai_salary_min_value"), j.get("ai_salary_max_value")
            lo = lo or j.get("ai_salary_value")
            sal = money(cur, lo, hi, per.get((j.get("ai_salary_unit_text") or "").upper(), "")) if lo and cur else ""
            it = new_item(src, j.get("title"), url, org=j.get("organization") or "", location=loc, text=j.get("description_text") or "",
                          posted=j.get("date_posted") or j.get("date_created"), salary=sal,
                          default_country="GB" if "United Kingdom" in (j.get("countries_derived") or []) else "")
            if j.get("date_valid_through"):
                it["deadline"] = str(j["date_valid_through"])[:10]
            if "PART_TIME" in (j.get("ai_employment_type") or []):
                it["part_time_hint"] = True
            it["checked_open_at"] = NOW_ISO          # the API lists only jobs still open on the employer's site
            out.append(it)
    state["backfilled"] = backfilled
    try:
        FANTASTIC_STATE.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
    except OSError:
        pass
    if errors and not found:
        raise RuntimeError(f"every Fantastic.jobs request failed ({first_error})")
    src["_diag"] = (f"{'first run, past ' + window if first else 'new in the past ' + window}: " + ", ".join(found)
                    + (f"; {errors} searches failed ({first_error})" if errors else ""))
    return "https://data.fantastic.jobs/v1/active-ats", out


def fetch_workable_search(src):
    """Workable's own cross-employer search (jobs.workable.com): every employer that hires through Workable, searched by
    keyword and place. Each result links to that employer's Workable posting, where you apply. The search is rate limited
    from shared servers, so it pauses between requests, stops at the first refusal, and carry_days keeps earlier finds."""
    out, found, errors, first_error, seen = [], [], 0, "", set()
    for q in src["queries"]:
        params, token, n = {"query": q, "location": src.get("location", "United Kingdom")}, None, 0
        for _page in range(int(src.get("pages", 2))):
            if token:
                params["pageToken"] = token
            try:
                r = polite_get("https://jobs.workable.com/api/v1/jobs", params=params)
                d = r.json()
            except requests.exceptions.ProxyError:
                raise
            except Exception as e:
                errors += 1
                resp = getattr(e, "response", None)
                first_error = first_error or (f"HTTP {resp.status_code}" if resp is not None else str(e)[:120])
                break
            for j in d.get("jobs") or []:
                url = (j.get("url") or "").strip()
                if not url.startswith("http") or url in seen or j.get("state", "published") != "published":
                    continue
                seen.add(url)
                n += 1
                comp = j.get("company")
                org = (comp.get("title") or comp.get("name") or "") if isinstance(comp, dict) else (comp or "")
                places = j.get("locations") or []
                loc = places[0] if places and isinstance(places[0], str) else ""
                if not loc and isinstance(j.get("location"), dict):
                    l = j["location"]
                    loc = ", ".join(x for x in (l.get("city"), l.get("region"), l.get("countryName") or l.get("country")) if x)
                if (j.get("workplace") or "").lower() == "remote" and "remote" not in loc.lower():
                    loc = f"{loc} (Remote)".strip()
                text = text_of(" ".join(str(j.get(k) or "") for k in ("description", "requirementsSection", "benefitsSection")))
                it = new_item(src, j.get("title"), url, org=org, location=loc, text=text, posted=j.get("created") or j.get("updated"),
                              team=j.get("department") or "", default_country="GB")
                if "part" in (j.get("employmentType") or "").lower():
                    it["part_time_hint"] = True
                out.append(it)
            token = d.get("nextPageToken")
            if not token:
                break
        found.append(f"{q} {n}")
        if errors:                       # refused: stop asking for now; what was found earlier is kept (carry_days)
            break
    if errors and not out:
        raise RuntimeError(f"Workable's search refused every request ({first_error}); earlier listings are kept")
    src["_diag"] = "searches (jobs found): " + ", ".join(found) + (f"; stopped after a refusal ({first_error})" if errors else "")
    return "https://jobs.workable.com/", out


def fetch_sitemap(src):
    """A careers site's sitemap of live vacancies (News UK's live-jobs.xml): every open job's address, then the advert
    page for each one whose title (read from its address) could fit, for the full text, department, place and closing date."""
    url = src["url"]
    if not robots_ok(url):
        raise RuntimeError("robots.txt disallows this page")
    locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", polite_get(url).text)
    rx = re.compile(src.get("link_regex", "."))
    out, budget = [], src.get("detail_limit", 60)
    for loc in locs:
        if not rx.search(loc):
            continue
        if src.get("rewrite_host"):          # the sitemap names the ATS host; the careers site serves the same paths
            loc = urlunparse(urlparse(loc)._replace(netloc=src["rewrite_host"]))
        slug = urlparse(loc).path.rstrip("/").split("/")[-1].removesuffix(".html")
        guess = re.sub(r"-+", " ", slug).strip().capitalize()
        if budget <= 0 or not worth_reading(guess) or not robots_ok(loc):
            continue
        budget -= 1
        try:
            raw = polite_get(loc).text
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            continue
        soup = BeautifulSoup(raw, "html.parser")
        h = soup.find("h1")
        title = one_line(h.get_text(" ") if h else guess, 180)
        text = text_of(raw)
        org = src.get("org", "")
        if src.get("org_rx"):
            m = re.search(src["org_rx"], text)
            org = one_line(m.group(1), 80) if m else org
        where = ""
        if src.get("location_rx"):
            m = re.search(src["location_rx"], text)
            where = one_line(m.group(1), 80) if m else ""
        it = new_item(src, title, loc, org=org, location=where, text=text[:SET.get("max_detail_chars", 5000)], default_country="GB")
        dl = deadline_in(text)
        if not dl and src.get("deadline_rx"):
            m = re.search(src["deadline_rx"], text)
            dl = deadline_in("closing date " + m.group(1)) if m else ""
        if dl:
            it["deadline"] = dl
        out.append(it)
    if not locs:
        raise RuntimeError("the sitemap listed no vacancies: the address or format may have changed")
    src["_diag"] = f"{len(locs)} live vacancies listed; {len(out)} read"
    return url, out


COUNTRY_NAMES = {"united kingdom": "GB", "united kingdom of great britain and northern ireland": "GB", "ireland": "IE", "netherlands": "NL",
                 "united states of america": "US", "united states": "US", "germany": "DE", "france": "FR", "belgium": "BE", "switzerland": "CH"}


def fetch_reliefweb(src):
    """ReliefWeb's job feeds (UN OCHA), one search at a time. Each item states its country, organisation and closing date;
    the country decides where the job is, so field posts abroad drop out at the reach check and UK ones stay."""
    out, seen, found, failed = [], set(), [], []
    for term in src.get("searches") or [""]:
        url = src["url"] + (f"?search={quote(term)}" if term else "")
        if not robots_ok(url):
            failed.append(f"{term}: robots.txt")
            continue
        try:
            xml = polite_get(url).text
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            resp = getattr(e, "response", None)
            failed.append(f"{term}: " + (f"HTTP {resp.status_code}" if resp is not None else str(e)[:60]))
            continue
        found.append(f"{term} {xml.count('<item')}")
        for item in re.findall(r"<item>(.*?)</item>", xml, re.S):
            link = (re.search(r"<link>\s*([^<\s]+)", item) or [None, ""])[1]
            title = html.unescape((re.search(r"<title>(.*?)</title>", item, re.S) or [None, ""])[1]).strip()
            if not link or link in seen or not title:
                continue
            seen.add(link)
            desc = text_of(html.unescape((re.search(r"<description>(.*?)</description>", item, re.S) or [None, ""])[1]))
            line = lambda label: (re.search(label + r":\s*([^\n]+)", desc) or [None, ""])[1].strip()     # one field per line
            country, org = line("Country"), line("Organi[sz]ation")
            where = line("Location")[:120] or country
            cc = COUNTRY_NAMES.get(country.lower().split(",")[0].strip(), "")
            it = new_item(src, title, link, org=org, location=where, text=desc[:SET.get("max_detail_chars", 5000)],
                          posted=(re.search(r"<pubDate>(.*?)</pubDate>", item) or [None, ""])[1], default_country=cc)
            if not cc and country:
                it["location"] = f"{where} ({country})" if country not in where else where
            dl = deadline_in("closing date " + ((re.search(r"Closing date:\s*(\d{1,2} \w+ \d{4})", desc) or [None, ""])[1]))
            if dl:
                it["deadline"] = dl
            out.append(it)
    if not out:
        raise RuntimeError("no listings in any ReliefWeb feed (" + "; ".join(failed[:4] or found[:4] or ["no searches"]) + ")")
    src["_diag"] = "items per search: " + ", ".join(found) + (f"; failed: {', '.join(failed[:4])}" if failed else "")
    return src["url"], out


# ======================================================================== more official APIs (December 2026)
def fetch_wp_job_manager(src):
    """A WordPress site running WP Job Manager (Media Contacts, a media recruitment agency): its REST API lists every
    open vacancy with place, salary and the full advert. Listings stay up while a role is open, so the source is an
    index: a vacancy missing from a good read has been filled. The client is unnamed in agency adverts, so the agency is
    shown as the advertiser and its advert is the official page."""
    base = src["base"].rstrip("/")
    api = f"{base}/wp-json/wp/v2/job-listings"
    if not robots_ok(api):
        raise RuntimeError("robots.txt disallows the job listings")
    out, page, pages = [], 1, 1
    keep = re.compile(src["title_must"], re.I) if src.get("title_must") else None
    oldest = (NOW - dt.timedelta(days=int(src.get("max_age_days", 3650)))).strftime("%Y-%m-%d")
    while page <= min(pages, int(src.get("max_pages", 5))):
        r = polite_get(api, params={"per_page": 100, "page": page})
        pages = int(r.headers.get("X-WP-TotalPages") or 1)
        for j in r.json():
            meta = j.get("meta") or {}
            title = html.unescape((j.get("title") or {}).get("rendered") or "")
            if str(meta.get("_filled") or "0").lower() not in ("0", "", "false") or (keep and not keep.search(title)) \
                    or (j.get("date_gmt") or "9")[:10] < oldest:
                continue
            where = (meta.get("_job_location") or "").strip()
            if str(meta.get("_remote_position") or "0") in ("1", "True", "true"):
                where = f"{where} (Remote)".strip()
            company = (meta.get("_company_name") or "").strip()
            org = src.get("org", "") if not company or company.lower().startswith(src.get("agency", "\0").lower()) else company
            posted = (j.get("date_gmt") or "") + "Z" if j.get("date_gmt") else ""
            out.append(new_item(src, title, j.get("link") or "", org=org,
                                location=where, text=text_of((j.get("content") or {}).get("rendered") or ""), posted=posted,
                                salary=html.unescape(meta.get("_job_salary_display") or ""), default_country=src.get("country", "")))
        page += 1
    src["_diag"] = f"{len(out)} open vacancies listed"
    return api, out


def fetch_nhs_jobs(src):
    """NHS Jobs' public search API (XML), where NHS employers in England and Wales advertise: one search per keyword,
    the first pages of each. The API gives employer, place, salary and closing date; the full advert (which says whether
    the employer can sponsor a visa) is read for titles that could fit."""
    out, seen = [], set()
    for q in src["searches"]:
        for page in range(1, int(src.get("max_pages", 2)) + 1):
            raw = polite_get("https://www.jobs.nhs.uk/api/v1/search_xml", params={"keyword": q, "page": page}).text
            root = ET.fromstring(raw.encode("utf-8", "ignore"))
            rows = root.findall(".//vacancyDetails")
            for v in rows:
                g = lambda tag: html.unescape(v.findtext(tag) or "").strip()      # titles arrive double-escaped ("&amp;amp;")
                vid = g("reference") or g("id")
                if not vid or vid in seen:
                    continue
                seen.add(vid)
                url = re.sub(r"^https?://beta\.jobs\.nhs\.uk", "https://www.jobs.nhs.uk", g("url"))
                where = "; ".join(t for t in ((x.text or "").strip() for x in v.findall(".//location")) if t)
                it = new_item(src, g("title"), url, org=g("employer"), location=where, text=g("description"),
                              posted=g("postDate"), salary=re.sub(r"(\d)\.00\b", r"\1", g("salary")), default_country="GB")
                if g("closeDate"):
                    it["deadline"] = g("closeDate")[:10]
                if re.search(r"part[- ]time", f"{g('type')} {g('description')}", re.I):
                    it["part_time_hint"] = True
                out.append(it)
            pages = int((root.findtext(".//totalPages") or "0").strip() or 0)
            if not rows or (pages and page >= pages):
                break
    budget = int(src.get("detail_limit", 25))
    for it in out:
        if budget <= 0:
            break
        if not worth_reading(it["title"]):
            continue
        budget -= 1
        try:
            it["text"] = text_of(polite_get(it["url"]).text)[: SET.get("max_detail_chars", 5000)]
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            continue
    return "https://www.jobs.nhs.uk/api/v1/search_xml", out


def fetch_amazon_jobs(src):
    """Amazon's own job search (amazon.jobs/en/search.json): UK roles in security intelligence, investigations, trust and
    safety, research and data analysis, each with the full advert and qualifications."""
    out, seen = [], set()
    for q in src["searches"]:
        r = polite_get("https://www.amazon.jobs/en/search.json", params={"base_query": q, "loc_query": src.get("loc_query", "United Kingdom"),
                       "country": src.get("country_code", "GBR"), "result_limit": int(src.get("limit", 50)), "offset": 0, "sort": "recent"})
        for j in r.json().get("jobs", []):
            jid = str(j.get("id_icims") or j.get("id") or "")
            if not jid or jid in seen or not j.get("job_path"):
                continue
            seen.add(jid)
            posted = ""
            m = re.match(r"([A-Za-z]+)\s+(\d{1,2}),\s*(\d{4})", j.get("posted_date") or "")
            if m:
                try:
                    posted = dt.datetime.strptime(" ".join(m.groups()), "%B %d %Y").strftime("%Y-%m-%d")
                except ValueError:
                    pass
            parts = [(label, text_of(j.get(key) or "")) for label, key in (("", "description"), ("Basic qualifications", "basic_qualifications"),
                                                                         ("Preferred qualifications", "preferred_qualifications"))]
            text = "\n".join(f"{label}: {t}" if label else t for label, t in parts if t)
            it = new_item(src, j.get("title"), "https://www.amazon.jobs" + j["job_path"], org=src.get("org", "Amazon"),
                          location=j.get("normalized_location") or j.get("location") or "", text=text, posted=posted,
                          team=j.get("company_name") or "", default_country="GB" if j.get("country_code") == "GBR" else "")
            if (j.get("job_schedule_type") or "").lower().startswith("part"):
                it["part_time_hint"] = True
            out.append(it)
    return "https://www.amazon.jobs/en/search.json", out


GOOGLE_CAREERS = "https://www.google.com/about/careers/applications/jobs/results/"


def google_jobs(raw):
    """The job list Google's careers page carries in its 'ds:1' data block: [id, title, apply link, responsibilities,
    qualifications, ..., locations, about the job, ..., created [seconds, nanos], ...]."""
    m = re.search(r"AF_initDataCallback\(\{key: 'ds:1'.*?data:(.*?), sideChannel: \{\}\}\);", raw, re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return []
    jobs = []
    for j in (data[0] or []) if data and isinstance(data[0], list) else []:
        if not isinstance(j, list) or len(j) < 13 or not j[0] or not j[1]:
            continue
        locs = [x for x in (j[9] or []) if isinstance(x, list) and x]
        uk = [x[0] for x in locs if len(x) > 5 and x[5] == "GB"]
        block = lambda i: j[i][1] if isinstance(j[i], list) and len(j[i]) > 1 and j[i][1] else ""
        created = j[12][0] if isinstance(j[12], list) and j[12] else ""
        jobs.append({"id": str(j[0]), "title": j[1], "where": "; ".join((uk or [x[0] for x in locs])[:3]), "uk": bool(uk),
                     "text": "\n".join(text_of(block(i)) for i in (10, 3, 4) if block(i)), "created": created})
    return jobs


def fetch_google_careers(src):
    """Google's careers search: the first page of results for each query (robots.txt asks crawlers not to page further),
    read from the data the page itself carries. Each job links to its advert on google.com/about/careers."""
    out, seen = [], set()
    for q in src["searches"]:
        params = {"q": q, "location": src.get("location", "United Kingdom")}
        if not robots_ok(f"{GOOGLE_CAREERS}?{urlencode(params)}"):
            raise RuntimeError("robots.txt disallows Google's careers search")
        for j in google_jobs(polite_get(GOOGLE_CAREERS, params=params).text):
            if j["id"] in seen:
                continue
            seen.add(j["id"])
            slug = re.sub(r"[^a-z0-9]+", "-", j["title"].lower()).strip("-")
            out.append(new_item(src, j["title"], f"{GOOGLE_CAREERS}{j['id']}-{slug}", org="Google", location=j["where"], text=j["text"],
                                posted=j["created"], default_country="GB" if j["uk"] else ""))
    return GOOGLE_CAREERS, out


def fetch_tiktok_careers(src):
    """TikTok's careers search API (lifeattiktok.com), London roles: trust and safety, risk and threat intelligence,
    policy, research and data, including internships and graduate schemes."""
    api = "https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts"
    hdrs = {"website-path": "tiktok", "Origin": "https://lifeattiktok.com", "Referer": "https://lifeattiktok.com/"}
    out, seen = [], set()
    for q in src["searches"]:
        body = {"recruitment_id_list": [], "job_category_id_list": [], "subject_id_list": [],
                "location_code_list": src.get("location_codes", ["CT_93"]), "keyword": q, "limit": int(src.get("limit", 50)), "offset": 0}
        for j in ((polite_post(api, json=body, headers=hdrs).json().get("data") or {}).get("job_post_list") or []):
            jid = str(j.get("id") or "")
            if not jid or jid in seen:
                continue
            seen.add(jid)
            city = j.get("city_info") or {}
            country = ((city.get("parent") or {}).get("parent") or {}).get("en_name") or ""
            where = ", ".join(x for x in (city.get("en_name") or "", country) if x)
            text = "\n".join(x for x in (j.get("description") or "", "Requirements:\n" + j["requirement"] if j.get("requirement") else "") if x)
            it = new_item(src, j.get("title"), f"https://lifeattiktok.com/search/{jid}", org="TikTok", location=where, text=text,
                          team=(j.get("job_category") or {}).get("en_name") or "", default_country="GB" if country == "United Kingdom" else "")
            if "intern" in ((j.get("recruit_type") or {}).get("en_name") or "").lower():
                it["category_hint"] = "internship"
            out.append(it)
    return api, out


UN_STATIONS = {"NEW YORK": ("US", "United States"), "GENEVA": ("CH", "Switzerland"), "VIENNA": ("AT", "Austria"), "NAIROBI": ("KE", "Kenya"),
               "BANGKOK": ("TH", "Thailand"), "ADDIS ABABA": ("ET", "Ethiopia"), "SANTIAGO": ("CL", "Chile"), "BEIRUT": ("LB", "Lebanon"),
               "THE HAGUE": ("NL", "Netherlands"), "BONN": ("DE", "Germany"), "LONDON": ("GB", "United Kingdom"), "BRUSSELS": ("BE", "Belgium"),
               "ROME": ("IT", "Italy"), "PARIS": ("FR", "France"), "COPENHAGEN": ("DK", "Denmark"), "MADRID": ("ES", "Spain"),
               "VALENCIA": ("ES", "Spain"), "BRINDISI": ("IT", "Italy"), "TURIN": ("IT", "Italy"), "ARUSHA": ("TZ", "Tanzania"),
               "ENTEBBE": ("UG", "Uganda"), "AMMAN": ("JO", "Jordan"), "BAGHDAD": ("IQ", "Iraq"), "KABUL": ("AF", "Afghanistan"),
               "JERUSALEM": ("", "Jerusalem"), "MEXICO CITY": ("MX", "Mexico"), "PANAMA CITY": ("PA", "Panama"), "DAKAR": ("SN", "Senegal")}


def fetch_un_careers(src):
    """The UN Secretariat's careers API (careers.un.org): one search per keyword, newest first. Duty stations are
    mostly outside the UK, so these are international long shots; internships and public information roles fit best."""
    api = "https://careers.un.org/api/public/opening/jo/list/filteredV2/en"
    out, seen = [], set()
    for q in src["searches"]:
        body = {"filterConfig": {"keyword": q}, "pagination": {"page": 0, "itemPerPage": int(src.get("limit", 50)), "sortBy": "startDate", "sortDirection": -1}}
        for j in ((polite_post(api, json=body).json().get("data") or {}).get("list") or []):
            jid = str(j.get("jobId") or "")
            if not jid or jid in seen:
                continue
            seen.add(jid)
            station = next((d.get("description", "").strip() for d in j.get("dutyStation") or [] if d.get("description")), "")
            cc, country = UN_STATIONS.get(station.upper(), ("", ""))
            where = ", ".join([station.title()] + ([country] if country and country.lower() != station.lower() else [])) if station else ""
            dept = (j.get("dept") or {}).get("name") or ""
            it = new_item(src, j.get("postingTitle") or j.get("jobTitle"), f"https://careers.un.org/jobSearchDescription/{jid}?language=en",
                          org=f"United Nations ({dept})" if dept else "United Nations", location=where, text=text_of(j.get("jobDescription") or ""),
                          posted=j.get("startDate") or "", default_country=cc)
            if j.get("endDate"):
                it["deadline"] = str(j["endDate"])[:10]
            out.append(it)
    return api, out


def fetch_creativeaccess(src):
    """Creative Access's opportunities board: paid internships, traineeships and entry-level roles across UK media. Each
    page carries its listings as JSON (Next.js), read here without a browser."""
    out, seen = [], set()
    for url in [src["url"]] + src.get("more_urls", []):
        if not robots_ok(url):
            continue
        try:
            page = polite_get(url).text
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            if url == src["url"]:
                raise
            continue
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
        if not m:
            continue
        jobs = ((((json.loads(m.group(1)).get("props") or {}).get("pageProps") or {}).get("data") or {}).get("jobs") or {}).get("pages") or []
        for j in jobs:
            link = j.get("absoluteUrl") or urljoin(url, (j.get("url") or {}).get("path", "") if isinstance(j.get("url"), dict) else str(j.get("url") or ""))
            if not j.get("title") or not link or link in seen:
                continue
            seen.add(link)
            addr = j.get("address")
            where = ", ".join(str(addr.get(k)) for k in ("locality", "administrativeArea") if isinstance(addr, dict) and addr.get(k)) if isinstance(addr, dict) else str(addr or "")
            sal = j.get("salaryRange") or ""
            it = new_item(src, j["title"], link, org=j.get("organization") or "", location=where or "United Kingdom",
                          text=" ".join(str(x) for x in (j.get("occupationalField"), sal, j.get("duration")) if x),
                          posted=j.get("published") or "", salary=sal if isinstance(sal, str) else "", default_country="GB")
            exp = str(j.get("expiration") or "")
            if re.match(r"\d{4}-\d{2}-\d{2}", exp):
                it["deadline"] = exp[:10]
            out.append(it)
    if not out:
        raise RuntimeError("no listings found in the page data: the layout may have changed")
    return src["url"], out


# ------------------------------------------------------------------------ more job-board platforms (December 2026)
class NotABoard(Exception):
    """The address answered, but not with a job board (a redirect to a sales page, an empty template...)."""


def fetch_workable(src):
    """Workable careers pages. The API the careers page itself uses (v3) lists every published job, with the full advert from
    v2 for titles worth reading; the older widget feed (v1) is the fallback."""
    slug, out = src["slug"], []
    base = f"https://apply.workable.com/api/v3/accounts/{slug}/jobs"
    try:
        rows, token = [], None
        for _ in range(src.get("pages", 10)):
            body = {"query": "", "location": [], "department": [], "worktype": [], "remote": []}
            if token:
                body["token"] = token
            data = polite_post(base, json=body, tries=2, headers={"Accept": "application/json"}).json()
            if not isinstance(data, dict) or not isinstance(data.get("results"), list):
                raise NotABoard("not a Workable board")
            rows += data["results"]
            token = data.get("nextPage")
            if not token or not data["results"]:
                break
    except (TimeUp, requests.exceptions.ProxyError):
        raise
    except Exception as e:
        if isinstance(e, NotABoard) or getattr(getattr(e, "response", None), "status_code", 0) in (404, 410):
            return fetch_workable_widget(src)
        raise
    budget = src.get("detail_limit", 40)
    for j in rows:
        if j.get("isInternal") or (j.get("state") and j.get("state") != "published"):
            continue
        sc = j.get("shortcode") or ""
        locs = [l for l in (j.get("locations") or [j.get("location") or {}]) if isinstance(l, dict)]
        where = " / ".join(", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in locs[:3])
        if j.get("remote") or str(j.get("workplace") or "").lower() == "remote":
            where += " (Remote)"
        text = ""
        if sc and budget > 0 and worth_reading(j.get("title") or ""):
            budget -= 1
            try:
                d = polite_get(f"https://apply.workable.com/api/v2/accounts/{slug}/jobs/{sc}", tries=1).json()
                text = text_of(" ".join(d.get(k) or "" for k in ("description", "requirements", "benefits")))
            except (TimeUp, requests.exceptions.ProxyError):
                raise
            except Exception:
                pass
        kind = {"full": "Full-time.", "part": "Part-time.", "contract": "Contract.", "temporary": "Temporary.", "internship": "Internship."}.get(str(j.get("type") or ""), "")
        dept = j.get("department")
        out.append(new_item(src, j.get("title"), f"https://apply.workable.com/{slug}/j/{sc}/", location=where,
                            text=(kind + " " + text).strip(), posted=j.get("published") or j.get("created"),
                            team=", ".join(dept) if isinstance(dept, list) else (dept or "")))
    src["_diag"] = f"listed {len(out)} published jobs"
    return base, out


def fetch_workable_widget(src):
    """Workable's older public widget feed: every job the account shows in its widget."""
    url = f"https://apply.workable.com/api/v1/widget/accounts/{src['slug']}?details=true"
    data = polite_get(url, tries=2).json()
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise NotABoard("not a Workable board")
    src["_board_name"] = data.get("name") or ""
    out = []
    for j in data["jobs"]:
        locs = [l for l in (j.get("locations") or [{"city": j.get("city"), "country": j.get("country")}]) if isinstance(l, dict)]
        where = " / ".join(", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in locs[:3])
        if j.get("telecommuting"):
            where += " (Remote)"
        link = j.get("url") or j.get("application_url") or f"https://apply.workable.com/{src['slug']}/j/{j.get('shortcode', '')}"
        out.append(new_item(src, j.get("title"), link, org=data.get("name") or src.get("org", ""), location=where,
                            text=text_of((j.get("description") or "") + " " + (j.get("requirements") or "")),
                            posted=j.get("published_on") or j.get("created_at"), team=j.get("department") or ""))
    return url, out


def fetch_recruitee(src):
    """Recruitee careers sites (common in the Netherlands): {slug}.recruitee.com/api/offers/."""
    url = f"https://{src['slug']}.recruitee.com/api/offers/"
    data = polite_get(url, tries=2).json()
    if not isinstance(data, dict) or not isinstance(data.get("offers"), list):
        raise NotABoard("not a Recruitee board")
    out = []
    for j in data["offers"]:
        if src.get("rotation") and not rotation.candidate(j.get("title")):
            continue
        where = j.get("location") or ", ".join(x for x in (j.get("city"), j.get("country")) if x)
        if j.get("remote"):
            where += " (Remote)"
        code = (j.get("employment_type_code") or "").replace("_", "").replace("-", "")
        hours = "Part-time." if code.startswith("parttime") else "Full-time." if code.startswith("fulltime") else ""
        if j.get("min_hours") or j.get("max_hours"):
            lo, hi = j.get("min_hours"), j.get("max_hours")
            hours += f" {lo}-{hi} hours per week." if lo and hi and lo != hi else f" {hi or lo} hours per week."
        out.append(new_item(src, j.get("title"), j.get("careers_url") or j.get("careers_apply_url"), org=j.get("company_name") or src.get("org", ""),
                            location=where, text=(hours + " " + text_of((j.get("description") or "") + " " + (j.get("requirements") or ""))).strip(),
                            posted=j.get("published_at") or j.get("created_at"), team=j.get("department") or ""))
    return url, out


def fetch_personio(src):
    """Personio job feeds (common in Germany and Austria): {slug}.jobs.personio.de/xml."""
    last = None
    for dom in ("jobs.personio.de", "jobs.personio.com"):
        url = f"https://{src['slug']}.{dom}/xml?language=en"
        try:
            root = ET.fromstring(polite_get(url, tries=2).content)
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            last = e
            continue
        if root.tag != "workzag-jobs":
            last = NotABoard("not a Personio feed")
            continue
        out = []
        for p in root.findall("position"):
            g = lambda t: (p.findtext(t) or "").strip()
            body = "\n\n".join(f"{(d.findtext('name') or '').strip()}\n{text_of(d.findtext('value') or '')}" for d in p.findall("jobDescriptions/jobDescription"))
            sched = g("schedule").replace("-", " ")
            src["_board_name"] = src.get("_board_name") or g("subcompany")
            out.append(new_item(src, g("name"), f"https://{src['slug']}.{dom}/job/{g('id')}", location=g("office"),
                                text=(f"Schedule: {sched}.\n\n" if sched else "") + body, posted=g("createdAt"), team=g("department")))
        return url, out
    raise last


def fetch_teamtailor(src):
    """Teamtailor careers sites (common in the Nordics and the UK): {slug}.teamtailor.com/jobs.rss."""
    url = f"https://{src['slug']}.teamtailor.com/jobs.rss"
    try:
        root = ET.fromstring(polite_get(url, tries=2).content)
    except ET.ParseError as e:
        raise NotABoard("not a Teamtailor feed") from e
    ch = root.find("channel")
    if ch is None:
        raise NotABoard("not a Teamtailor feed")
    company = re.sub(r"^(jobs|careers|lediga jobb|karriär|jobb) (at|hos|på|i) ", "", (ch.findtext("title") or "").strip(), flags=re.I)
    out = []
    for it in ch.findall("item"):
        places = []
        for e in it.iter():
            if e.tag.split("}")[-1] in ("city", "country") and (e.text or "").strip() and e.text.strip() not in places:
                places.append(e.text.strip())
        remote = any(e.tag.split("}")[-1] in ("remoteStatus", "remote_status") and (e.text or "").lower() in ("fully", "remote", "true")
                     for e in it.iter())
        out.append(new_item(src, it.findtext("title"), it.findtext("link"), org=company if src.get("probe") else "",
                            location=", ".join(places[:3]) + (" (Remote)" if remote else ""),
                            text=text_of(it.findtext("description") or ""), posted=it.findtext("pubDate")))
    return url, out


def fetch_bamboohr(src):
    """BambooHR careers pages (common at charities and NGOs): {slug}.bamboohr.com/careers/list, plus a few full adverts."""
    base = f"https://{src['slug']}.bamboohr.com/careers"
    try:
        rows = polite_get(f"{base}/list", tries=2, headers={"Accept": "application/json"}).json().get("result")
    except ValueError as e:
        raise NotABoard("not a BambooHR board") from e
    if not isinstance(rows, list):
        raise NotABoard("not a BambooHR board")
    out = []
    for k, j in enumerate(rows):
        loc = j.get("atsLocation") or j.get("location") or {}
        where = ", ".join(x for x in (loc.get("city"), loc.get("state"), loc.get("country")) if x) + (" (Remote)" if j.get("isRemote") else "")
        text = ""
        if k < src.get("detail_limit", 8):
            try:
                d = polite_get(f"{base}/{j.get('id')}/detail", tries=1, headers={"Accept": "application/json"}).json()
                text = text_of(((d.get("result") or {}).get("jobOpening") or {}).get("description", ""))
            except requests.exceptions.ProxyError:
                raise
            except Exception:
                pass
        out.append(new_item(src, j.get("jobOpeningName"), f"{base}/{j.get('id')}", location=where, text=text,
                            team=j.get("departmentLabel") or "", posted=j.get("datePosted") or ""))
    return base, out


def fetch_breezy(src):
    """Breezy HR careers pages: {slug}.breezy.hr/json."""
    url = f"https://{src['slug']}.breezy.hr/json"
    try:
        rows = polite_get(url, tries=2).json()
    except ValueError as e:
        raise NotABoard("not a Breezy board") from e
    if not isinstance(rows, list):
        raise NotABoard("not a Breezy board")
    out = []
    for j in rows:
        loc = j.get("location") or {}
        where = loc.get("name") or ", ".join(x for x in (loc.get("city"), ((loc.get("country") or {}).get("name") if isinstance(loc.get("country"), dict) else loc.get("country"))) if x)
        if loc.get("is_remote"):
            where += " (Remote)"
        kind = (j.get("type") or {}).get("name", "") if isinstance(j.get("type"), dict) else ""
        company = (j.get("company") or {}).get("name", "") if isinstance(j.get("company"), dict) else ""
        out.append(new_item(src, j.get("name"), j.get("url"), org=company, location=where, text=(kind + ". " if kind else ""), posted=j.get("published_date"),
                            team=(j.get("department") or "") if isinstance(j.get("department"), str) else ""))
    return url, out


def fetch_pinpoint(src):
    """Pinpoint careers sites (a UK applicant-tracking system used by charities, research groups and publishers):
    {slug}.pinpointhq.com/postings.json."""
    url = f"https://{src['slug']}.pinpointhq.com/postings.json"
    try:
        data = polite_get(url, tries=2).json()
    except ValueError as e:
        raise NotABoard("not a Pinpoint board") from e
    rows = data.get("data") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise NotABoard("not a Pinpoint board")
    out = []
    for j in rows:
        if not isinstance(j, dict):
            continue
        j = dict(j, **(j.get("attributes") or {}))
        loc = j.get("location") or {}
        where = (loc.get("name") or ", ".join(x for x in (loc.get("city"), loc.get("country")) if x)) if isinstance(loc, dict) else str(loc)
        wp = str(j.get("workplace_type_text") or j.get("workplace_type") or "")
        if "remote" in wp.lower():
            where += " (Remote)"
        kind = j.get("employment_type_text") or j.get("employment_type") or ""
        link = j.get("url") or j.get("path") or f"https://{src['slug']}.pinpointhq.com/en/postings/{j.get('id', '')}"
        if link.startswith("/"):
            link = f"https://{src['slug']}.pinpointhq.com{link}"
        dept = j.get("department") or {}
        out.append(new_item(src, j.get("title"), link, location=where,
                            text=(f"{kind}. " if kind else "") + text_of(j.get("description") or j.get("content") or ""),
                            posted=j.get("published_at") or j.get("created_at") or "", team=dept.get("name", "") if isinstance(dept, dict) else str(dept),
                            deadline=(j.get("deadline_at") or "")[:10]))
    return url, out


def fetch_themuse(src):
    """The Muse's public jobs API (no key needed for light use): editorial, communications and data jobs by city,
    including The Washington Post's London hub and POLITICO Europe."""
    url, out, seen, failed, first, bad = "https://www.themuse.com/api/public/jobs", [], set(), 0, "", []
    for q in src.get("searches", []):
        base = [("descending", "true")]
        base += [("category", c) for c in q.get("categories", src.get("categories", []))]
        base += [("location", l) for l in q.get("locations", src.get("locations", []))]
        base += [("company", c) for c in q.get("companies", [])]
        base += [("level", l) for l in q.get("levels", src.get("levels", []))]
        for page in range(1, q.get("pages", src.get("pages", 3)) + 1):
            try:
                # spaces as %20: The Muse reads '+' literally, so 'London,+United+Kingdom' matches nothing and answers 404
                data = polite_get(url + "?" + urlencode([("page", page)] + base, quote_via=quote), tries=2).json()
            except (TimeUp, requests.exceptions.ProxyError):
                raise
            except Exception as e:
                failed += 1
                first = first or scrub(str(e))[:120]
                bad.append(" + ".join(v for k, v in base if k != "descending")[:60])
                break
            for j in data.get("results", []):
                link = (j.get("refs") or {}).get("landing_page")
                if not link or link in seen:
                    continue
                seen.add(link)
                levels = ", ".join(l.get("name", "") for l in j.get("levels") or [])
                where = " / ".join(l.get("name", "") for l in (j.get("locations") or [])[:3])
                out.append(new_item(src, j.get("name"), link, org=(j.get("company") or {}).get("name", ""), location=where,
                                    text=(f"Level: {levels}.\n\n" if levels else "") + text_of(j.get("contents") or ""),
                                    posted=j.get("publication_date"), team=", ".join(c.get("name", "") for c in (j.get("categories") or [])[:2])))
            if page >= int(data.get("page_count") or 0):
                break
    if failed and not out:
        raise RuntimeError(f"every search failed ({first})")
    if failed:
        src["_diag"] = f"{failed} of {len(src.get('searches', []))} searches refused ({first}): " + "; ".join(bad)
    return url, out


def fetch_jobtech(src):
    """Sweden's public employment service (Arbetsförmedlingen) JobSearch API: open, no key."""
    url, out = "https://jobsearch.api.jobtechdev.se/search", []
    for q in src.get("searches", []):
        hits = polite_get(url, params={"q": q, "limit": 100}, headers={"accept": "application/json"}).json().get("hits", [])
        for j in hits:
            w = j.get("workplace_address") or {}
            hours = (j.get("working_hours_type") or {}).get("label") or ""
            out.append(new_item(src, j.get("headline"), j.get("webpage_url") or (j.get("application_details") or {}).get("url"),
                                org=(j.get("employer") or {}).get("name", ""), location=", ".join(x for x in (w.get("municipality"), w.get("country") or "Sverige") if x),
                                text=((("Part-time. " if hours.lower().startswith("deltid") else "") + text_of((j.get("description") or {}).get("text", "")))),
                                posted=j.get("publication_date"), deadline=(j.get("application_deadline") or "")[:10]))
    return url, out



def fetch_oracle_hcm(src):
    """Oracle Recruiting Cloud career sites (the Guardian; UNDP and other UN agencies on 'Quantum'): the public REST API
    the candidate site itself calls. Lists every posting (or one search per keyword) and reads the full advert for
    roles whose title fits the profile."""
    host, site = src["host"], src.get("site", "CX_1")
    api = f"https://{host}/hcmRestApi/resources/latest"
    hdrs = {"Accept": "application/json"}
    rows, seen = [], set()
    for kw in src.get("searches") or [""]:
        offset = 0
        while offset < src.get("max_jobs", 400):
            finder = f"findReqs;siteNumber={site},limit=50,offset={offset},sortBy=POSTING_DATES_DESC"
            if kw:
                finder += ',keyword="' + quote(kw) + '"'
            data = polite_get(f"{api}/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations&finder={finder}",
                              headers=hdrs).json()
            block = (data.get("items") or [{}])[0]
            page = block.get("requisitionList") or []
            rows += [r for r in page if r.get("Id") not in seen]
            seen.update(r.get("Id") for r in page)
            offset += 50
            if len(page) < 50 or offset >= int(block.get("TotalJobsCount") or 0):
                break
    out, budget = [], src.get("detail_limit", 60)
    for r in rows:
        title, rid = r.get("Title") or "", r.get("Id")
        if not title or not rid:
            continue
        where = r.get("PrimaryLocation") or ""
        if "remote" in str(r.get("WorkplaceType") or r.get("WorkplaceTypeCode") or "").lower():
            where += " (Remote)"
        text = text_of(r.get("ShortDescriptionStr") or "")
        if budget > 0 and worth_reading(title):
            budget -= 1
            try:
                d = (polite_get(f'{api}/recruitingCEJobRequisitionDetails?onlyData=true&expand=all&finder=ById;Id="{rid}",siteNumber={site}',
                                headers=hdrs, tries=2).json().get("items") or [{}])[0]
                parts = [d.get(k) or "" for k in ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr",
                                                  "CorporateDescriptionStr", "OrganizationDescriptionStr")]
                text = text_of("\n".join(p for p in parts if p)) or text
                where = d.get("PrimaryLocation") or where
            except requests.exceptions.ProxyError:
                raise
            except Exception:
                pass
        out.append(new_item(src, title, f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{rid}", org=src.get("org", ""),
                            location=where, text=text, posted=r.get("PostedDate") or r.get("ExternalPostedStartDate"),
                            team=r.get("JobFamily") or r.get("Organization") or ""))
    src["_diag"] = f"listed {len(rows)} postings"
    return f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/requisitions", out


def fetch_smartrecruiters(src):
    """SmartRecruiters public postings API (e.g. Reach plc), with each advert's text from its detail endpoint."""
    base = f"https://api.smartrecruiters.com/v1/companies/{src['slug']}/postings"
    rows = {}
    for query in src.get("queries") or [""]:
        params = {"limit": 100, "q": query} if query else {"limit": 100}
        for job in polite_get(base, params=params).json().get("content", []):
            rows.setdefault(job["id"], job)
    out, budget = [], src.get("detail_limit", 150)
    if src.get("probe") and not rows:
        raise NotABoard("no SmartRecruiters postings under this name")
    for j in list(rows.values())[: src.get("max_items", SET.get("max_per_board", 150))]:
        loc = j.get("location") or {}
        where = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("region"), (loc.get("country") or "").upper()) if x)
        if loc.get("remote"):
            where += " (Remote)"
        text, url = "", f"https://jobs.smartrecruiters.com/{src['slug']}/{j.get('id')}"
        if budget <= 0 or not worth_reading(j.get("name") or ""):
            out.append(new_item(src, (j.get("name") or "").strip(), url, org=(j.get("company") or {}).get("name") or src["org"], location=where,
                                posted=j.get("releasedDate"), team=(j.get("department") or {}).get("label", ""),
                                default_country=(loc.get("country") or "").upper()))
            continue
        budget -= 1
        try:
            dj = polite_get(j.get("ref") or f"{base}/{j.get('id')}").json()
            secs = (dj.get("jobAd") or {}).get("sections") or {}
            text = "\n\n".join(t for t in (text_of((secs.get(k) or {}).get("text", "")) for k in
                                            ("jobDescription", "qualifications", "additionalInformation", "companyDescription")) if t)
            url = dj.get("postingUrl") or url
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            pass
        out.append(new_item(src, (j.get("name") or "").strip(), url, org=(j.get("company") or {}).get("name") or src["org"], location=where,
                            text=text, posted=j.get("releasedDate"), team=(j.get("department") or {}).get("label", ""),
                            default_country=(loc.get("country") or "").upper()))
    return base, out


JR_TAG_RX = re.compile(r"^(?:internships?|full[- ]time|part[- ]time|apprenticeships?|freelance(?: gigs?| work| roles?)?|next step jobs?|"
                       r"senior jobs?|starting out|remote(?: working)?|hybrid(?: working)?|graduate schemes?|fellowships?|contract|"
                       r"temporary|fixed[- ]term(?: contract)?|bursar(?:y|ies)|work experience|trainee(?:ships?)?|entry[- ]level|"
                       r"staff jobs?|paid|volunteer(?:ing)?)$", re.I)
JR_PAY_RX = re.compile(r"[£€$]\s?\d|\b\d[\d,.]*\s?k\b|\bp\.?a\.?\b|per (?:annum|year|hour|day|week|month)|\bday rate\b|freelance rate|"
                       r"living wage|bursary|pro[- ]rata|\bsalary\b|stipend|\bhourly\b|\bunpaid\b", re.I)
JR_DATE = r"(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\.?,?\s+\d{4}|[A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4})"
JR_CLOSES_RX = re.compile(r"\b(?:clos(?:es|ing(?: date)?)|deadline)\b\s*:?\s*(?:on\s+)?" + JR_DATE, re.I)
JR_POSTED_RX = re.compile(r"\bposted\b\s*:?\s*(?:on\s+)?" + JR_DATE, re.I)
JR_LABEL_RX = re.compile(r"(?:closes|closing date|deadline|posted|location|where|salary(?: details)?|pay|rate|via)\s*:?", re.I)
JR_LOCSAL_CLASS = re.compile(r"location.?salary", re.I)
JR_LABELS_CLASS = re.compile(r"job.?labels?$|job.?tags?$", re.I)
JR_DESC_CLASS = re.compile(r"^(?:description|excerpt|job.?summary)$", re.I)
JR_SEP_RX = re.compile(r"\s+[-–—|]\s+")


def _jr_place_pay(s):
    """'London. Hybrid (2 days in the office) - £30,000-35,000pa' -> (place, pay): the split is the last ' - ' before the
    pay starts, so ranges such as '£40,000 - £50,000' and places such as 'White City, London - 3 days a week' stay whole."""
    s = re.sub(r"\s+", " ", s or "").strip()
    m = JR_PAY_RX.search(s)
    seps = list(JR_SEP_RX.finditer(s[: m.start()] if m else s))
    if not seps:
        return ("", s) if m else (s, "")
    cut = seps[-1] if m else seps[0]
    return s[: cut.start()].strip(" .,;"), s[cut.end():].strip()


JR_SKIP_RX = re.compile(r"^(?:via\b|posted\b|apply\b|read more|find out more|view (?:job|role|details)|more info|share\b|save\b|"
                        r"show me jobs)", re.I)


def _jr_date(s):
    """'01/01/2027' (UK order), '1.1.27' or '1 January 2027' / 'December 2, 2026' -> 'YYYY-MM-DD', or ''."""
    m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", s or "")
    if m:
        d, mo, y = (int(x) for x in m.groups())
        try:
            return dt.date(y + 2000 if y < 100 else y, mo, d).isoformat()
        except ValueError:
            return ""
    m = re.search(r"\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\.?,?\s+\d{4}|[A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}", s or "")
    d = parse_day(m.group(0)) if m else None
    return d.isoformat() if d else ""


def fetch_journoresources(src):
    """Journo Resources' jobs board: every listing under 'Current Jobs'. Each listing is a heading link reading 'Title,
    Employer' that goes straight to the employer's own advert (or, for adverts Journo Resources hosts, to its page about
    the job, where the employer's link is read), followed by tags (Full-Time, Internship, Part-Time...), location, pay and
    'Closes DD/MM/YYYY'. Any link target is accepted, not only known job sites, so no listing is lost to an unfamiliar
    careers site; 'keep_all' in sources.json keeps every listing whatever its match score."""
    url = src["url"]
    if not robots_ok(url):
        raise RuntimeError("robots.txt disallows this page")
    soup = BeautifulSoup(polite_get(url).text, "html.parser")
    for junk in soup.find_all(["script", "style", "noscript", "nav", "footer"]):
        junk.decompose()
    board = urlparse(url).netloc.lower().removeprefix("www.")
    rx = re.compile(src.get("link_regex") or r"(?!)", re.I)
    heading_rx = re.compile(r"^h[2-6]$")
    start = next((h for h in soup.find_all(re.compile(r"^h[1-6]$"))
                  if re.fullmatch(r"\s*current (?:jobs|vacancies|opportunities|listings)\s*", h.get_text(" "), re.I)), None)

    def listing_link(a):
        href = urljoin(url, a["href"]).split("#")[0]
        p = urlparse(href)
        host = p.netloc.lower().removeprefix("www.")
        label = " ".join(a.get_text(" ").split())
        if p.scheme not in ("http", "https") or not host or NOT_APPLY_HOST_RX.search(host):
            return ""
        if "," not in label or len(label) < 8 or JR_SKIP_RX.match(label):
            return ""
        if (host == board or host.endswith("." + board)) and "/job/" not in p.path:
            return ""                                   # the site's own articles and guides
        in_heading = a.find_parent(heading_rx) is not None or a.find(heading_rx) is not None
        return href if in_heading or rx.search(href) else ""

    links = [(a, listing_link(a)) for a in (start.find_all_next("a", href=True) if start else soup.find_all("a", href=True))]
    links = [(a, h) for a, h in links if h]
    if not links and start:                             # 'Current Jobs' found but the links sit elsewhere: read the whole page
        links = [(a, h) for a, h in ((a, listing_link(a)) for a in soup.find_all("a", href=True)) if h]
    keys = {id(a): canonical(h) for a, h in links}
    stop = {"body", "html", "main", "[document]"}

    def listings_in(el):
        return len({keys[id(x)] for x in el.find_all("a", href=True) if id(x) in keys})

    def card_text(a):
        """The listing's own box: the largest element around the link that holds no other listing, plus, where the page
        lays a listing out as loose siblings (heading, tags, details), the siblings up to the next listing."""
        node = a
        while node.parent is not None and node.parent.name not in stop and listings_in(node.parent) <= 1:
            node = node.parent
        parts = [node]
        if not re.search(r"\bclos(?:es|ing)\b|[£€$]\s?\d", node.get_text(" "), re.I):
            sib, n = node.find_next_sibling(), 0
            while sib is not None and n < 8 and not listings_in(sib) and not heading_rx.match(sib.name or ""):
                parts.append(sib)
                sib, n = sib.find_next_sibling(), n + 1
        def classed(rx_):
            return [el for x in parts for el in [x] + x.find_all(True) if any(rx_.search(c) for c in (el.get("class") or []))]

        # Journo Resources marks its fields: 'locationSalary' holds 'Place - Pay', 'jr-job-labels' the tags, and
        # 'description' a short summary of adverts it hosts. Pages without those classes fall back to reading lines.
        locsal, labels, desc = classed(JR_LOCSAL_CLASS), classed(JR_LABELS_CLASS), classed(JR_DESC_CLASS)
        def lines_of(els):
            out_ = []
            for x in els:
                for ln in x.get_text("\n").split("\n"):
                    ln = re.sub(r"\s+", " ", ln).strip(" •\u2022\t|,")
                    if not ln:
                        continue
                    if out_ and JR_LABEL_RX.fullmatch(out_[-1]):
                        out_[-1] = out_[-1].rstrip(" :") + ": " + ln          # 'Closes' and its date in separate tags
                    else:
                        out_.append(ln)
            return out_
        own = set(lines_of(locsal[:1] + desc))
        return {"lines": [ln for ln in lines_of(parts) if ln not in own],
                "locsal": " ".join(lines_of(locsal[:1])),
                "tags": [t for t in lines_of([li for el in labels for li in el.find_all("li")] or labels) if len(t) <= 40],
                "desc": " ".join(lines_of(desc))}

    out, seen, budget = [], set(), src.get("detail_limit", 40)
    for a, href in links:
        key = canonical(href)
        if key in seen:
            continue
        seen.add(key)
        label = " ".join(a.get_text(" ").split())
        title, org = (x.strip() for x in label.rsplit(",", 1))
        box = card_text(a)
        tags, pay, closes, place, posted = list(dict.fromkeys(box["tags"])), "", "", "", ""
        if box["locsal"]:
            place, pay = _jr_place_pay(box["locsal"])
        for line in box["lines"]:
            if line in (label, title, org) or line in tags or JR_LABEL_RX.fullmatch(line):
                continue
            for rx_, which in ((JR_CLOSES_RX, "closes"), (JR_POSTED_RX, "posted")):
                m = rx_.search(line)
                if m and _jr_date(m.group(1)):
                    if which == "closes":
                        closes = closes or _jr_date(m.group(1))
                    else:
                        posted = posted or _jr_date(m.group(1))
                    line = (line[:m.start()] + " " + line[m.end():]).strip(" ,;|-–")
            if not line or JR_SKIP_RX.match(line):
                continue
            if JR_TAG_RX.match(line):
                if line not in tags:
                    tags.append(line)
                continue
            lab = re.match(r"(location|where|salary(?: details)?|pay|rate)\s*:\s*(.+)", line, re.I)
            if lab:
                if lab.group(1).lower() in ("location", "where"):
                    place = place or lab.group(2)
                else:
                    pay = pay or lab.group(2)
                continue
            if box["locsal"]:
                continue                     # place and pay already come from the marked field
            if not pay and JR_PAY_RX.search(line) and len(line) <= 160:
                place_, pay = _jr_place_pay(line)
                place = place or place_
            elif not place and len(line) <= 80 and not re.search(r"[.!?]$", line):
                place = line
        if any(re.match(r"remote", t, re.I) for t in tags) and "remote" not in place.lower():
            place = (place + " (Remote)").strip()
        listed = "\n".join(x for x in (label, ", ".join(tags) and "Listed on Journo Resources as: " + ", ".join(tags) + ".",
                                       place and f"Location: {place}", pay and f"Pay: {pay}",
                                       closes and f"Closes: {closes}", box["desc"]) if x)
        it = new_item(src, title, href, org=org, location=place, text=listed, salary=pay, posted=posted, default_country="GB",
                      part_time_hint=any(re.match(r"part[- ]time", t, re.I) for t in tags))
        if closes:
            it["deadline"] = closes
        if "journoresources.org.uk/" in href and budget > 0 and (src.get("keep_all") or worth_reading(title)):
            budget -= 1                      # its page about the job: the full text and the employer's own advert
            try:
                if robots_ok(href):
                    raw = polite_get(href).text
                    full = text_of(raw)
                    it["text"] = (listed + "\n\n" + full)[:SET.get("max_detail_chars", 5000)]
                    apply = official_link(raw, href)
                    if apply:
                        it["apply_url"] = canonical(apply)
                    if not it.get("deadline"):
                        m = JR_CLOSES_RX.search(full)
                        if m and _jr_date(m.group(1)):
                            it["deadline"] = _jr_date(m.group(1))
                    if not it["posted_at"]:
                        m = JR_POSTED_RX.search(full)
                        it["posted_at"] = iso(_jr_date(m.group(1))) if m and _jr_date(m.group(1)) else ""
                    for name, field in (("location", "location"), ("salary details", "salary")):
                        m = re.search(rf"\b{name}\s*:\s*([^\n]+)", full, re.I)
                        if m and not it[field]:
                            it[field] = one_line(m.group(1), 120)
            except requests.exceptions.ProxyError:
                raise
            except Exception:
                pass
        elif budget > 0 and src.get("external_details") and not WALLED.search(href) and (
            INTERNISH_RX.search(f"{title} {' '.join(tags)}") or focus.relevant_title(title)
        ):
            budget -= 1
            try:
                detail = adverts.advert(sys.modules[__name__], href)
            except requests.exceptions.ProxyError:
                raise
            except (requests.RequestException, RuntimeError):
                pass
            else:
                if detail["text"]:
                    it["text"] = f'{detail["text"]}\n\n{listed}'
                it["deadline"] = closes or detail["deadline"]
                it["posted_at"] = it["posted_at"] or detail["posted_at"]
                it["location"] = detail["location"] or it["location"]
        out.append(it)
    if not out:
        raise RuntimeError("page loaded but no listings matched: the layout may have changed")
    src["_diag"] = f"{len(out)} listings on the board"
    return url, out


def fetch_w4mp(src):
    """w4mpjobs.org: jobs in MPs' offices, parliament, campaigns and policy (schema.org microdata)."""
    url = src["url"]
    if not robots_ok(url):
        raise RuntimeError("robots.txt disallows this page")
    soup = BeautifulSoup(polite_get(url).text, "html.parser")
    out = []
    for t in soup.select('span[itemprop="title"]'):
        box = t.find_parent("div")
        a = box.find("a", href=True) if box else None
        if not a:
            continue
        col = box.find_parent("div") or box
        text = " ".join(col.get_text(" ").split())
        org = box.find(attrs={"itemprop": "hiringOrganization"})
        loc = re.search(r"Location:\s*(.+?)\s+Salary:", text)
        sal = re.search(r"Salary:\s*(.+?)\s+Posted on", text)
        posted = re.search(r"Posted on (\d{1,2} \w+ \d{4})", text)
        closes = re.search(r"closes on (\d{1,2} \w+ \d{4})", text)
        it = new_item(src, t.get_text(" ", strip=True), urljoin(url, a["href"]), org=org.get_text(" ", strip=True) if org else "",
                      location=loc.group(1) if loc else "", text=text, posted=posted.group(1) if posted else "",
                      salary=sal.group(1) if sal else "", default_country="GB")
        if closes:
            it["deadline"] = iso(closes.group(1))[:10]
        out.append(it)
    if not out and not src.get("may_be_empty"):
        raise RuntimeError("page loaded but no listings matched: the layout may have changed")
    return url, out


# ======================================================================== feeds and pages
DL_KEYS = (r"deadline|due date|closing date|last application date|application period ends|applications? close[sd]?|applications? (?:must|should) be (?:submitted|received) by|closes|apply by|apply before|"
           r"søknadsfrist|ansøgningsfrist|sista ansökningsdag|sista dag för ansökan|ansökan senast|hakuaika päättyy|haku päättyy|frist")
MON = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "mai": 5, "maj": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10,
       "okt": 10, "nov": 11, "dec": 12, "des": 12}
MON_PAT = r"(?:jan|feb|mar|apr|may|mai|maj|jun|jul|aug|sep|oct|okt|nov|dec|des)[a-zæøåä]*\.?"
CARD_DATE = (rf"(?P<d1>\d{{1,2}})[./-](?P<m1>\d{{1,2}})[./-](?P<y1>\d{{4}})|(?P<y2>\d{{4}})-(?P<m2>\d{{2}})-(?P<d2>\d{{2}})|"
             rf"(?P<d3>\d{{1,2}})(?:st|nd|rd|th)?\.?\s+(?:of\s+)?(?P<m3>{MON_PAT}),?\s+(?P<y3>\d{{4}})|"
             rf"(?P<m4>{MON_PAT})\s+(?P<d4>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y4>\d{{4}})|"
             rf"(?P<d5>\d{{1,2}})\.(?P<m5>[a-z]{{3,9}})\.(?P<y5>\d{{4}})")
CARD_DL_RX = re.compile(rf"(?:{DL_KEYS})\b[^0-9.!?]{{0,48}}?(?:{CARD_DATE})", re.I)


def deadline_in(text):
    """The application deadline written in an advert or a listing card ('Deadline: 13.04.2026', 'Application period ends:
    2027-01-18', 'Søknadsfrist: 24. mai 2026', 'closing date 1 March 2027'), as YYYY-MM-DD, or ''."""
    for m in CARD_DL_RX.finditer(text or ""):
        g = m.groupdict()
        try:
            if g["d1"]:
                d = dt.date(int(g["y1"]), int(g["m1"]), int(g["d1"]))
            elif g["y2"]:
                d = dt.date(int(g["y2"]), int(g["m2"]), int(g["d2"]))
            elif g["d3"]:
                d = dt.date(int(g["y3"]), MON[g["m3"][:3].lower()], int(g["d3"]))
            elif g["d4"]:
                d = dt.date(int(g["y4"]), MON[g["m4"][:3].lower()], int(g["d4"]))
            else:
                d = dt.date(int(g["y5"]), MON[g["m5"][:3].lower()], int(g["d5"]))
        except (ValueError, KeyError):
            continue
        return d.isoformat()
    return ""


SHORT_DL_RX = re.compile(r"\bclos(?:es|ing date|ing)\s*:?\s*(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b(?!\s+\d{4})", re.I)


def short_deadline(text, today=None):
    """'Closes 11 Jan' on a listing card: the next 11 January. A date up to two weeks back means it has just closed."""
    m = SHORT_DL_RX.search(text or "")
    if not m:
        return ""
    today = today or NOW.date()
    try:
        day = dt.date(today.year, MON[m.group(2)[:3].lower()], int(m.group(1)))
        if (today - day).days > 14:
            day = day.replace(year=today.year + 1)
    except ValueError:
        return ""
    return day.isoformat()


JAC_FIELD = lambda name: re.compile(rf"\b{name}\s*:\s*([^\n]*(?:\n(?!\s*(?:Location|Salary|Date Placed|Placed On|Closes|Save)\b)[^\n]*)*)", re.I)
JAC_PLACE, JAC_PAY = JAC_FIELD("Location"), JAC_FIELD("Salary")
JAC_ORG_RX = re.compile(r"\b(?:University|College|Institut|School|Centre|Center|Council|Trust|Academy|Museum|Library|Society|Bank|Ltd|Limited|UCL|LSE|SOAS)", re.I)


def jobs_ac_card(a, rx, base):
    """jobs.ac.uk puts 'Location', 'Salary' and 'Closes 11 Jan' in one result box. Returns its text and those fields; the
    employer is the last line above 'Location:' that names an institution (a department often comes first)."""
    box, best = a, a
    for _ in range(8):
        box = box.parent
        if box is None or len({urljoin(base, x["href"]).split("#")[0] for x in box.find_all("a", href=True) if rx.search(urljoin(base, x["href"]))}) > 1:
            break
        best = box
    text = re.sub(r"[ \t]+", " ", best.get_text("\n", strip=True))
    title = one_line(a.get_text(" "), 200)
    above = [x.strip() for x in re.split(r"\bLocation\s*:", text)[0].split("\n") if x.strip() and x.strip() not in title]
    named = [x for x in above if JAC_ORG_RX.search(x)]
    org = (named or above or [""])[-1]
    place, pay = JAC_PLACE.search(text), JAC_PAY.search(text)
    return text, {"org": one_line(org, 100), "location": one_line(place.group(1), 100) if place else "",
                  "salary": one_line(pay.group(1), 90) if pay else "", "deadline": deadline_in(text) or short_deadline(re.sub(r"\s+", " ", text))}


EN_HINT = re.compile(r"\b(the|and|of|in|for|with|on|doctoral|researcher|research|position|positions|assistant|associate|professor|fellow|"
                     r"postdoctoral|university|lecturer|coordinator|specialist|manager|engineer|officer|studies|science|sciences)\b", re.I)


def english_half(title):
    """'Doctoral Researcher (X) / Väitöskirjatutkija (Y)': the English half of a bilingual Finnish or Swedish title."""
    parts = [p.strip() for p in re.split(r"\s+/\s+", title or "") if p.strip()]
    if len(parts) < 2:
        return title
    best = max(parts, key=lambda p: (len(EN_HINT.findall(p)), -len(re.findall(r"[äöåÄÖÅ]", p))))
    if "(" not in best:                    # 'Doctoral Researcher / Väitöskirjatutkija (IC Design)': keep the topic
        topic = next((m.group(0) for p in parts if p is not best for m in [re.search(r"\([^()]*\)", p)] if m), "")
        if topic and not re.search(r"[äöåÄÖÅ]", topic):
            best = f"{best} {topic}"
    return best if len(best) >= 15 else title


def fetch_feed(src):
    raw = polite_get(src["url"]).text
    start = min([i for i in (raw.find("<rss"), raw.find("<feed"), raw.find("<rdf")) if i >= 0] or [0])
    raw = raw[start:]
    # escape stray ampersands outside CDATA sections (inside CDATA they're literal text)
    parts = re.split(r"(<!\[CDATA\[.*?\]\]>)", raw, flags=re.S)
    raw = "".join(pt if pt.startswith("<![CDATA[") else re.sub(r"&(?!(amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", pt) for pt in parts)
    try:
        root = ET.fromstring(raw.encode("utf-8", "ignore"))
    except ET.ParseError:
        return src["url"], loose_feed(src, raw)
    ns = {"a": "http://www.w3.org/2005/Atom", "c": "http://purl.org/rss/1.0/modules/content/"}
    out = []
    for e in root.findall(".//item") or root.findall(".//a:entry", ns):
        g = lambda tag: (e.findtext(tag) or e.findtext(f"a:{tag}", namespaces=ns) or "").strip()
        link = g("link")
        if not link:
            le = e.find("a:link", ns)
            link = le.get("href", "") if le is not None else ""
        text = text_of(e.findtext("c:encoded", namespaces=ns) or g("description") or g("summary") or g("content"))
        title, where = g("title"), src.get("location", "")
        org_hint = ""
        if src.get("title_org_prefix"):            # "UNIVERSITY OF LEEDS: Research Assistant"
            m = re.match(r"^\s*([^:]{2,90}):\s+(.+)$", title)
            if m:
                org_hint, title = m.group(1).strip(), m.group(2).strip()
                if org_hint.isupper():
                    org_hint = " ".join(w if i and w in ("of", "and", "the", "for", "in", "at", "de") else w.capitalize()
                                        for i, w in enumerate(org_hint.lower().split()))
        if src.get("location_last_line") and not where:   # the feed's description ends with the place
            lines = [x.strip() for x in re.split(r"[\r\n]+", html.unescape(re.sub(r"<[^>]+>", "\n", g("description")))) if x.strip()]
            where = lines[-1][:80] if len(lines) > 1 else ""
        if src.get("title_location"):
            m = re.match(r"^(.*\S)\s*\(([^()]+)\)\s*$", title)
            if m:
                title, where = m.group(1), ", ".join(m.group(2).split(", ")[:2])
        if src.get("title_must") and not re.search(src["title_must"], title or "", re.I):
            continue                       # feeds that mix vacancies with news, events and calls for papers
        org, where = feed_org_place(src, text, where)
        org = org or org_hint
        title = with_org(src, title, org)
        it = new_item(src, title, link, org=org, text=text, posted=g("pubDate") or g("published") or g("updated"), location=where)
        dl = deadline_in(text)
        if dl:
            it["deadline"] = dl
        out.append(it)
    return src["url"], out


FEED_ORG_RX = re.compile(r"(?:^|\n|\|)\s*(?:Employer|Recruiter|Company|Organisation|Organization|Advertiser)\s*:\s*([^\n|;]{2,90})", re.I)
FEED_PLACE_RX = re.compile(r"(?:^|\n|\|)\s*Location\s*:\s*([^\n|;]{2,80})", re.I)


def feed_org_place(src, text, where):
    """Employer and place from 'Employer: X' / 'Location: Y' lines (job-board feeds), or the university named in the text."""
    org = src.get("org", "")
    if not org:
        m = FEED_ORG_RX.search(text or "")
        if m:
            org = m.group(1).strip(" .,")
        elif src.get("org_from_text"):
            m = ORG_RX.search(text or "")
            org = m.group(1) if m else ""
    if not where:
        m = FEED_PLACE_RX.search(text or "")
        where = m.group(1).strip(" .,") if m else ""
    return one_line(org, 100), where


def with_org(src, title, org):
    """'PhD position' says nothing on its own: with title_add_org, short titles get the organisation."""
    if src.get("title_add_org") and org and len(title or "") < 30 and org.lower() not in (title or "").lower():
        return f"{title}, {org}"
    return title


def loose_feed(src, raw):
    """Malformed RSS/Atom (stray characters, broken entities): read items with a forgiving HTML parser."""
    raw = re.sub(r"<link>(.*?)</link>", r"<feedlink>\1</feedlink>", raw, flags=re.S | re.I)   # <link> is a void tag in HTML
    soup = BeautifulSoup(raw, "html.parser")
    out = []
    for e in soup.find_all(["item", "entry"]):
        g = lambda *tags: next((t.get_text(" ", strip=True) for t in (e.find(x) for x in tags) if t and t.get_text(strip=True)), "")
        link = g("feedlink", "guid")
        if not link:
            le = e.find("link", href=True)
            link = le["href"] if le else ""
        link = link if link.startswith("http") else ""
        text = text_of(html.unescape(g("content:encoded", "description", "summary", "content")))
        org, where = feed_org_place(src, text, src.get("location", ""))
        it = new_item(src, with_org(src, html.unescape(g("title")), org), link, org=org, text=text,
                      posted=g("pubdate", "published", "updated", "dc:date"), location=where)
        dl = deadline_in(text)
        if dl:
            it["deadline"] = dl
        out.append(it)
    if not out:
        raise RuntimeError("feed is not valid RSS/Atom and no items could be read")
    return out


def fetch_page(src):
    url = src["url"]
    if not robots_ok(url):
        raise RuntimeError("robots.txt disallows this page")
    soup = BeautifulSoup(polite_get(url).text, "html.parser")
    for more in src.get("more_urls", []):              # the board's next pages
        try:
            soup.append(BeautifulSoup(polite_get(more).text, "html.parser"))
        except (TimeUp, requests.exceptions.ProxyError):
            raise
        except Exception:
            break
    rx = re.compile(src["link_regex"])
    out, seen, budget = [], set(), src.get("detail_limit", 25)
    for a in soup.find_all("a", href=True):
        href = urljoin(url, a["href"]).split("#")[0]
        if not rx.search(href) or href in seen:
            continue
        card = a.find_parent(["li", "article", "tr", "div"])
        title = one_line(a.get_text(" ") or a.get("aria-label") or a.get("title") or "", 200)
        if len(title) < 15 and card:                      # overlay links: the title sits in the card's heading
            h = card.find(["h1", "h2", "h3", "h4", "h5"])
            title = one_line(h.get_text(" "), 200) if h else title
        if len(title) < 15:                                # last resort: the readable slug in the address
            slug = urlparse(href).path.rstrip("/").split("/")[-1]
            if re.search(r"[a-z]{3,}-[a-z]{2,}", slug):
                title = slug.replace("-", " ").strip().capitalize()
        title = re.sub(r"\s*\((www\.)?[a-z0-9-]+\.(no|se|dk|fi|com|org)[^)]*\)\s*$", "", title, flags=re.I)   # '(jobbnorge.no)'
        if src.get("bilingual_titles"):
            title = english_half(title)
        if len(title) < src.get("min_title", 15):
            continue
        if src.get("title_must") and not re.search(src["title_must"], title, re.I):
            continue
        seen.add(href)
        ctx = text_of(str(card))[:1200] if card else ""
        dl = deadline_in(ctx)
        fields = {}
        if "jobs.ac.uk" in url:
            ctx, fields = jobs_ac_card(a, rx, url)
            dl = fields["deadline"]
        apply = ""
        if src.get("details") and budget > 0 and (classifier.PHD_RX.search(title) or worth_reading(title)):
            budget -= 1                      # the full advert: its deadline, funding and topic
            try:
                if src.get("official_links"):    # and the employer's own advert, for the Apply button
                    if not robots_ok(href):
                        raise RuntimeError("robots.txt disallows this page")
                    raw = polite_get(href).text
                    PAGE_TEXT[href] = full = text_of(raw)
                    apply = official_link(raw, href)
                else:
                    full = page_text(href)
                ctx, dl = full[:SET.get("max_detail_chars", 5000)], dl or deadline_in(full)
            except requests.exceptions.ProxyError:
                raise
            except Exception:
                pass
        org, where = "", src.get("location", "")
        if src.get("org_rx"):                # job boards that label the employer: 'Employer: News UK'
            m = re.search(src["org_rx"], ctx)
            org = one_line(m.group(1), 100) if m else ""
        if not org:
            m = re.search(r"\n\s*([^\n]*(?:Universit|College|Institute|School|Centre|Center)[^\n]{0,80})", ctx)
            if m:
                org = one_line(m.group(1), 100)
        if src.get("location_rx"):
            m = re.search(src["location_rx"], ctx)
            where = one_line(m.group(1), 100) if m else where
        if not org and src.get("org_from_path"):  # CharityJob: /jobs/<employer>/<title>/<id>
            segs = [x for x in urlparse(href).path.split("/") if x]
            if len(segs) > src["org_from_path"]:
                org = segs[src["org_from_path"]].replace("-", " ").title()
        org = fields.get("org") or org or src.get("org", "")
        where = fields.get("location") or where
        it = new_item(src, with_org(src, title, org), href, org=org, text=ctx, location=where, salary=fields.get("salary", ""))
        if dl:
            it["deadline"] = dl
        if apply:
            it["apply_url"] = canonical(apply)
        out.append(it)
    if not out and not src.get("may_be_empty"):
        raise RuntimeError("page loaded but no listings matched: the layout may have changed")
    return url, out


# ======================================================================== WordPress vacancy posts (NordMedia network)
APPLY_HOST_RX = re.compile(r"jobbnorge\.no/.*job/\d+|varbi\.com/.*job|jobs\.helsinki\.fi/job/|rekrytointi\.com/paikat/|vacancies\.aau\.dk/.*vacancyid|"
                           r"au\.dk/.*(vacant-positions/job|phd-call)|employment\.ku\.dk/|oslomet\.no/(en/)?(work/job-openings|jobb)/|"
                           r"euraxess\.ec\.europa\.eu/jobs/\d+|academicpositions\.\w+/ad/|hr-manager\.net|emply\.(com|net)|reachmee\.com|"
                           r"easycruit\.com|webcruiter|jobs\.ac\.uk/job/|myworkdayjobs\.com/|successfactors|/job(s)?/\d{4,}", re.I)
ORG_RX = re.compile(r"(University of [A-ZÅÄÖØÆ][\w-]+(?: [A-ZÅÄÖØÆ][\w-]+)?|(?:[A-ZÅÄÖØÆ][\w&'-]+ ){1,3}University|[A-ZÅÄÖØÆ][\w-]+ [Uu]niversitet)")


def wp_items(src, rows, names=None):
    """Posts from the WordPress REST API: title, date, full text; the link is the employer's own advert when the post gives
    one, otherwise the post about this one vacancy."""
    out, names = [], names or {}
    for r in rows if isinstance(rows, list) else []:
        title = one_line(html.unescape(text_of((r.get("title") or {}).get("rendered", ""))), 200)
        body = (r.get("content") or {}).get("rendered", "")
        text = text_of(body)
        if len(title) < 10 or not r.get("link"):
            continue
        apply = next((a["href"] for a in BeautifulSoup(body, "html.parser").find_all("a", href=True)
                      if APPLY_HOST_RX.search(a["href"]) and deep_link(a["href"])), "")
        m = ORG_RX.search(text)
        where = ", ".join(names[i] for i in (r.get(src.get("taxonomy", ""), []) or []) if i in names)
        it = new_item(src, title, apply or r["link"], org=m.group(1) if m else "", location=where, text=text[:SET.get("max_detail_chars", 5000)],
                      posted=(r.get("date_gmt") or "") + ("Z" if r.get("date_gmt") else ""))
        dl = deadline_in(text)
        if dl:
            it["deadline"] = dl
        out.append(it)
    return out


def fetch_wp_json(src):
    """A WordPress site's vacancy posts through its public REST API (NordMedia network: 'vacant positions' in media and
    communication research across the Nordic countries)."""
    last, rows, base = None, None, ""
    for base in src["bases"]:
        url = f"{base}/wp-json/wp/v2/{src['post_type']}?per_page={src.get('per_page', 40)}"
        try:
            if not robots_ok(url):
                raise RuntimeError("robots.txt disallows this page")
            rows = polite_get(url).json()
            break
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            last = e
    if rows is None:
        raise last or RuntimeError("no answer from the API")
    names = {}
    if src.get("taxonomy"):
        try:
            names = {x["id"]: x["name"] for x in polite_get(f"{base}/wp-json/wp/v2/{src['taxonomy']}?per_page=100").json()}
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            pass
    out = wp_items(src, rows, names)
    if not out:
        raise RuntimeError("the API answered but listed no posts")
    return url, out


# ======================================================================== official programme pages (fellowships, PhD funding)
PAGE_TEXT = {}          # url -> page text, shared by the programmes source and the daily watchlist in one run
MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
DATE_PAT = rf"(?P<date>\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{MONTHS})[a-z]*\.?,?\s+\d{{4}}|(?:{MONTHS})[a-z]*\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}})"
DEADLINE_RX = re.compile(rf"(deadline|closing date|applications? (close|closes|are due|must be (received|submitted))|apply by|"
                         rf"submit[^.]{{0,40}}? by|due by|closes on|until)[^.\n]{{0,60}}?{DATE_PAT}", re.I)
OPENS_RX = re.compile(rf"(applications?|the call|call for applications|nominations?|registration|they|it|the (programme|program|fellowship|scheme)|"
                      rf"(next|new|\d{{4}}) (round|intake|cohort|call|cycle))[^.\n]{{0,30}}?"
                      rf"(will |are expected to |is expected to )?(re-?open|open|launch)s?( again)?( on| in| from| around| by)?\s+"
                      rf"(?P<when>(?:early |mid-?|late )?(?:\d{{1,2}}\s+)?(?:{MONTHS})[a-z]*(?:\s+\d{{1,2}}(?:st|nd|rd|th)?)?,?(?:\s+\d{{4}})?)", re.I)


# Where employers take applications: applicant tracking systems and careers sites. Used to pick the employer's own advert
# out of a job board's page (NCTJ, Journo Resources), so "Apply" goes to the employer and not to the board.
OFFICIAL_APPLY_RX = re.compile(r"greenhouse\.io/|lever\.co/|ashbyhq\.com/|workable\.com/|smartrecruiters\.com/|myworkdayjobs\.com/|"
                               r"successfactors\.|teamtailor\.com/|recruitee\.com/|pinpointhq\.com/|bamboohr\.com/|icims\.com/|taleo\.net/|"
                               r"jobvite\.com/|oraclecloud\.com/|avature\.net/|tal\.net/|eploy\.|hireful\.|applytojob\.com/|breezy\.hr/|"
                               r"personio\.(?:de|com)/|dayforcehcm\.com/|cezanneondemand\.|hibob\.com/|jobs\.ac\.uk/job/|"
                               r"//(?:careers?|jobs|apply|vacancies|recruitment)\.|/(?:careers?|jobs?|vacanc\w+|opportunities|join-us|work-for-us)/", re.I)
NOT_APPLY_HOST_RX = re.compile(r"(?:^|\.)(?:facebook|twitter|x|linkedin|instagram|youtube|tiktok|whatsapp|pinterest|reddit|google|bit|t)\.(?:com|co|ly)$", re.I)


def official_link(raw_html, page_url):
    """The employer's own advert or application form linked from a job board's page about one job, or ''. A link
    qualifies when it leaves the board's site, points at one opening (not a homepage), and is labelled as the way to
    apply or goes to an applicant tracking system or careers site. Share buttons and sign-up-walled aggregators never do."""
    board = urlparse(page_url).netloc.lower().removeprefix("www.")
    soup = BeautifulSoup(raw_html or "", "html.parser")
    labelled, ats = "", ""
    for a in soup.find_all("a", href=True):
        href = urljoin(page_url, a["href"]).split("#")[0]
        host = urlparse(href).netloc.lower().removeprefix("www.")
        if not href.startswith("http") or not host or host == board or host.endswith("." + board) or NOT_APPLY_HOST_RX.search(host) \
                or WALLED.search(href) or not deep_link(href):
            continue
        label = one_line(a.get_text(" ") or a.get("aria-label") or a.get("title") or "", 80).lower()
        if not labelled and re.search(r"\bapply\b|application|view (?:the )?(?:full )?(?:job|vacancy|advert|role)|job (?:advert|details)", label):
            labelled = href
        if not ats and OFFICIAL_APPLY_RX.search(href):
            ats = href
    return labelled or ats


def page_text(url):
    if url not in PAGE_TEXT:
        try:
            if not robots_ok(url):
                raise RuntimeError("robots.txt disallows this page")
            PAGE_TEXT[url] = text_of(polite_get(url).text)
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            PAGE_TEXT[url] = e
    if isinstance(PAGE_TEXT[url], Exception):
        raise PAGE_TEXT[url]
    return PAGE_TEXT[url]


def parse_day(s):
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s, flags=re.I)
    s = re.sub(r"\bof\b|[,.]", " ", s, flags=re.I)
    s = re.sub(r"\bsept\b", "sep", re.sub(r"\s+", " ", s).strip(), flags=re.I)
    for f in ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"):
        try:
            return dt.datetime.strptime(s, f).date()
        except ValueError:
            continue
    return None


def evidence_of(text, m):
    start = max(text.rfind(".", 0, m.start()) + 1, m.start() - 160)
    end = text.find(".", m.end())
    return one_line(text[start:(end + 1 if end != -1 else m.end() + 120)], 220)


YEARLESS_RX = re.compile(rf"(closing|deadline|closes|applications? close)[^.\n]{{0,40}}?((?:\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS})[a-z]*\b(?!\s*,?\s*\d{{4}})[,; and]*)+)", re.I)
RECURRING_RX = re.compile(r"each year|every year|annually|per year|rounds?\b|times a year", re.I)


def recurring_deadlines(text):
    """Annual rounds written without a year: the next date each one falls on."""
    today, out = NOW.date(), []
    for m in YEARLESS_RX.finditer(text):
        sent_start = max(text.rfind(".", 0, m.start()), text.rfind("\n", 0, m.start())) + 1
        ends = [i for i in (text.find(".", m.end()), text.find("\n", m.end())) if i != -1]
        sentence = text[sent_start:min(ends + [m.end() + 80])]
        if re.search(r"domestic", sentence, re.I) and not re.search(r"international", sentence, re.I):
            continue
        dates = re.findall(rf"\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS})[a-z]*", m.group(2), re.I)
        if not (RECURRING_RX.search(sentence) or len(dates) >= 2):
            continue
        for dstr in dates:
            for year in (today.year, today.year + 1):
                d = parse_day(f"{dstr} {year}")
                if d and d >= today:
                    out.append((d, m))
                    break
    return sorted(out, key=lambda x: x[0])


def programme_status(text):
    """Read an official programme page: status open / upcoming / closed / unknown, the next deadline, when the next round
    opens, the last deadline seen, and the sentence that shows it."""
    today = NOW.date()
    dls = [(parse_day(m.group("date")), m) for m in DEADLINE_RX.finditer(text)]
    dls = [(d, m) for d, m in dls if d]
    future = sorted([x for x in dls if x[0] >= today], key=lambda x: x[0])
    if not future:
        future = recurring_deadlines(text)
    past = sorted([x for x in dls if x[0] < today], key=lambda x: x[0])
    o, c = OPEN_RX.search(text), CLOSED_RX.search(text)
    op = OPENS_RX.search(text)
    opens = one_line(op.group("when"), 40) if op else ""
    rec = {"deadline": "", "last_deadline": past[-1][0].isoformat() if past else "", "opens": opens}
    if future:
        rec["deadline"] = future[0][0].isoformat()
        not_yet = op and c and not o
        rec["status"] = "upcoming" if not_yet else "open"
        rec["evidence"] = evidence_of(text, future[0][1])
    elif o and not c and not past:
        rec["status"] = "unknown"       # 'apply now' with no date is often a stale page: never shown as open
        rec["evidence"] = evidence_of(text, o)
    elif (c and not o) or (past and not o):
        rec["status"] = "upcoming" if op else "closed"
        rec["evidence"] = evidence_of(text, op or c or past[-1][1])
    else:
        rec["status"] = "unknown"
        hit = o or c
        if hit:
            rec["evidence"] = evidence_of(text, hit)
    return rec


def load_programmes():
    f = Path(os.getenv("GOR_WATCHLIST", HERE / "watchlist.json"))
    return json.loads(f.read_text()).get("programmes", []) if f.exists() else []


def fetch_programmes(src):
    """Official fellowship and PhD-funding pages from watchlist.json: a programme becomes a listing while its page shows
    applications are open (a future deadline, or 'applications are open' with nothing saying they're closed)."""
    out, failed, entries = [], 0, [e for e in load_programmes() if e.get("listing")]
    for e in entries:
        try:
            text = page_text(e["url"])
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            failed += 1
            continue
        st = programme_status(text)
        if st["status"] != "open" or not st["deadline"]:      # listed only with a future deadline read from the page
            continue
        it = new_item(src, e.get("title") or e["name"], e["url"], org=e.get("org", ""), location=e.get("location", ""),
                      text=(e.get("why", "") + "\n" + text)[:6000], default_country=e.get("country", ""),
                      category_hint=e.get("category", "fellowship"), deadline=st["deadline"])
        it["evidence"] = st.get("evidence", "")
        if e.get("category") == "phd":
            it["general_scholarship"] = True          # a scholarship round open to many fields: no topic test
        out.append(it)
    if entries and failed == len(entries):
        raise RuntimeError("no programme page could be read")
    return src.get("url", ""), out


# ======================================================================== remote / work-from-home internships
INTERNISH_RX = re.compile(r"\b(intern|interns|internship|internships|trainee|traineeship|apprentice(ship)?|fellow|fellowship|graduate (scheme|programme|program))\b", re.I)
REMOTE_GEO_OK = re.compile(r"worldwide|anywhere|global|international|europe|emea|\buk\b|united kingdom|britain|england|wales|\bgmt\b|\bbst\b|\bcet\b|\butc\b|\beu\b|european", re.I)
REMOTE_GEO_BAD = re.compile(r"\b(usa?|united states|u\.s\.|canada|north america|americas|latam|latin america|brazil|mexico|argentina|colombia|apac|asia|"
                            r"australia|new zealand|india|philippines|pakistan|africa|nigeria|kenya|south africa|israel)\b", re.I)


def remote_geo_ok(where):
    """Can someone living in the UK take this remote role? 'USA only' or 'LATAM' can't; 'Worldwide', 'Europe', 'UK' or nothing stated can."""
    where = (where or "").strip()
    return not where or bool(REMOTE_GEO_OK.search(where)) or not REMOTE_GEO_BAD.search(where)


def fetch_remote(src):
    """Remote job boards with free public feeds (credited and linked back on every listing): Himalayas, Remotive, Remote OK,
    Jobicy, Working Nomads. Only internships, traineeships and fellowships that someone in the UK may take are kept."""
    p = src["provider"]
    out, url = [], src.get("url", "")
    roles = re.compile(src["roles_regex"], re.I) if src.get("roles_regex") else None

    def add(title, link, org, where, text, posted, intern_type=False, salary=""):
        if not (intern_type or INTERNISH_RX.search(title or "") or (roles and roles.search(title or ""))):
            return
        if not remote_geo_ok(where):
            return
        out.append(new_item(src, title, link, org=org, location=f"Remote ({one_line(where, 60)})" if where else "Remote",
                            text=text, posted=posted, salary=salary, category_hint="internship" if intern_type and not INTERNISH_RX.search(title or "") else None))

    if p == "himalayas":
        # free public API: jobs may be shown with a visible Himalayas credit and its own apply link (applicationLink)
        url = "https://himalayas.app/jobs/api/search"
        for q in src.get("searches", []):
            for page in range(1, int(src.get("pages", 1)) + 1):
                rows = polite_get(url, params={"q": q, "country": src.get("open_to", "GB"), "sort": "recent", "page": page}).json().get("jobs", [])
                for j in rows:
                    places = [l.get("name", "") for l in j.get("locationRestrictions") or [] if isinstance(l, dict)]
                    when = dt.datetime.fromtimestamp(int(j["pubDate"]), dt.timezone.utc).isoformat() if str(j.get("pubDate") or "").isdigit() else ""
                    lo, hi, cur = j.get("minSalary"), j.get("maxSalary"), j.get("currency") or ""
                    pay = f"{cur} {lo:,}–{hi:,}".strip() if isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and lo and hi else ""
                    add(j.get("title"), j.get("applicationLink") or j.get("guid"), j.get("companyName", ""), ", ".join(places) or "Worldwide",
                        text_of(j.get("description") or j.get("excerpt") or ""), when, intern_type=j.get("employmentType") == "Intern", salary=pay)
                if len(rows) < 20:
                    break
    elif p == "remotive":
        url = "https://remotive.com/api/remote-jobs"
        queries = [{"search": q} for q in src.get("searches", ["intern"])] + [{"category": c} for c in src.get("categories", [])]
        for q in queries:
            for j in polite_get(url, params=dict(q, limit=200)).json().get("jobs", []):
                add(j.get("title"), j.get("url"), j.get("company_name", ""), j.get("candidate_required_location", ""), text_of(j.get("description", "")),
                    j.get("publication_date"), intern_type=(j.get("job_type") or "").lower() == "internship", salary=j.get("salary") or "")
    elif p == "remoteok":
        url = "https://remoteok.com/api"
        for j in polite_get(url).json():
            if not isinstance(j, dict) or not j.get("position"):
                continue
            tags = " ".join(j.get("tags") or [])
            add(j.get("position"), j.get("url") or j.get("apply_url"), j.get("company", ""), j.get("location", ""), text_of(j.get("description", "")),
                j.get("date") or j.get("epoch"), intern_type=bool(re.search(r"\bintern", tags, re.I)))
    elif p == "jobicy":
        url = "https://jobicy.com/api/v2/remote-jobs"
        for q in src.get("searches", ["intern"]):
            for j in polite_get(url, params={"count": 50, "tag": q}).json().get("jobs", []):
                types = " ".join(j.get("jobType") or []) if isinstance(j.get("jobType"), list) else str(j.get("jobType") or "")
                lo, hi, cur = j.get("annualSalaryMin"), j.get("annualSalaryMax"), j.get("salaryCurrency") or ""
                add(j.get("jobTitle"), j.get("url"), j.get("companyName", ""), j.get("jobGeo", ""), text_of(j.get("jobDescription") or j.get("jobExcerpt") or ""),
                    j.get("pubDate"), intern_type=bool(re.search(r"intern", types, re.I)), salary=money(cur, lo, hi, "a year") if lo and cur else "")
    elif p == "workingnomads":
        url = "https://www.workingnomads.com/api/exposed_jobs/"
        for j in polite_get(url).json():
            add(j.get("title"), j.get("url"), j.get("company_name", ""), j.get("location", ""), text_of(j.get("description", "")), j.get("pub_date"),
                intern_type=bool(re.search(r"\bintern", str(j.get("tags") or ""), re.I)))
    else:
        raise RuntimeError(f"unknown remote provider {p}")
    for it in out:
        if it.get("category_hint") is None:
            it.pop("category_hint", None)
    return url, out


# ======================================================================== company career sites: Workday and Avature
WD_POSTED = re.compile(r"posted\s+(today|yesterday|(\d+)\+?\s+days?\s+ago)", re.I)


def wd_posted(s):
    m = WD_POSTED.search(s or "")
    if not m:
        return ""
    days = 0 if m.group(1).lower() == "today" else 1 if m.group(1).lower() == "yesterday" else int(m.group(2))
    return (NOW - dt.timedelta(days=days)).isoformat(timespec="seconds").replace("+00:00", "Z")


def worth_reading(title):
    """Read full adverts for titles that could match either the core subjects or the broader profile."""
    return focus.relevant_title(title or "") or bool(INTERNISH_RX.search(title or "")) or PROFILE.match({"title": title or "", "text": ""})[2]


def fetch_workday(src):
    """Workday career sites (Thomson Reuters for Reuters News, Dow Jones for the WSJ): the public JSON the site itself
    uses. Every posting is listed; the full advert is read for roles whose title fits the profile."""
    host, tenant, site = src["host"], src["tenant"], src["site"]
    api = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdrs = {"Accept": "application/json", "Content-Type": "application/json", "Accept-Language": "en-GB,en;q=0.8"}
    try:
        polite_get(f"https://{host}/{site}")          # the careers page sets the session cookies the JSON API expects
    except requests.exceptions.ProxyError:
        raise
    except Exception:
        pass
    rows, seen_paths, total, stopped = [], set(), 0, ""
    for search in src.get("searches", [src.get("search", "")]):     # big employers: one search per keyword
        offset, found = 0, None
        try:
            while offset < src.get("max_jobs", 2500):
                data = polite_post(f"{api}/jobs", headers=hdrs,
                                   json={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": search}).json()
                if found is None:
                    found = data.get("total") or 0       # Workday only reports the total on the first page
                    total += found
                page = data.get("jobPostings") or []
                rows += [p for p in page if p.get("externalPath") not in seen_paths]
                seen_paths.update(p.get("externalPath") for p in page)
                offset += 20
                if not page or offset >= found:
                    break
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            if not rows:
                raise
            stopped = f"; the site refused more requests at the '{search}' search ({scrub(e)}), so the rest wait for the next run"
            break
    rows.sort(key=lambda p: (
        geo.parse_location(p.get("locationsText") or p.get("externalPath", "").replace("-", " "))[0] != "GB",
        not INTERNISH_RX.search(p.get("title") or ""),
        not focus.relevant_title(p.get("title") or ""),
    ))
    out, budget, refused = [], src.get("detail_limit", 120), 0
    for p in rows:
        title, path = p.get("title") or "", p.get("externalPath") or ""
        if not title or not path:
            continue
        where = (path.split("/")[2] if path.count("/") >= 3 else "").replace("-", " ")
        it = new_item(src, title, f"https://{host}/{site}{path}", org=src["org"], location=p.get("locationsText") or where,
                      posted=wd_posted(p.get("postedOn")))
        if budget > 0 and refused < 2 and worth_reading(title):
            budget -= 1
            try:
                info = polite_get(f"{api}{path}", headers=hdrs).json().get("jobPostingInfo") or {}
                if info.get("posted") is False:
                    continue
                it["text"] = adverts.with_schedule(text_of(info.get("jobDescription") or ""), info.get("timeType"))
                it["location"] = one_line(info.get("location") or it["location"], 120) + (" (Remote)" if "remote" in str(info.get("remoteType") or "").lower() else "")
                it["posted_at"] = iso(info.get("startDate")) or it["posted_at"]
                it["deadline"] = iso(info.get("endDate"))[:10]
            except requests.exceptions.ProxyError:
                raise
            except Exception:
                refused += 1                 # stop reading adverts once the site starts refusing
        out.append(it)
    if total and not out:
        raise RuntimeError("the site reported jobs but none could be read")
    src["_diag"] = f"listed {len(rows)} of {total} postings{stopped}"
    return f"https://{host}/{site}", out


def fetch_avature(src):
    """Avature career sites (Bloomberg): the public search pages, 12 results a page, one search per keyword."""
    base = src["base"].rstrip("/")
    seen, out = set(), []
    for q in src.get("searches", ["intern"]):
        for off in range(0, src.get("max_per_search", 300), 12):
            soup = BeautifulSoup(polite_get(f"{base}/SearchJobs/", params={"search": q, "jobOffset": off}).text, "html.parser")
            found = 0
            for a in soup.find_all("a", href=re.compile(r"/JobDetail/")):
                title = one_line(a.get_text(" "), 200)
                if not title or title.lower() in ("apply", "save", "apply now"):
                    continue
                href = urljoin(base + "/", a["href"]).split("?")[0]
                if href in seen:
                    continue
                seen.add(href)
                found += 1
                card = a
                while card.parent is not None and len({x["href"] for x in card.parent.find_all("a", href=re.compile(r"/JobDetail/"))}) <= 1:
                    card = card.parent
                lines = [l.strip() for l in card.get_text("\n").split("\n") if l.strip()]
                where = next((l for l in lines if l != title and l.upper() not in ("APPLY", "SAVE", "APPLY NOW") and len(l) < 90), "")
                out.append(new_item(src, title, href, org=src["org"], location=where))
            if not found:
                break
    budget = src.get("detail_limit", 80)
    for it in out:
        if budget > 0 and worth_reading(it["title"]):
            budget -= 1
            try:
                it["text"] = text_of(polite_get(it["url"]).text)[:9000]
            except requests.exceptions.ProxyError:
                raise
            except Exception:
                pass
    if not out:
        raise RuntimeError("search pages loaded but no jobs were found: the layout may have changed")
    src["_diag"] = f"listed {len(out)} postings"
    return f"{base}/SearchJobs/", out


def targeted(adapter):
    def fetch(src):
        return adapter(sys.modules[__name__], src)
    return fetch


FETCHERS = {"gradcracker": targeted(early_careers.gradcracker), "remote_worker": targeted(early_careers.remote_worker),
            "remote_feed": targeted(early_careers.remote_feed), "academictransfer": targeted(academictransfer.fetch), "jobbnorge": targeted(jobbnorge.fetch),
            "serpapi": targeted(serpapi.fetch), "targeted_rss": targeted(careers.rss), "career_index": targeted(careers.index),
            "career_cards": targeted(careers.cards), "inline_opening": targeted(careers.inline_opening),
            "funding_call": targeted(funding.fetch), "journalismfund": targeted(funding.journalismfund),
            "greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby, "arbeitnow": fetch_arbeitnow,
            "adzuna": fetch_adzuna, "reed": fetch_reed, "jooble": fetch_jooble, "jsearch": fetch_jsearch, "fantastic": fetch_fantastic, "workable_search": fetch_workable_search,
            "sitemap": fetch_sitemap, "creativeaccess": fetch_creativeaccess, "reliefweb": fetch_reliefweb,
            "smartrecruiters": fetch_smartrecruiters, "journoresources": fetch_journoresources, "w4mp": fetch_w4mp,
            "rss": fetch_feed, "page": fetch_page, "programmes": fetch_programmes, "remote": fetch_remote,
            "workday": fetch_workday, "avature": fetch_avature, "wp_json": fetch_wp_json,
            "workable": fetch_workable, "recruitee": fetch_recruitee, "personio": fetch_personio, "teamtailor": fetch_teamtailor,
            "bamboohr": fetch_bamboohr, "breezy": fetch_breezy, "jobtech": fetch_jobtech,
            "oracle_hcm": fetch_oracle_hcm, "themuse": fetch_themuse, "pinpoint": fetch_pinpoint}


# ======================================================================== sponsor registers (cached daily)
def cached_register(name, label, loader):
    CACHE.mkdir(exist_ok=True)
    f = CACHE / f"{name}_{NOW.strftime('%Y%m%d')}.txt"
    if f.exists():
        names = set(f.read_text().splitlines())
        health(label, "register", True, len(names))
        return names
    t = time.time()
    try:
        names = loader()
        names.discard("")
        for old in CACHE.glob(f"{name}_*.txt"):
            old.unlink()
        f.write_text("\n".join(sorted(names)))
        health(label, "register", True, len(names), ms=int((time.time() - t) * 1000))
        return names
    except Exception as e:
        health(label, "register", False, 0, e, ms=int((time.time() - t) * 1000))
        return set()


def load_uk():
    meta = polite_get("https://www.gov.uk/api/content/government/publications/register-of-licensed-sponsors-workers").json()
    csv_url = next(a["url"] for a in meta["details"]["attachments"] if a["url"].lower().endswith(".csv"))
    rows = csv.DictReader(io.StringIO(polite_get(csv_url).text))
    return {norm_org(r.get("Organisation Name", "")) for r in rows if "skilled worker" in (r.get("Route") or "").lower()}


NL_REGISTER_URL = "https://ind.nl/en/public-register-recognised-sponsors/public-register-work"


def load_nl():
    """IND public register (work and highly skilled migrants): organisation name + KvK number per row."""
    soup = BeautifulSoup(polite_get(NL_REGISTER_URL).text, "html.parser")
    names = set()
    tables = soup.find_all("table")
    if tables:
        best = max(tables, key=lambda t: len(t.find_all("tr")))
        names = {norm_org(tr.find(["td", "th"]).get_text(" ")) for tr in best.find_all("tr")[1:] if tr.find(["td", "th"])}
    if len(names) < 50:            # not a table: read "name / 8-digit KvK number" pairs from the text
        lines = [l.strip() for l in soup.get_text("\n").splitlines() if l.strip()]
        for i, line in enumerate(lines):
            m = re.match(r"^(.+?)\s+(\d{8})$", line)
            if m:
                names.add(norm_org(m.group(1)))
            elif re.fullmatch(r"\d{8}", line) and i:
                names.add(norm_org(lines[i - 1]))
    names.discard("")
    if len(names) < 50:
        raise RuntimeError("register not found on the page: the IND layout may have changed")
    return names


def on_register(org, names):
    k = norm_org(org)
    if not k or not names:
        return False
    if k in names:
        return True
    return len(k.split()) >= 2 and any(n.startswith(k + " ") for n in names)


# ======================================================================== pipeline
def load_previous():
    f = DATA / "opportunities.json"
    if not f.exists():
        return {}
    try:
        return {x["id"]: x for x in json.loads(f.read_text()).get("items", [])}
    except (ValueError, KeyError):
        return {}


def on_hour(src):
    """Is this one of the source's hours? hour_offset spreads slow sources over different hours."""
    every = int(src.get("every_hours", 1) or 1)
    return every <= 1 or (NOW.hour - int(src.get("hour_offset", 0) or 0)) % every == 0


def ran_lately(src, last_ran):
    """A source on a strict schedule (a daily API quota) that already ran within three quarters of its interval, for
    instance through a forced run, waits for its next turn instead of spending the quota twice."""
    when = last_ran.get(src["name"], "")
    try:
        ago = (NOW - dt.datetime.fromisoformat(when.replace("Z", "+00:00"))).total_seconds() / 3600
    except ValueError:
        return False
    return 0 <= ago < 0.75 * int(src.get("every_hours", 1) or 1)


def due(src):
    """Sources with every_hours > 1 run only on matching hours, to stay inside free API quotas."""
    return os.getenv("GOR_RUN_ALL") == "1" or on_hour(src)


SLOW_FIRST = {"workday": 3, "avature": 3, "reed": 2, "jsearch": 1, "programmes": 1, "wp_json": 1}


def timed_fetch(src):
    """One source's fetch, run in a worker thread. Errors come back as values so run() reports them in source order."""
    t = time.time()
    try:
        url, items = FETCHERS[src["kind"]](src)
        return url, items, int((time.time() - t) * 1000), None
    except BaseException as e:      # noqa: B902 (TimeUp included)
        return src.get("url", ""), [], int((time.time() - t) * 1000), e


REMOTE_TEXT_RX = re.compile(r"\b(fully remote|remote[- ]first|100% remote|work(ing)? (fully )?remotely|this is a remote (role|position|internship)|"
                            r"remote (internship|role|position) (open|available) to|can be done (fully )?remotely)\b", re.I)


def normalise(item, src, registers):
    cc, region, remote = geo.parse_location(item["location"], item.pop("default_country", "") or src.get("country", ""))
    remote = remote or bool(REMOTE_TEXT_RX.search((item.get("text") or "")[:2500]))
    if not src["key"].startswith("prog-") and not deep_link(item.get("url")) and not src.get("keep_all") and src["kind"] != "inline_opening":
        return False, "link goes to a homepage, not the opening"    # (a board kept whole keeps a link to the employer's careers page)
    item.update({"country": cc, "region": region, "remote": remote})
    if (src.get("part_time_hint") or item.pop("part_time_hint", False)) and not classifier.PT_RX.search(item.get("text") or ""):
        item["text"] = f"Listed as part-time by {src['name'].split(' (')[0]}.\n\n" + (item.get("text") or "")
    if not item.get("deadline"):
        dl = deadline_in((item.get("text") or "")[:6000])
        if dl:
            item["deadline"] = dl
    if not item["domain"]:
        item["domain"] = host_domain(item["url"]) if src["kind"] in ("rss", "page") else ""
    reg = registers.get(cc)
    names = src.get("register_name") or item["org"]
    item["on_register"] = bool(reg and any(on_register(n, reg) for n in (names if isinstance(names, list) else [names]) if n))
    item["register_label"] = {"GB": "On the UK licensed sponsor register", "NL": "On the Dutch IND recognised sponsor register"}.get(cc, "")
    keep, why = classifier.classify(item, src)
    if not keep:
        if not (src.get("keep_all") and "category" in item):
            return False, why
        for k, v in (("checks", []), ("signals", []), ("clauses", []), ("badge", "Check Description"), ("contradiction", False)):
            item.setdefault(k, v)            # a board kept whole ('keep_all'): its listing stays, with the advert's wording shown
    item["visa_pay"] = scoring.visa_pay(item, SET.get("visa_rules", {}))
    classifier.settle(item)
    focus.annotate(item, item.get("text") or "")
    if src.get("rotation") and not rotation.relevant(item) and not rotation.sponsored_field(item):
        return False, "outside the employer scan's subjects or locations"
    if src.get("focus_only") and not item["topics"]:
        return False, "outside data journalism, OSINT and related research"
    item["brand"] = bool(src.get("brand")) or PROFILE.is_brand(item.get("org") or "")
    item["fit"], item["fit_terms"], title_hit = PROFILE.match(item)
    keep, why = PROFILE.relevant(item, item["fit"], title_hit)
    if not keep and src.get("keep_all"):
        keep, why = True, ""                 # every listing on a board kept whole shows, ranked by its match score
    if not keep and not (src.get("focus_source") and focus.keep_as_targeted_lead(item, why)):
        if why == "needs a language you don't speak":
            for lang in item.get("langs") or []:
                if lang.lower() not in PROFILE.lang_ok:
                    LANG_DROPS[lang] = LANG_DROPS.get(lang, 0) + 1
        return False, why
    item["targeted_lead"] = bool(not keep and focus.reach_unverified(why))
    focus.bump_score(item)
    item["hours"] = PROFILE.hours_check(item)
    item["id"] = make_id(item["url"] or "", item["title"], item["org"])
    item["summary"] = one_line(item["text"], 240)
    return True, ""


# ======================================================================== job-board discovery
# discovery.json lists employers that fit your profile. For each, the radar tries likely board addresses on the common
# job-board platforms; boards that exist become regular sources, missing ones are not tried again for a month.
# Progress is kept in public/data/discovery_state.json, so each hourly run tries a new batch.
DISCOVERY_FILE = Path(os.getenv("GOR_DISCOVERY", HERE / "discovery.json"))
DISC_STATE_FILE = DATA / "discovery_state.json"
FOUND_FILE = DATA / "found_employers.json"       # employers seen hiring for relevant roles, added to the board search by themselves
_NORDIC = ["teamtailor", "greenhouse", "lever", "recruitee", "workable", "personio", "smartrecruiters"]
_DACH = ["personio", "greenhouse", "lever", "workable", "recruitee", "teamtailor", "smartrecruiters"]
_UK = ["greenhouse", "lever", "workable", "teamtailor", "pinpoint", "bamboohr", "ashby", "breezy", "smartrecruiters"]
DISC_PLATFORMS = {"NL": ["recruitee", "workable", "greenhouse", "lever", "teamtailor", "personio", "smartrecruiters"], "DE": _DACH, "AT": _DACH, "CH": _DACH,
                  "SE": _NORDIC, "NO": _NORDIC, "DK": _NORDIC, "FI": _NORDIC, "IS": _NORDIC, "EE": _NORDIC, "GB": _UK, "IE": _UK,
                  "*": ["greenhouse", "lever", "workable", "recruitee", "teamtailor", "ashby", "bamboohr", "personio", "smartrecruiters"]}
SLUG_STOP = {"the", "of", "and", "for", "ltd", "limited", "gmbh", "bv", "ab", "as", "sa", "plc", "inc", "llc", "ev", "e", "v"}
_DISC = None


def slug_guesses(org):
    """Likely board addresses for an employer: 'Tortoise Media' -> tortoisemedia, tortoise-media. Only distinctive ones,
    so a board that belongs to a different company with a short, common name isn't picked up by mistake."""
    import unicodedata
    plain = unicodedata.normalize("NFKD", re.sub(r"\(.*?\)", " ", org)).encode("ascii", "ignore").decode().lower()
    words = [w for w in re.findall(r"[a-z0-9]+", plain) if w not in SLUG_STOP]
    out = []
    for v in ("".join(words), "-".join(words)):
        if len(v) >= 5 and v not in out:
            out.append(v)
    return out


_FOUND_LOCK = threading.Lock()


def remember_employers(names, country, limit=1500):
    """Add employers to the board search for the next run. Agencies and names too short to look up safely are left out."""
    _, _, _, cfg = discovery()
    known = {re.sub(r"\W", "", e["org"].lower()) for e in cfg.get("employers", [])} | {re.sub(r"\W", "", s.get("org", "").lower()) for s in CFG.get("ats", [])}
    with _FOUND_LOCK:
        try:
            rows = json.loads(FOUND_FILE.read_text()).get("employers", []) if FOUND_FILE.exists() else []
        except ValueError:
            rows = []
        known |= {re.sub(r"\W", "", r["org"].lower()) for r in rows}
        added = 0
        for name in names:
            name = one_line(name, 80)
            key = re.sub(r"\W", "", name.lower())
            if len(key) < 5 or key in known or len(rows) >= limit or re.search(r"recruit|staffing|talent|resourc|agency|consultancy", name, re.I):
                continue
            known.add(key)
            rows.append({"org": name, "country": country, "added": NOW.strftime("%Y-%m-%d")})
            added += 1
        if added:
            DATA.mkdir(parents=True, exist_ok=True)
            FOUND_FILE.write_text(json.dumps({"employers": rows}, indent=0, ensure_ascii=False))
    return added


def _age_days(when):
    try:
        d = dt.datetime.fromisoformat(when.replace("Z", "+00:00"))
        d = d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
        return (NOW - d).total_seconds() / 86400
    except Exception:
        return 1e9


NAME_FILLER = {"ltd", "limited", "inc", "llc", "plc", "gmbh", "the", "company", "group", "media", "news", "europe", "european",
               "global", "international", "foundation", "online", "digital", "jobs", "careers", "team", "official", "org"}


def same_employer(a, b):
    """Does a board's own company name fit the employer we were looking for? The distinctive words must match, with at
    most one extra word on either side: 'Tortoise Media Ltd' fits 'Tortoise Media', 'Guardian Life Insurance' doesn't
    fit 'The Guardian'."""
    core = lambda x: {w for w in re.findall(r"[a-z0-9]+", (x or "").lower()) if len(w) >= 3 and w not in NAME_FILLER}
    ca, cb = core(a), core(b)
    flat_a, flat_b = re.sub(r"[^a-z0-9]", "", (a or "").lower()), re.sub(r"[^a-z0-9]", "", (b or "").lower())
    if not ca or not cb or not ca & cb:
        return len(flat_a) >= 4 and len(flat_b) >= 4 and (flat_a == flat_b or (min(len(flat_a), len(flat_b)) >= 6 and (flat_a in flat_b or flat_b in flat_a)))
    return len(ca - cb) <= 1 and len(cb - ca) <= 1


def discovery():
    """(working boards, boards to try this run, state, config), worked out once per run."""
    global _DISC
    if _DISC is not None:
        return _DISC
    if not DISCOVERY_FILE.exists():
        _DISC = ([], [], {}, {})
        return _DISC
    cfg = json.loads(DISCOVERY_FILE.read_text())
    sett = cfg.get("settings", {})
    try:
        state = json.loads(DISC_STATE_FILE.read_text()).get("boards", {}) if DISC_STATE_FILE.exists() else {}
    except Exception:
        state = {}
    try:
        known = {e["org"].lower() for e in cfg.get("employers", [])}
        found = json.loads(FOUND_FILE.read_text()).get("employers", []) if FOUND_FILE.exists() else []
        cfg["employers"] = cfg.get("employers", []) + [e for e in found if e["org"].lower() not in known]
    except (ValueError, KeyError, AttributeError):
        pass
    working, waiting, found_orgs = [], {}, set()
    for e in cfg.get("employers", []):
        org, cc = e["org"], e.get("country", "")
        plats = e.get("platforms") or DISC_PLATFORMS.get(cc) or DISC_PLATFORMS["*"]
        slugs = list(dict.fromkeys(list(e.get("slugs", [])) + slug_guesses(org)))[: sett.get("slugs_per_employer", 3)]
        for rank, slug in enumerate(slugs):
            for p in plats:
                cid, rec = f"{p}:{slug}", state.get(f"{p}:{slug}", {})
                every = sett.get("board_every_hours", 3)
                src = {"ats": p, "slug": slug, "org": org, "country": cc, "sponsor_history": bool(e.get("sponsor_history")),
                       "discovered": True, "key": f"disc-{p}-{slug}", "name": f"{org} ({p})", "kind": p, "detail_limit": 6,
                       "max_items": 200, "cid": cid, "every_hours": every, "hour_offset": int(hashlib.sha1(cid.encode()).hexdigest(), 16) % max(1, every)}
                if rec.get("status") == "ok":
                    working.append(src)
                    found_orgs.add(org)
                    continue
                status, age = rec.get("status"), _age_days(rec.get("checked", ""))
                retry = {"missing": sett.get("retry_missing_days", 30), "mismatch": sett.get("retry_missing_days", 30),
                         "empty": sett.get("retry_empty_days", 14), "error": 1}
                if not rec or age >= retry.get(status, 30):
                    waiting.setdefault(p, []).append((0 if not rec else 1, rank, src))
    # this run's batch: untested addresses and each employer's likeliest address first, spread across the platforms so the
    # parallel fetchers aren't all queued on one website; employers with a board already found are skipped
    for p in waiting:
        waiting[p] = [t for t in sorted(waiting[p], key=lambda t: (t[0], t[1])) if t[2]["org"] not in found_orgs]
    batch, limit, caps = [], sett.get("probe_per_run", 900), sett.get("platform_caps", {})
    for p, cap in caps.items():                        # platforms that throttle get only a few tries per run
        if p in waiting:
            waiting[p] = waiting[p][:cap]
    while len(batch) < limit and any(waiting.values()):
        for p in list(waiting):
            if waiting[p] and len(batch) < limit:
                t = waiting[p].pop(0)
                batch.append(dict(t[2], probe=True, kind="probe", platform=t[2]["kind"]))
    _DISC = (working, batch, state, cfg)
    return _DISC


def probe_failure(err):
    """A guessed address that didn't answer with jobs: 'missing' (no such board: tried again in a month) or 'error'
    (the platform had a problem: tried again tomorrow)."""
    code = getattr(getattr(err, "response", None), "status_code", 0)
    if isinstance(err, (NotABoard, ValueError, ET.ParseError)) or code in (400, 401, 403, 404, 410) \
            or "NameResolution" in repr(err) or "Name or service not known" in str(err):
        return "missing"
    return "error"


def verify_board(src, items):
    """'ok' when the board belongs to the employer we were looking for, 'mismatch' when it is another company's,
    'empty' when it exists but has no openings to judge by (looked at again in a fortnight)."""
    if not items:
        return "empty"
    names = {src.get("_board_name") or ""} | {i.get("org") for i in items if i.get("org") and i.get("org") != src["org"]}
    if src.get("platform") == "greenhouse":
        try:
            names.add(polite_get(f"https://boards-api.greenhouse.io/v1/boards/{src['slug']}", tries=1).json().get("name", ""))
        except (TimeUp, requests.exceptions.ProxyError):
            raise
        except Exception:
            pass
    names = {n for n in names if n}
    if names:
        return "ok" if any(same_employer(n, src["org"]) for n in names) else "mismatch"
    # platforms that don't name the company (Lever, Ashby, BambooHR): the adverts must name it, and one opening must be in
    # the employer's country or remote, so 'guardian' on Lever isn't taken for The Guardian
    words = [w for w in re.findall(r"[a-z0-9]+", src["org"].lower()) if len(w) >= 4 and w not in SLUG_STOP | {"media", "news", "group", "international"}]
    named = not words or any(re.search(r"\b(" + "|".join(map(re.escape, words)) + r")\b", f"{i.get('title') or ''} {i.get('text') or ''}", re.I)
                             for i in items)
    cc = src.get("country", "")
    placed = not cc or any(geo.parse_location(i.get("location") or "", "")[0] in (cc, "") or "remote" in (i.get("location") or "").lower()
                           for i in items)
    return "ok" if named and placed else "mismatch"


def fetch_probe(src):
    """Runs in a fetch thread: one guessed board address, checked before its jobs are used."""
    try:
        url, items = FETCHERS[src["platform"]](src)
    except (TimeUp, requests.exceptions.ProxyError):
        raise
    except Exception as e:
        src["_probe"], src["_probe_err"] = probe_failure(e), scrub(str(e))[:80]
        return "", []
    src["_probe"] = verify_board(src, items)
    return url, (items if src["_probe"] == "ok" else [])


FETCHERS["probe"] = fetch_probe
FETCHERS.update({"fourday": targeted(open_boards.fourday), "environmentjob": targeted(open_boards.environmentjob), "anywhere": targeted(open_boards.anywhere), "open_cards": targeted(open_boards.cards)})
FETCHERS.update({"wp_job_manager": fetch_wp_job_manager, "nhs_jobs": fetch_nhs_jobs, "amazon_jobs": fetch_amazon_jobs,
                 "google_careers": fetch_google_careers, "tiktok_careers": fetch_tiktok_careers, "un_careers": fetch_un_careers})


def build_sources():
    out = []
    for s in CFG.get("ats", []):
        out.append(dict(s, key=f"{s['ats']}-{s['slug']}", name=s["org"], kind=s["ats"]))
    for s in CFG.get("apis", []):
        out.append(dict(s, key=f"api-{s['type']}-{s.get('provider') or s.get('country', 'x')}", kind=s["type"]))
    for s in CFG.get("sites", []):
        out.append(dict(s, name=s.get("name") or s["org"], key=f"site-{s['type']}-" + re.sub(r"[^a-z0-9]+", "-", s["org"].lower()).strip("-"), kind=s["type"]))
    for s in CFG.get("feeds", []):
        out.append(dict(s, key="feed-" + re.sub(r"[^a-z0-9]+", "-", s["name"].lower()).strip("-"), kind=s.get("parser", "rss")))
    for s in CFG.get("pages", []):
        prefix = "prog-" if s.get("parser") == "programmes" else "page-"
        out.append(dict(s, key=prefix + re.sub(r"[^a-z0-9]+", "-", s["name"].lower()).strip("-"), kind=s.get("parser", "page")))
    working, batch, _, _ = discovery()
    out.extend(working + batch)
    # every source needs its own key: results, schedules and carried listings are all filed under it. The first source
    # keeps the plain key (so its listing history still matches); a later one with the same key gets its name added.
    seen = set()
    for s in out:
        if s["key"] in seen:
            s["key"] = s["key"] + "-" + re.sub(r"[^a-z0-9]+", "-", s.get("name", "").lower()).strip("-")
        seen.add(s["key"])
    return out


BOARD_KEYS = ("greenhouse-", "lever-", "ashby-", "workable-", "smartrecruiters-", "recruitee-", "personio-", "teamtailor-", "pinpoint-",
              "bamboohr-", "breezy-", "site-", "disc-")


def run():
    PAGE_TEXT.clear()
    previous = load_previous()
    registers = {}
    if SET.get("uk_register", True):
        registers["GB"] = cached_register("uk_register", "UK licensed sponsor register", load_uk)
    if SET.get("register_nl", True):
        registers["NL"] = cached_register("nl_register", "Dutch IND recognised sponsor register", load_nl)
    max_board = SET.get("max_per_board", 150)
    fresh, carry_keys, dropped = [], set(), {}
    try:                      # when each source last really ran (new sources, and ones put off for time, run at once)
        last_ran = {s["name"]: s.get("ran_at", "") for s in json.loads((DATA / "stats.json").read_text()).get("sources", [])}
    except (OSError, ValueError, AttributeError):
        last_ran = {}
    started, budget_s = time.time(), SET.get("fetch_budget_s", 1260)
    deadline = started + budget_s
    sources = build_sources()
    boards = rotation.Rotation(HERE / "boards.csv", DATA, sources, NOW, SET.get("boards_per_run", 0),
                               rotation.sponsor_index(registers, norm_org), SET.get("sponsor_boards_per_run", 0))
    sources += boards.select(previous)
    counts = {}
    for item in previous.values():
        key = item.get("source_key")
        counts[key] = counts.get(key, 0) + 1

    # 1. decide what runs this hour, then fetch those sources in parallel (slow career sites start first)
    plan = {}
    # GOR_FORCE: source types or keys to run now whatever their schedule (a manual run's "force" input), e.g. "jsearch,reed"
    forced = {x.strip().lower() for x in os.getenv("GOR_FORCE", "").split(",") if x.strip()}
    for src in sources:
        if src.get("enabled") is False:
            plan[src["key"]] = "off"
            continue
        if forced and ({src["kind"].lower(), src["key"].lower()} & forced):
            plan[src["key"]] = "run"
            continue
        never_ran = not counts.get(src["key"])
        ran_before = bool(last_ran.get(src["name"]))
        if (not due(src) and (ran_before or (src.get("discovered") and not src.get("probe")))) \
                or (src.get("strict_schedule") and not never_ran and (not on_hour(src) or ran_lately(src, last_ran))):
            plan[src["key"]] = "scheduled"
            continue
        plan[src["key"]] = "run"
    STOP.clear()
    _, disc_batch, disc_state, disc_cfg = discovery()
    disc_state = dict(disc_state)
    disc_tried = disc_found = disc_kept = disc_failed = 0
    pool = ThreadPoolExecutor(max_workers=int(SET.get("fetch_workers", 24)), thread_name_prefix="fetch")
    futures = {}
    for src in sorted((s for s in sources if plan[s["key"]] == "run"), key=lambda s: (not s.get("focus_source"), -SLOW_FIRST.get(s["kind"], 0))):
        futures[src["key"]] = pool.submit(timed_fetch, src)

    # 2. read the results in the configured order, so the output doesn't depend on which source finished first
    try:
        for src in sources:
            n = counts.get(src["key"], 0)
            state = plan[src["key"]]
            if state == "off":
                health(src["name"], src["kind"], True, 0, src.get("off_reason", "switched off in sources.json"), status="off")
                continue
            if state == "scheduled":
                carry_keys.add(src["key"])
                if src.get("discovered") and not n:
                    continue
                health(src["name"], src["kind"], True, n, f"runs every {src['every_hours']}h; kept {n} from the last run", status="scheduled",
                       ran_at=last_ran.get(src["name"], ""))
                continue
            try:
                url, items, ms, err = futures[src["key"]].result(timeout=max(0.0, deadline - time.time()))
            except FuturesTimeout:
                err, url, items, ms = TimeUp(), "", [], 0
            if src.get("rotation") and err is not None:
                if not isinstance(err, TimeUp):
                    boards.record(src, False)
                continue
            if src.get("probe"):
                if isinstance(err, (TimeUp, requests.exceptions.ProxyError)):
                    continue                     # not tried after all: stays in the queue for the next run
                outcome = probe_failure(err) if err is not None else src.get("_probe", "ok")
                disc_state[src["cid"]] = {"status": outcome, "checked": NOW.strftime("%Y-%m-%d"), "org": src["org"], "jobs": len(items)}
                if outcome == "error":
                    disc_state[src["cid"]]["why"] = src.get("_probe_err") or scrub(str(err))[:80]
                disc_tried += 1
                if outcome != "ok":
                    continue
                disc_found += 1
                src["kind"] = src["platform"]   # from here on it is an ordinary board
            if src.get("discovered") and err is not None and not isinstance(err, (TimeUp, requests.exceptions.ProxyError)):
                carry_keys.add(src["key"])       # a found board that failed this time: its listings are kept, quietly
                disc_failed += 1
                continue
            if isinstance(err, TimeUp):          # the run must finish and publish inside the job's time limit
                carry_keys.add(src["key"])
                health(src["name"], src["kind"], True, n, f"put off to the next run to keep this one inside its time limit; kept {n}",
                       status="scheduled", ran_at="")
                continue
            if isinstance(err, NotConfigured):   # optional source without a key
                health(src["name"], src["kind"], True, 0, str(err), status="disabled")
                continue
            if isinstance(err, requests.exceptions.ProxyError):
                health(src["name"], src["kind"], False, 0, err, ms=ms, url=src.get("url", ""))
                carry_keys.add(src["key"])
                continue
            if err is not None:
                health(src["name"], src["kind"], False, 0, err, ms=ms, url=src.get("url", ""))
                carry_keys.add(src["key"])
                continue
            kept_here, why_here = 0, {}
            items.sort(key=lambda x: x.get("posted_at") or "", reverse=True)
            for it in items:
                if not it["title"] or not it["url"]:
                    continue
                keep, why = normalise(it, src, registers)
                if not keep:
                    dropped[why] = dropped.get(why, 0) + 1
                    why_here[why] = why_here.get(why, 0) + 1
                    continue
                if kept_here >= src.get("max_items", max_board):
                    dropped["over per-source cap"] = dropped.get("over per-source cap", 0) + 1
                    continue
                if src.get("rotation"):
                    it["checked_open_at"] = NOW_ISO
                fresh.append(it)
                kept_here += 1
            if src.get("rotation"):
                boards.record(src, True, kept_here)
                continue
            diag = src.pop("_diag", "")
            if items and not kept_here and why_here:       # say why a source that answered shows nothing
                top = sorted(why_here.items(), key=lambda kv: -kv[1])[:3]
                diag = "; ".join(x for x in (diag, f"none of its {len(items)} listings fit: " + ", ".join(f"{w} ({n})" for w, n in top)) if x)
            if src.get("discovered"):
                disc_kept += kept_here
                if not kept_here:
                    continue                     # boards with nothing for you stay out of the source list
            if n >= 20 and kept_here < 0.3 * n:  # a source that suddenly returns far fewer listings has probably half-failed
                carry_keys.add(src["key"])
                diag = "; ".join(x for x in (diag, f"returned far fewer listings than last run ({kept_here} against {n}), so last run's are kept too") if x)
            health(src["name"], src["kind"], True, kept_here, diag, ms=ms, url=url)
    finally:
        STOP.set()                               # anything still fetching stops at its next request
        pool.shutdown(wait=False, cancel_futures=True)
    if disc_cfg:
        DATA.mkdir(parents=True, exist_ok=True)
        DISC_STATE_FILE.write_text(json.dumps({"boards": dict(sorted(disc_state.items()))}, indent=0, ensure_ascii=False))
        ok_boards = sorted({v["org"] for v in disc_state.values() if v.get("status") == "ok"})
        employers = len(disc_cfg.get("employers", []))
        untried = sum(1 for e in disc_cfg.get("employers", []) if e["org"] not in ok_boards
                      and not any(v.get("org") == e["org"] for v in disc_state.values()))
        health("Job-board discovery", "discovery", True, disc_kept,
               f"boards found for {len(ok_boards)} of {employers} employers; this run tried {disc_tried} addresses and found {disc_found} "
               f"new boards; {untried} employers not tried yet" + (f"; {disc_failed} found boards failed this time (listings kept)" if disc_failed else ""))

    # de-duplicate: same canonical URL, or same title + organisation + city
    seen_url, seen_sig, items = set(), set(), []
    for it in sorted(fresh, key=evidence_priority, reverse=True):
        city = (it["location"].split(",")[0].split("/")[0].strip().lower()) if it["location"] else ""
        sig = make_id(it["title"], norm_org(it["org"]), city)
        if it["url"] in seen_url or sig in seen_sig:
            dropped["duplicate"] = dropped.get("duplicate", 0) + 1
            continue
        seen_url.add(it["url"])
        seen_sig.add(sig)
        items.append(it)

    # carry forward: first_seen_at; listings from sources that failed or weren't due this hour;
    # feed/page listings persist until pruned (feeds only show the latest items)
    by_id = {it["id"]: it for it in items}
    active_indexes = {src["key"] for src in sources if src.get("active_index")}
    recheck = {src["key"]: (NOW - dt.timedelta(days=float(src["recheck_days"]))).isoformat(timespec="seconds").replace("+00:00", "Z")
               for src in sources if src.get("recheck_days")}
    carry_days = {src["key"]: (NOW - dt.timedelta(days=int(src["carry_days"]))).isoformat(timespec="seconds").replace("+00:00", "Z")
                  for src in sources if src.get("carry_days")}
    off_keys = {src["key"] for src in sources if src.get("enabled") is False}
    seen_first = {}                              # by address too: a better-read employer name changes the id, not the advert
    for p in previous.values():
        if p.get("url") and p.get("first_seen_at"):
            seen_first[p["url"]] = min(p["first_seen_at"], seen_first.get(p["url"], "9999"))
    for it in items:
        it["first_seen_at"] = previous.get(it["id"], {}).get("first_seen_at") or seen_first.get(it["url"]) or NOW_ISO
    for pid, p in previous.items():
        if pid in by_id or p.get("source_key", "").startswith("preview-"):
            continue
        if (p.get("url") or "").startswith("https://www.google.com/search"):
            dropped["no official link (Google Jobs search)"] = dropped.get("no official link (Google Jobs search)", 0) + 1
            continue
        if p.get("url") in seen_url:                 # read again this run, under a corrected title or employer
            continue
        if "jobs.ac.uk/" in (p.get("url") or "") and not p.get("deadline"):
            # every live jobs.ac.uk card gives a closing date, so an old copy without one can't be shown to be open
            dropped["jobs.ac.uk advert no longer listed"] = dropped.get("jobs.ac.uk advert no longer listed", 0) + 1
            continue
        if p.get("source_key") in off_keys:          # a source switched off takes its listings with it
            dropped["source switched off"] = dropped.get("source switched off", 0) + 1
            continue
        if (p.get("source_key") or "").startswith("board-"):
            if boards.carry(p, NOW) and p.get("url") not in seen_url:
                items.append(p)
            continue
        kind = p.get("source_key", "").split("-")[0]
        if p.get("source_key") in carry_keys or (kind in ("feed", "page") and p.get("source_key") not in active_indexes):
            items.append(p)
        elif p.get("source_key") in carry_days and ((p.get("posted_at") or p.get("first_seen_at") or "") >= carry_days[p["source_key"]]
                                                    or (p.get("checked_open_at") or "") >= recheck.get(p["source_key"], "\uffff")):
            items.append(p)      # a search that rotates its queries (JSearch): missing today means not searched for today, not closed
        # board/API listings missing from a successful fetch were closed by the employer: dropped

    items = rescore_carried(items, dropped)

    cutoff = (NOW - dt.timedelta(days=SET.get("prune_days", 30))).isoformat(timespec="seconds").replace("+00:00", "Z")
    today = NOW.strftime("%Y-%m-%d")
    kept = []
    for it in items:
        when = it.get("posted_at") or it.get("first_seen_at") or NOW_ISO
        key = it.get("source_key", "")
        if (it.get("checked_open_at") or "") >= recheck.get(key, "\uffff"):
            when = max(when, it["checked_open_at"])   # posted months ago, but confirmed still open this week
        board = key in boards.keys or key.startswith(BOARD_KEYS) or (key in active_indexes and key not in carry_keys)
        if board and stale_advert(it, today):
            dropped["advert is months old with no future deadline"] = dropped.get("advert is months old with no future deadline", 0) + 1
        elif when < cutoff and not board and not it.get("source_key", "").startswith("prog-"):     # programme pages are re-read daily
            dropped["older than 30 days"] = dropped.get("older than 30 days", 0) + 1
        elif it.get("deadline") and it["deadline"] < today:
            dropped["deadline passed"] = dropped.get("deadline passed", 0) + 1
        else:
            kept.append(it)
    kept.sort(key=lambda x: (x.get("posted_at") or x.get("first_seen_at") or ""), reverse=True)
    kept = kept[: SET.get("max_total", 6000)]
    live_ids = {it["id"] for it in kept}
    kept = collapse(kept, dropped)
    new_count = sum(1 for it in kept if it["id"] not in previous)
    write_outputs(kept, new_count, dropped, boards.save())
    archive_closed(previous, live_ids)
    watch()
    return 0


# ======================================================================== "Coming up": archive and watchlist
OPEN_RX = re.compile(r"applications? (are |is )?(now )?open|apply now|now accepting applications|accepting applications|"
                     r"application (window|period) (is )?open|deadline( for applications)?( is)?:? \d{1,2}", re.I)
CLOSED_RX = re.compile(r"applications? (are |is |have )?(now )?(closed|close[sd]? for)|not (currently )?(open|recruiting|accepting)|"
                       r"(will|is expected to) (re)?open|opens? (in|on|again)|next (round|intake|call)|no (current )?vacancies", re.I)


BADGE_RANK = {"Verified": 0, "Likely": 1, "Check Description": 2}


PLACE_TAIL = re.compile(r"\s+[-–|]\s+.*$|\s*\((?=[^)]*(,|\b(19|20)\d\d\b|summer|winter|spring|autumn|remote|london|new york)).*?\)\s*", re.I)
QUALIFIERS = re.compile(r"\b(19|20)\d\d\b|\b(summer|winter|spring|autumn|fall)\b|\blevel \d\b|\bscqf \d+\b|\bfixed[- ]term\b|\bmaternity cover\b", re.I)


def evidence_priority(item):
    status = (item.get("sponsorship") or {}).get("status")
    hours = (item.get("hours") or {}).get("status")
    return (status in {"unavailable", "existing-rights", "conflicting"}, status == "offered",
            item.get("student_hours_stated") is True or hours == "full", hours == "check")


def title_key(title):
    t = PLACE_TAIL.sub(" ", title or "")
    t = QUALIFIERS.sub(" ", t)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t.lower())).strip()


def link_key(url):
    p = urlparse(url or "")
    host = p.netloc.lower().removeprefix("www.")
    path = (p.path or "/").rstrip("/").lower()
    if host == PA_VACANCY_HOST and PA_VACANCY_ID.fullmatch(p.fragment):
        path = p.fragment.rstrip("/")
    if host.endswith(".myworkdayjobs.com"):
        path = re.sub(r"^/[a-z]{2}(?:-[a-z]{2})?/", "/", path)
    if host in {"careers.wbd.com", "warnerbros.wd5.myworkdayjobs.com"}:
        req = re.search(r"(?:wameglobalr|_r)(\d+)", path)
        if req:
            return ("careers.wbd.com", f"/requisition/{req[1]}", "")
    return (host, path, p.query)


def collapse(items, dropped):
    """One row per opening: the same role at the same organisation posted in several places (Reach 'Reporter' x 6, BBC
    apprenticeships by city), the same link from two sources, or one title that contains the other ('FT Sir Samuel
    Brittan Fellowship' / 'Sir Samuel Brittan Fellowship') become one row that lists every place and link."""
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        parent[find(i)] = find(j)

    by_key, by_link, by_org = {}, {}, {}
    for i, it in enumerate(items):
        org = norm_org(it.get("org", ""))
        tk = title_key(it["title"])
        if org and tk:
            if (tk, org) in by_key:
                union(i, by_key[(tk, org)])
            else:
                by_key[(tk, org)] = i
            by_org.setdefault(org, []).append((i, set(tk.split())))
        # the same link, counting the employer's own page a job board points to (NCTJ's copy of an FT job and the FT's own)
        for lk in [link_key(it.get("url"))] + ([link_key(it["apply_url"])] if it.get("apply_url") else []):
            if lk[1] not in ("", "/"):
                if lk in by_link:
                    union(i, by_link[lk])
                else:
                    by_link[lk] = i
    for org, lst in by_org.items():
        if len(lst) > 60:
            continue
        for a in range(len(lst)):
            for b in range(a + 1, len(lst)):
                (i, wi), (j, wj) = lst[a], lst[b]
                small, big = (wi, wj) if len(wi) <= len(wj) else (wj, wi)
                if len(small) >= 3 and small <= big:
                    union(i, j)
    groups, order = {}, []
    for i, it in enumerate(items):
        r = find(i)
        if r not in groups:
            groups[r] = []
            order.append(r)
        groups[r].append(it)
    out = []
    for r in order:
        g = groups[r]
        for x in g:
            x.pop("variants", None)
            x.pop("also", None)
        if len(g) > 1:
            g.sort(key=lambda x: ((x.get("sponsorship") or {}).get("status") != "offered",
                                  not (x.get("student_hours_stated") or (x.get("hours") or {}).get("status") == "full"),
                                  BADGE_RANK.get(x.get("badge"), 3), not x.get("source_key", "").startswith("prog-"),
                                  -(x.get("fit") or 0), x.get("posted_at") or ""))
            rep, seen = g[0], set()
            rep["variants"] = []
            for x in g:
                where = x.get("location") or x.get("country") or ""
                if (where, x["url"]) not in seen:
                    seen.add((where, x["url"]))
                    rep["variants"].append({"location": where, "url": x["url"]})
            rep["variants"] = rep["variants"][:15]
            rep["also"] = len(rep["variants"]) - 1
            if not rep["also"]:
                rep.pop("variants")
                rep.pop("also")
            dropped["same opening listed twice"] = dropped.get("same opening listed twice", 0) + len(g) - 1
        out.append(g[0])
    return out


def stale_advert(it, today):
    """An employer's board can leave an advert up for years. One posted long ago counts as open only when it has a future
    deadline or its title names this year or a later one ('Research Intern, Summer 2027')."""
    posted = (it.get("posted_at") or "")[:10]
    if not posted or it.get("category") == "fellowship" or (it.get("deadline") or "") >= today:
        return False
    if any(int(y) >= int(today[:4]) for y in re.findall(r"\b(20\d\d)\b", it.get("title") or "")):
        return False
    limit = SET.get("stale_days", {}).get(it.get("category"), SET.get("stale_days", {}).get("job", 150))
    return posted < (dt.date.fromisoformat(today) - dt.timedelta(days=limit)).isoformat()


def archive_closed(previous, live):
    """Listings that closed or expired go into an archive, so recurring schemes show when they last opened."""
    f = DATA / "archive.json"
    try:
        arch = json.loads(f.read_text()) if f.exists() else {"items": []}
    except ValueError:
        arch = {"items": []}
    seen = {(norm_org(a.get("org", "")), a.get("title", "").lower()): a for a in arch["items"]}
    today = NOW.strftime("%Y-%m-%d")
    for pid, p in previous.items():
        if pid in live or p.get("source_key", "").startswith("preview-"):
            continue
        k = (norm_org(p.get("org", "")), p.get("title", "").lower())
        rec = seen.get(k) or {"title": p.get("title"), "org": p.get("org"), "category": p.get("category"), "fellowship": p.get("fellowship"),
                              "country": p.get("country"), "url": p.get("url"), "first_seen": (p.get("first_seen_at") or "")[:10]}
        rec["last_seen"] = today
        rec["fit"] = p.get("fit")
        seen[k] = rec
    items = sorted(seen.values(), key=lambda a: a.get("last_seen", ""), reverse=True)[:3000]
    f.write_text(json.dumps({"updated_at": NOW_ISO, "items": items}, ensure_ascii=False, separators=(",", ":")))


def watch():
    """Visa pages and recurring programmes, checked once a day (every run when GOR_RUN_ALL=1)."""
    cfg_file = Path(os.getenv("GOR_WATCHLIST", HERE / "watchlist.json"))
    if not cfg_file.exists():
        return
    cfg = json.loads(cfg_file.read_text())
    out_file = DATA / "watchlist.json"
    try:
        prev = json.loads(out_file.read_text()) if out_file.exists() else {}
    except ValueError:
        prev = {}
    last = prev.get("checked_at", "")
    every = int(cfg.get("every_hours", 24))
    if last and os.getenv("GOR_RUN_ALL") != "1" and NOW - dt.datetime.fromisoformat(last.replace("Z", "+00:00")) < dt.timedelta(hours=every - 0.5):
        return
    prev_by_name = {x.get("name"): x for x in prev.get("visa", []) + prev.get("programmes", [])}

    def page_check(entry):
        rec = dict(entry, checked_at=NOW_ISO)
        old = prev_by_name.get(entry["name"], {})
        try:
            if entry.get("govuk"):
                j = polite_get("https://www.gov.uk/api/content" + entry["govuk"]).json()
                hist = (j.get("details") or {}).get("change_history") or []
                rec.update(url="https://www.gov.uk" + entry["govuk"], title=j.get("title", entry["name"]),
                           updated_at=j.get("public_updated_at", ""), note=one_line((hist[0] if hist else {}).get("note", "") or
                                                                                    (j.get("details") or {}).get("change_note", ""), 220), status="ok")
                rec["changed_at"] = rec["updated_at"]
                return rec
            text = page_text(entry["url"])
            digest = hashlib.sha1(re.sub(r"\s+", " ", text)[:20000].encode()).hexdigest()
            rec["hash"] = digest
            rec["changed_at"] = old.get("changed_at", "") if old.get("hash") == digest else (NOW_ISO if old.get("hash") else "")
            if entry.get("kind") == "visa":
                o, c = OPEN_RX.search(text), CLOSED_RX.search(text)
                rec["status"] = "ok"
            else:
                rec.update(programme_status(text))
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            rec.update(status="error", error=scrub(e)[:160], changed_at=old.get("changed_at", ""))
            if old.get("hash"):
                rec["hash"] = old["hash"]
        return rec

    result = {"checked_at": NOW_ISO, "visa": [], "programmes": []}
    for e in cfg.get("visa", []):
        result["visa"].append(page_check(dict(e, kind="visa")))
    for e in cfg.get("programmes", []):
        result["programmes"].append(page_check(e))
    out_file.write_text(json.dumps(result, ensure_ascii=False, indent=1))
    ok = sum(1 for x in result["visa"] + result["programmes"] if x.get("status") != "error")
    print(f"watchlist: {ok}/{len(result['visa']) + len(result['programmes'])} pages checked")


def same_site(a, b):
    host = lambda u: urlparse(u or "").netloc.lower().removeprefix("www.")
    return bool(host(a)) and host(a) == host(b)


def keep_apply_url(it, src):
    """An employer's own link is only ever set by Reed (externalUrl) or by a job board page read for it (official_links),
    and never sits on the board's own site. Anything else came from an earlier merge that lent one posting's link to
    another, and goes."""
    a = it.get("apply_url")
    if a and (same_site(a, it.get("url")) or not (src.get("type") == "reed" or src.get("official_links"))):
        it.pop("apply_url", None)


def rescore_carried(items, dropped):
    """Listings carried over from earlier runs get today's profile score, gate and visa check, using their stored description."""
    shards, kept = {}, []
    sources = {src["key"]: src for src in build_sources()}
    cats = {key: src.get("category", "job") for key, src in sources.items()}
    must = {key: src["title_must"] for key, src in sources.items() if src.get("title_must")}
    for it in items:
        if "text" in it:           # fetched this run: already scored in normalise()
            kept.append(it)
            continue
        key = it.get("source_key", "")
        keep_apply_url(it, sources.get(key, {}))
        if key not in shards:
            f = DETAILS / f"{key}.json"
            try:
                shards[key] = json.loads(f.read_text()) if f.exists() else {}
            except ValueError:
                shards[key] = {}
        if key in must and not re.search(must[key], it.get("title", ""), re.I):
            dropped["not a vacancy (news, event or call for papers)"] = dropped.get("not a vacancy (news, event or call for papers)", 0) + 1
            continue
        text = (shards[key].get(it["id"]) or {}).get("text") or it.get("summary", "")
        if key.startswith(("feed-", "page-")) and key in cats and it.get("category") in ("phd", "job"):
            it["category"] = classifier.category_of(it["title"], cats[key])      # today's rules (a staff job is not a PhD)
        keep_all = bool(sources.get(key, {}).get("keep_all"))
        if not classifier.enrich(it, text) and not keep_all:
            dropped["advert rules out sponsorship"] = dropped.get("advert rules out sponsorship", 0) + 1
            continue
        it["visa_pay"] = scoring.visa_pay(it, SET.get("visa_rules", {}))
        focus.annotate(it, text)
        if sources.get(key, {}).get("focus_only") and not it["topics"]:
            dropped["outside data journalism, OSINT and related research"] = dropped.get("outside data journalism, OSINT and related research", 0) + 1
            continue
        it["brand"] = it.get("brand") or PROFILE.is_brand(it.get("org") or "")
        probe = dict(it, text=text)
        it["fit"], it["fit_terms"], title_hit = PROFILE.match(probe)
        ok, why = PROFILE.relevant(probe, it["fit"], title_hit)
        it["long_shot"] = bool(probe.get("long_shot"))
        it["on_register"] = bool(it.get("on_register") or any("sponsor register" in c for c in it.get("checks") or []))
        it["hours"] = PROFILE.hours_check(it)
        if keep_all and not ok:
            ok, why = True, ""
        if ok or (sources.get(key, {}).get("focus_source") and focus.keep_as_targeted_lead(it, why)):
            it["targeted_lead"] = bool(not ok and focus.reach_unverified(why))
            focus.bump_score(it)
            kept.append(it)
        else:
            dropped[why] = dropped.get(why, 0) + 1
    return kept


PUBLIC_FIELDS = ("checked_open_at", "id", "title", "org", "category", "fellowship", "intl", "checks", "field", "role", "langs", "visa_route", "grad_only", "brand", "contradiction",
                 "variants", "also", "evidence", "hours", "location", "country", "region", "remote", "badge", "signals",
                 "clauses", "salary", "visa_pay", "fit", "fit_terms", "posted_at", "first_seen_at", "deadline", "url", "source",
                 "source_key", "summary", "domain", "team", "topics", "sponsorship", "student_hours_stated", "student_work_restriction",
                 "targeted_lead", "apply_url", "long_shot", "pathway", "application_checks", "on_register")


def write_outputs(items, new_count, dropped, board_scan=None):
    DATA.mkdir(parents=True, exist_ok=True)
    DETAILS.mkdir(parents=True, exist_ok=True)
    max_chars = SET.get("max_detail_chars", 5000)

    # full descriptions, sharded by source; only rewritten when they change
    shards, carried = {}, {i["id"] for i in items if not i.get("text")}
    for it in items:
        if it.get("text"):
            entry = {"text": it["text"][:max_chars]}
            if "apply_url" in it:            # '' too: Reed read it and the job is applied for on Reed itself
                entry["apply_url"] = it["apply_url"] or ""
            shards.setdefault(it["source_key"], {})[it["id"]] = entry
    old_details = {p.stem for p in DETAILS.glob("*.json")}
    for key, content in shards.items():
        f = DETAILS / f"{key}.json"
        if f.exists() and carried:
            try:
                for k, v in json.loads(f.read_text()).items():
                    if k in carried and k not in content:
                        content[k] = v
            except ValueError:
                pass
        payload = json.dumps(content, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        if not f.exists() or f.read_text() != payload:
            f.write_text(payload)
        old_details.discard(key)
    live_keys = {i["source_key"] for i in items}
    for stale in old_details:
        if stale not in live_keys:
            (DETAILS / f"{stale}.json").unlink()

    public = [{k: it.get(k) for k in PUBLIC_FIELDS} for it in items]
    (DATA / "opportunities.json").write_text(json.dumps({"generated_at": NOW_ISO, "count": len(public), "profile": PROFILE.data.get("name", ""),
                                                        "items": public}, ensure_ascii=False, separators=(",", ":")))

    def count(fn):
        out = {}
        for it in items:
            v = fn(it) or "Unknown"
            out[v] = out.get(v, 0) + 1
        return dict(sorted(out.items(), key=lambda x: -x[1]))

    prev_stats = {}
    if (DATA / "stats.json").exists():
        try:
            prev_stats = json.loads((DATA / "stats.json").read_text())
        except ValueError:
            pass
    run = {"at": NOW_ISO, "seconds": round(time.time() - T0, 1), "total": len(items), "new": new_count,
           "failed_sources": sum(1 for h in HEALTH if not h["ok"])}
    stats = {
        "board_scan": board_scan or {},
        "generated_at": NOW_ISO, "run_seconds": run["seconds"], "total": len(items), "new_this_run": new_count,
        "by_category": count(lambda i: i.get("category")), "by_region": count(lambda i: i.get("region")),
        "by_field": count(lambda i: i.get("field")), "by_role": count(lambda i: i.get("role")), "by_badge": count(lambda i: i.get("badge")),
        "by_visa_pay": count(lambda i: (i.get("visa_pay") or {}).get("status")),
        "strong_matches": sum(1 for i in items if (i.get("fit") or 0) >= 60),
        "remote": sum(1 for it in items if it.get("remote")), "with_salary": sum(1 for it in items if it.get("salary")),
        "dropped": dropped, "dropped_languages": dict(sorted(LANG_DROPS.items(), key=lambda x: -x[1])), "sources": HEALTH, "history": ([run] + prev_stats.get("history", []))[:48],
    }
    (DATA / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1))

    od = json.loads(OUTREACH_SRC.read_text())
    for f in od["fields"]:
        assert f["name"] in classifier.FIELDS, f["name"]
        for t in f["templates"]:
            assert "{{Role}}" in t["body"] or "{{Organization}}" in t["body"], t["name"]
    (DATA / "outreach_directory.json").write_text(json.dumps(od, ensure_ascii=False, indent=1))

    newest = sorted(items, key=lambda i: i.get("first_seen_at") or "", reverse=True)
    write_rss(DATA / "feed.xml", "GlobalOpp Radar: newest listings", newest[:150])
    write_rss(DATA / "feed-best-matches.xml", "GlobalOpp Radar: strong matches for you", [i for i in newest if (i.get("fit") or 0) >= 60][:100])
    print(f"\n{len(items)} listings ({new_count} new) in {run['seconds']}s; "
          f"{sum(1 for h in HEALTH if h['ok'])}/{len(HEALTH)} sources ok; dropped {dropped}")


def write_rss(path, title, items):
    site = os.getenv("GOR_SITE_URL") or SET.get("site_url", "")
    parts = [f'<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel><title>{xml_escape(title)}</title>',
             f"<link>{xml_escape(site or 'https://github.com')}</link><description>Visa-sponsored jobs, internships and funded PhDs, updated hourly.</description>",
             f"<lastBuildDate>{NOW.strftime('%a, %d %b %Y %H:%M:%S +0000')}</lastBuildDate>"]
    for it in items:
        when = dt.datetime.fromisoformat((it.get("first_seen_at") or NOW_ISO).replace("Z", "+00:00"))
        vp = (it.get("visa_pay") or {}).get("label", "")
        desc = " · ".join(x for x in [it.get("org"), it.get("location"), it.get("salary"), it.get("badge"), vp,
                                      f"Match {it['fit']}" if it.get("fit") is not None else ""] if x)
        parts.append(f"<item><title>{xml_escape(it['title'] + (' at ' + it['org'] if it.get('org') else ''))}</title><link>{xml_escape(it.get('url', ''))}</link>"
                     f"<guid isPermaLink=\"false\">{it['id']}</guid><pubDate>{when.strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate>"
                     f"<description>{xml_escape(desc)}</description></item>")
    parts.append("</channel></rss>")
    path.write_text("".join(parts))


if __name__ == "__main__":
    sys.exit(run())
