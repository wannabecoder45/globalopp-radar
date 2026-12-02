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
import time
import urllib.robotparser
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse
from xml.sax.saxutils import escape as xml_escape

import requests
from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import classifier  # noqa: E402
import geo  # noqa: E402
import scoring  # noqa: E402
import targeting  # noqa: E402
import expansion  # noqa: E402
import bulk_boards  # noqa: E402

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
_last_hit = {}


class NotConfigured(Exception):
    """An optional source that needs a key the owner hasn't added. Reported as 'needs a key', not as a failure."""


# ======================================================================== http
def polite(method, url, tries=3, **kw):
    """GET/POST with a per-host delay and exponential backoff on 429/5xx."""
    host = urlparse(url).netloc
    wait = SET.get("request_delay_s", 0.6) - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    last = None
    send = S.post if method == "POST" else S.get
    for attempt in range(tries):
        try:
            r = send(url, timeout=30, **kw)
            _last_hit[host] = time.time()
            if r.status_code == 429 or r.status_code >= 500:
                retry = r.headers.get("Retry-After", "")
                time.sleep(min(int(retry), 60) if retry.isdigit() else 2 ** attempt * 2)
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


SECRET_ENV = ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "REED_API_KEY", "JOOBLE_API_KEY", "RAPIDAPI_KEY")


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
            if r.status_code not in (200, 404):
                return False
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException:
            return False
        _robots[base] = rp
    return _robots[base].can_fetch(S.headers["User-Agent"], url)


def health(name, kind, ok, count=0, error="", ms=0, url="", status=None):
    err, url = scrub(error), scrub(url)
    if "ProxyError" in err or "Tunnel connection failed" in err:
        err = "network blocked"
    elif "404" in err:
        err = "HTTP 404: board or page not found (check the slug or URL)"
    elif "429" in err:
        err = "HTTP 429: rate limited"
    elif "401" in err or "403" in err:
        err = "HTTP 401/403: refused (check the API key)" if kind in ("adzuna", "reed", "jooble", "jsearch") else "HTTP 403: refused"
    HEALTH.append({"name": name, "type": kind, "ok": ok, "status": status or ("ok" if ok else "failed"), "count": count,
                   "error": err[:180], "ms": ms, "url": url})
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


def canonical(url):
    if not url:
        return ""
    p = urlparse(url.strip())
    # drop tracking parameters only; ids such as ?ref=ENG422 or ?gh_jid=123 identify the listing
    q = [(k, v) for k, v in parse_qsl(p.query) if not re.match(r"(utm_|gh_src$|lever-(source|origin)|fbclid$|gclid$|mc_cid$|mc_eid$)", k, re.I)]
    return urlunparse(((p.scheme or "https").lower(), p.netloc.lower(), p.path.rstrip("/") or "/", "", urlencode(q), ""))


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
            jobs = polite_get(url, tries=1 if src.get("key","").startswith("bulk-") else 2).json().get("jobs", [])
            return url, [new_item(src, j.get("title"), j.get("absolute_url"), location=(j.get("location") or {}).get("name", ""),
                                  text=text_of(j.get("content", "")), posted=j.get("first_published") or j.get("updated_at"),
                                  team=", ".join(d.get("name", "") for d in (j.get("departments") or [])[:2])) for j in jobs]
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            if "429" in str(e): raise
            first = first or e
    raise first


def fetch_lever(src):
    last = None
    for h in ("https://api.lever.co", "https://api.eu.lever.co"):
        url = f"{h}/v0/postings/{src['slug']}?mode=json"
        try:
            data = polite_get(url, tries=1 if src.get("key","").startswith("bulk-") else 2).json()
            out = []
            for j in data:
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
                out.append(new_item(src, j.get("text"), j.get("hostedUrl"), location=loc, text=body.strip(), posted=j.get("createdAt"),
                                    salary=sal, team=c.get("team") or c.get("department") or "", job_types=c.get("commitment") or ""))
            return url, out
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            if "429" in str(e): raise
            last = e
    raise last


def fetch_ashby(src):
    url = f"https://api.ashbyhq.com/posting-api/job-board/{src['slug']}?includeCompensation=true"
    data = polite_get(url, tries=1 if src.get("key","").startswith("bulk-") else 3).json()
    out = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        loc = j.get("location") or ""
        sec = [s.get("location", "") for s in (j.get("secondaryLocations") or []) if isinstance(s, dict)]
        if sec:
            loc = " / ".join([loc] + sec[:3])
        if j.get("isRemote"):
            loc += " (Remote)"
        out.append(new_item(src, j.get("title"), j.get("jobUrl"), location=loc, text=j.get("descriptionPlain") or text_of(j.get("descriptionHtml", "")),
                            posted=j.get("publishedAt"), salary=(j.get("compensation") or {}).get("compensationTierSummary") or "",
                            team=j.get("department") or j.get("team") or "", job_types=j.get("employmentType") or ""))
    return url, out


# ======================================================================== job-search APIs
def fetch_arbeitnow(src):
    base = src.get("base", "https://www.arbeitnow.com/api/job-board-api") + ("?visa_sponsorship=true" if src.get("sponsored_only", True) else "?")
    out = []
    for page in range(1, src.get("pages", 3) + 1):
        data = polite_get(f"{base}&page={page}").json()
        rows = data.get("data", [])
        for j in rows:
            loc = (j.get("location") or "") + (" (Remote)" if j.get("remote") else "")
            out.append(new_item(src, j.get("title"), j.get("url"), org=j.get("company_name", ""), location=loc,
                                text=text_of(j.get("description", "")), posted=j.get("created_at"),
                                team=", ".join((j.get("tags") or [])[:3]), visa_feed=(j.get("visa_sponsorship") is True),
                                job_types=", ".join(j.get("job_types") or []), default_country=src.get("country", "").upper()))
        if not rows or not (data.get("links") or {}).get("next"):
            break
    return base, out


def fetch_jobicy(src):
    base = "https://jobicy.com/api/v2/remote-jobs"
    out = []
    for tag in src["terms"]:
        rows = polite_get(base, params={"count": 30, "geo": "europe", "tag": tag}).json()["jobs"]
        for j in rows:
            loc = j.get("jobGeo") or ""
            if not re.search(r"\b(?:UK|United Kingdom|Great Britain|England|Scotland|Wales|Northern Ireland)\b", loc, re.I):
                continue
            jt = j.get("jobType") or []
            out.append(new_item(src, j.get("jobTitle"), j.get("url"), org=j.get("companyName", ""), location=loc + " (Remote)",
                                text=text_of(j.get("jobDescription") or j.get("jobExcerpt") or ""), posted=j.get("pubDate"),
                                job_types=", ".join(jt) if isinstance(jt, list) else str(jt), default_country="GB"))
    return base, out


def fetch_himalayas(src):
    base = "https://himalayas.app/jobs/api/search"
    out = []
    for term in src["terms"]:
        rows = polite_get(base, tries=1, params={"q": term, "country": "GB", "sort": "recent"}).json()["jobs"]
        for j in rows:
            restrictions = j.get("locationRestrictions") or []
            allowed = [x.get("alpha2", "") if isinstance(x, dict) else str(x) for x in restrictions]
            if allowed and not any(x.upper() in ("GB", "UK", "UNITED KINGDOM") for x in allowed):
                continue
            lo, hi = j.get("minSalary"), j.get("maxSalary")
            raw_kind = j.get("employmentType") or ""
            out.append(new_item(src, j.get("title"), j.get("applicationLink"), org=j.get("companyName", ""),
                                location="United Kingdom (Remote)" if allowed else "Worldwide remote; UK eligibility to check",
                                text=text_of(j.get("description") or j.get("excerpt") or ""), posted=j.get("pubDate"),
                                salary=money(j.get("currency") or "", lo, hi, j.get("salaryPeriod") or "") if lo else "",
                                deadline=iso(j.get("expiryDate"))[:10], job_types=str(raw_kind), default_country="GB"))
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
    details, seen = 0, set()
    for term in src["terms"]:
        try:
            params={"keywords":term,"resultsToTake":100}
            if src.get("part_time"): params["partTime"]="true"
            r=polite_get("https://www.reed.co.uk/api/1.0/search",params=params,auth=(key,""))
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            errors += 1
            continue
        for j in r.json().get("results", []):
            ident=j.get("jobId")
            if src.get("enrich") and not targeting.candidate_title(j.get("jobTitle"),j.get("employerName") or ""): continue
            if ident and ident in seen: continue
            if ident: seen.add(ident)
            lo, hi = j.get("minimumSalary"), j.get("maximumSalary")
            description=j.get("jobDescription") or ""
            if src.get("enrich") and ident and details<int(src.get("detail_limit",20)):
                details+=1
                try:
                    full=polite_get("https://www.reed.co.uk/api/1.0/jobs/"+str(ident),tries=1,auth=(key,"")).json()
                    description=full.get("jobDescription") or description
                except requests.RequestException: pass
            out.append(new_item(src,j.get("jobTitle"),j.get("jobUrl"),org=j.get("employerName",""),location=j.get("locationName",""),
                                text=text_of(description),posted=iso(j.get("date")),
                                salary=money("GBP", lo, hi, "a year") if lo else "", salary_min=lo, salary_max=hi,
                                deadline=(iso(j.get("expirationDate")) or "")[:10], default_country="GB"))
    if errors == len(src["terms"]):
        raise RuntimeError("every Reed request failed (check the key)")
    return "https://www.reed.co.uk/api/1.0/search", out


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


def fetch_jsearch(src):
    """JSearch on RapidAPI (Google for Jobs results). The free plan allows about 200 requests a month."""
    key = os.getenv("RAPIDAPI_KEY")
    if not key:
        raise NotConfigured("needs a free key: subscribe to JSearch's free plan on RapidAPI, then add the RAPIDAPI_KEY secret (see README)")
    host = "jsearch.p.rapidapi.com"
    per = {"year": "a year", "month": "a month", "week": "a week", "day": "a day", "hour": "an hour"}
    out, errors = [], 0
    for q in src["queries"]:
        try:
            r = polite_get(f"https://{host}/search", params={"query": q, "page": 1, "num_pages": 1, "date_posted": "week",
                                                             "country": src.get("country", "gb")},
                           headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": host})
            rows = r.json().get("data") or []
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            errors += 1
            continue
        for j in rows:
            cc = (j.get("job_country") or src.get("country", "")).upper()
            cur = j.get("job_salary_currency") or {"GB": "GBP", "NL": "EUR", "IE": "EUR", "DE": "EUR", "US": "USD"}.get(cc, "")
            lo, hi = j.get("job_min_salary"), j.get("job_max_salary")
            sal = money(cur, lo, hi, per.get((j.get("job_salary_period") or "").lower(), "")) if lo and cur else ""
            loc = ", ".join(x for x in (j.get("job_city"), j.get("job_state"), j.get("job_country")) if x)
            if j.get("job_is_remote"):
                loc += " (Remote)"
            out.append(new_item(src, j.get("job_title"), j.get("job_apply_link") or j.get("job_google_link"), org=j.get("employer_name", ""),
                                location=loc, text=j.get("job_description", ""), posted=j.get("job_posted_at_datetime_utc") or j.get("job_posted_at_timestamp"),
                                salary=sal, team=j.get("job_publisher", ""), default_country=cc))
    if errors == len(src["queries"]):
        raise RuntimeError("every JSearch request failed (check the key or the monthly quota)")
    return f"https://{host}/search", out


# ======================================================================== feeds and pages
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
        it = new_item(src, g("title"), link, text=text, posted=g("pubDate") or g("published") or g("updated"), location=src.get("location", ""))
        m = re.search(r"closing date:?\s*(\d{1,2} \w{3,9} \d{4})", text, re.I)
        if m:
            it["deadline"] = iso(m.group(1))[:10]
        out.append(it)
    return src["url"], out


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
        it = new_item(src, html.unescape(g("title")), link, text=text, posted=g("pubdate", "published", "updated", "dc:date"), location=src.get("location", ""))
        m = re.search(r"closing date:?\s*(\d{1,2} \w{3,9} \d{4})", text, re.I)
        if m:
            it["deadline"] = iso(m.group(1))[:10]
        out.append(it)
    if not out:
        raise RuntimeError("feed is not valid RSS/Atom and no items could be read")
    return out


def page_body(url):
    if not robots_ok(url):
        raise RuntimeError("robots.txt disallows detail page")
    soup = BeautifulSoup(polite_get(url, tries=2).text, "html.parser")
    for node in soup.select("script, style, nav, footer, header, aside, form"):
        node.decompose()
    body = soup.select_one("main, [role=main], article") or soup
    return text_of(str(body))[:30000]


def extract_deadline(text):
    m = re.search(r"(?:closing date|application deadline|applications (?:should be received|must be submitted) no later than|closes)\s*[:–-]?\s*(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3,9})\s+(20\d{2})", text, re.I)
    if m:
        return iso(" ".join(m.groups()))[:10]
    m = re.search(r"(?:closes|closing date|application deadline|closing on|deadline)\s*[:–-]?\s*(20\d{2}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/20\d{2}|[A-Za-z]{3,9}\s+\d{1,2},?\s+20\d{2}|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\s+20\d{2})", text, re.I)
    return iso(re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", m.group(1)))[:10] if m else ""


def fetch_page(src):
    url = src["url"]
    if not robots_ok(url):
        raise RuntimeError("robots.txt disallows this page")
    soup = BeautifulSoup(polite_get(url).text, "html.parser")
    rx = re.compile(src["link_regex"])
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = urljoin(url, a["href"]).split("#")[0]
        if not rx.search(href) or href in seen:
            continue
        card = a if src.get("deadline_cards") else a.find_parent(["li", "article", "tr", "div"])
        if src.get("deadline_cards") and "deadline:" not in a.get_text(" ",strip=True).lower(): continue
        title = one_line(a.get_text(" ") or a.get("aria-label") or a.get("title") or "", 200)
        if src.get("deadline_cards"):
            heading = a.find(["h2","h3","h4","h5"])
            title = one_line(heading.get_text(" ") if heading else a.get_text("\n",strip=True).split("\n")[0],200)
        if len(title) < 15 and card:                      # overlay links: the title sits in the card's heading
            h = card.find(["h1", "h2", "h3", "h4", "h5"])
            title = one_line(h.get_text(" "), 200) if h else title
        if len(title) < 15:                                # last resort: the readable slug in the address
            slug = urlparse(href).path.rstrip("/").split("/")[-1]
            if re.search(r"[a-z]{3,}-[a-z]{2,}", slug):
                title = slug.replace("-", " ").strip().capitalize()
        if len(title) < 15:
            continue
        seen.add(href)
        ctx = text_of(str(card))[:1200] if card else ""
        org = ""
        m = re.search(r"\n\s*([^\n]*(?:Universit|College|Institute|School|Centre|Center)[^\n]{0,80})", ctx)
        if m:
            org = one_line(m.group(1), 100)
        if SET.get("personal_targeting") and not targeting.candidate_title(title, org or src.get("org", "")):
            continue
        if SET.get("personal_targeting") and src.get("enrich") and len(out) < int(src.get("detail_limit", 8)):
            try:
                detail = page_body(href)
                if re.search(r"this job has expired|applications are closed|this vacancy has closed",detail,re.I): continue
                ctx = ctx + "\n" + detail
            except Exception:
                pass
        location = src.get("location", "")
        match = re.search(r"(?:job location|location|based in)\s*[:–-]\s*([^\n]{2,100})", ctx, re.I)
        if match: location = match.group(1).strip()
        out.append(new_item(src, title, href, org=org or src.get("org", ""), text=ctx, location=location, deadline=extract_deadline(ctx)))
    if not out:
        raise RuntimeError("page loaded but no listings matched: the layout may have changed")
    return url, out


def fetch_pinpoint(src):
    url = src["base"].rstrip("/") + "/postings.json"
    rows = polite_get(url, tries=1).json()["data"]
    out = []
    for j in rows:
        title = j.get("title") or ""
        if not targeting.candidate_title(title, src["org"]):
            continue
        desc = "\n\n".join(text_of(j.get(k) or "") for k in ("description","key_responsibilities","skills_knowledge_expertise","benefits"))
        loc = (j.get("location") or {}).get("name", "")
        job_type = j.get("employment_type_text") or (j.get("employment_type") or "").replace("_", " ")
        department = (j.get("job") or {}).get("department") or j.get("department") or {}
        out.append(new_item(src, title, j.get("url") or urljoin(src["base"], j.get("path") or ""), location=loc,
                            text=desc, salary=j.get("compensation") or "", team=department.get("name", ""),
                            deadline=iso(j.get("deadline_at"))[:10], job_types=job_type, default_country=src.get("country", "")))
    return url, out


def fetch_smartrecruiters(src):
    base = "https://api.smartrecruiters.com/v1/companies/" + src["slug"] + "/postings"
    out = []
    for offset in (0, 100, 200):
        rows = polite_get(base, params={"limit": 100, "offset": offset}).json().get("content", [])
        for row in rows:
            title = row.get("name") or ""
            if not (targeting.ROLE.search(title) or (targeting.PRIORITY.search(src["org"]) and re.search(r"intern|trainee|editor|producer", title, re.I))):
                continue
            loc = row.get("location") or {}
            cc = str(loc.get("country") or "").upper()
            if cc == "UK": cc = "GB"
            if cc not in {"GB", "NL", "DE", "BE", "IE", "FR", "US", "CA", "DK", "SE", "NO", "CH", "AU"}:
                continue
            if len(out) >= 40: return base, out
            detail = polite_get(base + "/" + str(row["id"])).json()
            sections = (detail.get("jobAd") or {}).get("sections") or {}
            desc = "\n\n".join(text_of(v.get("text", "")) for v in sections.values() if isinstance(v, dict))
            job_type = detail.get("typeOfEmployment") or row.get("typeOfEmployment") or {}
            if isinstance(job_type, dict): job_type = job_type.get("label") or ""
            url = detail.get("postingUrl") or "https://jobs.smartrecruiters.com/" + src["slug"] + "/" + str(row["id"])
            location = ", ".join(str(loc[k]) for k in ("city", "region", "country") if loc.get(k))
            out.append(new_item(src, title, url, location=location, text=desc, posted=row.get("releasedDate"), job_types=job_type, default_country=cc))
        if len(rows) < 100: break
    return base, out



def fetch_workday(src):
    """Public external Workday job board; bounded search and detail requests."""
    root = src["base"].rstrip("/")
    site = src["site"]
    tenant = src["slug"]
    endpoint = root + "/wday/cxs/" + tenant + "/" + site
    board = root + "/" + site
    if not robots_ok(board) or not robots_ok(endpoint + "/jobs"):
        raise RuntimeError("robots.txt disallows public Workday board or endpoint")
    out, seen = [], set()
    for term in src.get("terms", ["journalist", "editorial", "news", "internship"]):
        for offset in (0, 20):
            payload = {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": term}
            rows = polite_post(endpoint + "/jobs", tries=1, json=payload).json().get("jobPostings", [])
            for row in rows:
                path = row.get("externalPath") or ""
                title = row.get("title") or ""
                if not path.startswith("/job/") or path in seen or not targeting.candidate_title(title, src["org"]):
                    continue
                seen.add(path)
                detail_url = endpoint + path
                if not robots_ok(detail_url):
                    continue
                try:
                    info = polite_get(detail_url, tries=1).json().get("jobPostingInfo", {})
                except requests.RequestException:
                    continue
                if not info.get("jobDescription"):
                    continue
                link = board + path
                out.append(new_item(src, title, link, location=info.get("location") or row.get("locationsText") or "",
                                    text=text_of(info["jobDescription"]), job_types=info.get("timeType") or "",
                                    posted=info.get("startDate") or "", deadline=iso(info.get("endDate"))[:10]))
                if len(out) >= 30:
                    return board, out
            if len(rows) < 20:
                break
    return board, out



def fetch_workable(src):
    slug = src["slug"]
    url = "https://apply.workable.com/api/v1/widget/accounts/" + slug + "?details=true"
    payload = polite_get(url, tries=1).json()
    if not isinstance(payload.get("jobs"), list):
        raise ValueError("Workable response missing jobs array")
    out = []
    for j in payload["jobs"]:
        title = j.get("title") or ""
        if not targeting.candidate_title(title, src["org"]):
            continue
        loc = j.get("location") or ""
        if isinstance(loc, dict):
            loc = ", ".join(str(loc.get(k) or "") for k in ("city","region","country") if loc.get(k))
        if not loc:
            loc = ", ".join(str(j.get(k)) for k in ("city","state","country") if j.get(k))
        link = j.get("url") or (f"https://apply.workable.com/{slug}/j/{j['shortcode']}/" if j.get("shortcode") else "")
        body = "\n".join(text_of(str(j.get(k) or "")) for k in ("description","requirements","benefits"))
        out.append(new_item(src,title,link,location=loc,text=body,posted=j.get("published_on") or "",job_types=j.get("employment_type") or ""))
    return url,out

def fetch_recruitee(src):
    url = "https://" + src["slug"] + ".recruitee.com/api/offers/"
    payload = polite_get(url, tries=1).json()
    if not isinstance(payload.get("offers"), list):
        raise ValueError("Recruitee response missing offers array")
    out = []
    for j in payload["offers"]:
        title = j.get("title") or ""
        if not targeting.candidate_title(title, src["org"]):
            continue
        loc = ", ".join(str(j.get(k)) for k in ("city","state","country") if j.get(k))
        body = "\n".join(text_of(str(j.get(k) or "")) for k in ("description","requirements"))
        out.append(new_item(src,title,j.get("careers_url") or j.get("url") or "",location=loc,text=body,posted=j.get("published_at") or j.get("created_at") or "",job_types=j.get("employment_type") or ""))
    return url,out



def fetch_personio(src):
    """Official public Personio XML feed."""
    base="https://"+src["slug"]+".jobs.personio.de"
    url=base+"/xml"
    root=ET.fromstring(polite_get(url,tries=1,params={"language":"en"}).content)
    if root.tag not in ("workzag-jobs","positions"):
        raise ValueError("unexpected Personio XML root")
    out=[]
    for row in root.findall(".//position"):
        g=lambda k:row.findtext(k) or ""
        title=g("name")
        if not targeting.candidate_title(title,src["org"]) or not g("id").isdigit(): continue
        body="\n".join(text_of(x.findtext("value") or "") for x in row.findall(".//jobDescription"))
        out.append(new_item(src,title,base+"/job/"+g("id"),location=g("office"),text=body,
            posted=g("createdAt"),job_types=" ".join([g("employmentType"),g("schedule"),g("seniority")]),team=g("department")))
    return url,out

def fetch_jobtech(src):
    """Official Swedish public JobSearch API."""
    url="https://jobsearch.api.jobtechdev.se/search"
    out,seen,errors=[],set(),0
    for term in src["terms"]:
        try:
            rows=polite_get(url,tries=1,params={"q":term,"limit":50,"offset":0}).json()["hits"]
        except requests.exceptions.ProxyError: raise
        except Exception:
            errors+=1
            continue
        for j in rows:
            if j.get("removed") or j.get("id") in seen: continue
            seen.add(j.get("id"))
            title=j.get("headline") or ""
            employer=j.get("employer") or {}
            org=employer.get("name") or employer.get("workplace") or ""
            if not targeting.candidate_title(title,org): continue
            addr=j.get("workplace_address") or {}
            desc=j.get("description") or {}
            out.append(new_item(src,title,j.get("webpage_url") or "",org=org,
                location=", ".join(filter(None,[addr.get("municipality"),addr.get("region"),addr.get("country")])),
                text=text_of(desc.get("text_formatted") or desc.get("text") or ""),
                posted=j.get("publication_date"),deadline=iso(j.get("application_deadline"))[:10],
                job_types=(j.get("working_hours_type") or {}).get("label",""),default_country="SE"))
    if errors==len(src["terms"]): raise RuntimeError("all JobTech searches failed")
    return url,out

def yub_rows(payload):
    if isinstance(payload,list): return payload
    if isinstance(payload,dict):
        for k in ("jobs","results","items","data"):
            v=payload.get(k)
            if isinstance(v,list): return v
            if isinstance(v,dict):
                for sub in ("jobs","results","items"):
                    if isinstance(v.get(sub),list): return v[sub]
    raise ValueError("YubHub response missing results")

def yub_text(v):
    if isinstance(v,str): return v
    if isinstance(v,dict): return str(v.get("name") or v.get("label") or v.get("value") or "")
    return ""

def fetch_yubhub(src):
    """Public CC BY 4.0 API, attributed in source name."""
    url="https://api.yubhub.co/search"
    out,seen,errors,details=[],set(),0,0
    for term in src["terms"]:
        try:
            rows=yub_rows(polite_get(url,tries=1,params={"q":term,"country":src["country"],"perPage":50,"page":1}).json())
        except requests.exceptions.ProxyError: raise
        except Exception:
            errors+=1
            continue
        for j in rows:
            if not isinstance(j,dict): continue
            title=yub_text(j.get("title") or j.get("jobTitle") or j.get("job_title"))
            org=yub_text(j.get("company") or j.get("companyName") or j.get("company_name") or j.get("employer"))
            if not targeting.candidate_title(title,org): continue
            ident=str(j.get("id") or "")
            if ident and ident in seen: continue
            body=yub_text(j.get("description") or j.get("jobDescription") or j.get("job_description"))
            if ident and re.fullmatch(r"[A-Za-z0-9_-]{1,100}",ident) and details<15 and len(body)<500:
                details+=1
                try:
                    d=polite_get("https://api.yubhub.co/stats/job/"+ident,tries=1).json()
                    d=d.get("data",d)
                    if isinstance(d,dict):
                        d=d.get("job",d)
                        if isinstance(d,dict): j={**j,**d}
                except requests.RequestException: pass
            link=yub_text(j.get("applyUrl") or j.get("apply_url") or j.get("sourceUrl") or j.get("source_url") or j.get("url"))
            body=yub_text(j.get("description") or j.get("jobDescription") or j.get("job_description")) or body
            if not link.startswith(("https://","http://")) or link in seen or not body: continue
            seen.add(link)
            if ident: seen.add(ident)
            loc=yub_text(j.get("location")) or ", ".join(filter(None,[yub_text(j.get("city")),yub_text(j.get("country"))]))
            out.append(new_item(src,title,link,org=org,location=loc,text=text_of(body),
                posted=j.get("firstSeen") or j.get("first_seen") or j.get("datePosted") or "",
                deadline=iso(j.get("validThrough") or j.get("closingDate"))[:10],
                salary=yub_text(j.get("salary")),job_types=yub_text(j.get("employmentType") or j.get("employment_type")),default_country=src["country"]))
    if errors==len(src["terms"]): raise RuntimeError("all YubHub searches failed")
    return url,out

def fetch_targeted_page(src):
    """Follow public advert links; extract evidence from the original detail page."""
    url=src["url"]
    if not robots_ok(url): raise RuntimeError("robots.txt disallows listing")
    soup=BeautifulSoup(polite_get(url,tries=1).text,"html.parser")
    pattern=re.compile(src["link_regex"],re.I)
    links={}
    for a in soup.select("a[href]"):
        href=urljoin(url,a["href"]).split("#")[0]
        if not pattern.search(href) or host_domain(href)!=host_domain(url): continue
        title=one_line(a.get_text(" ",strip=True),200)
        if title.isdigit() or title.lower().startswith("look at full"):
            p=a.parent
            for _ in range(3):
                if not p: break
                txt=one_line(p.get_text(" ",strip=True),300)
                if targeting.candidate_title(txt):
                    title=txt
                    break
                p=p.parent
        if targeting.candidate_title(title) or src.get("all_details"):
            links[href]=title
    out=[]
    for href,title in list(links.items())[:src.get("detail_limit",12)]:
        if not robots_ok(href): continue
        try:
            doc=BeautifulSoup(polite_get(href,tries=1).text,"html.parser")
        except requests.RequestException: continue
        node=doc.select_one("main, [role=main], article") or doc
        for n in node.select("script,style,nav,footer,header,aside"): n.decompose()
        body=text_of(str(node))
        if re.search(r"this job has expired|applications are closed|this vacancy has closed|this advertisement is no longer available",body,re.I): continue
        def field(names):
            m=re.search(r"(?im)^\s*(?:"+names+r")\s*:\s*(?:\n\s*)?([^\n]+)",body)
            return m.group(1).strip() if m else ""
        h=node.find("h1")
        title=field("job title") or (h.get_text(" ",strip=True) if h else title)
        if not targeting.candidate_title(title): continue
        org=field("working for|company|employer|organisation|organization")
        if not org and src.get("creative_access"):
            a=node.select_one('a[href*="/company/"]')
            if a: org=a.get_text(" ",strip=True)
        deadline=extract_deadline(body)
        if not deadline:
            exp=re.search(r"(?i)(?:expires|closing date)\s*:\s*(\d{1,2}/\d{1,2}/20\d{2})",body)
            if exp: deadline=iso(exp.group(1))[:10]
        if not deadline:
            exp=re.search(r"(?i)closes on\s+(\d{1,2}\s+\w+\s+20\d{2})",body)
            if exp: deadline=iso(exp.group(1))[:10]
        out.append(new_item(src,title,href,org=org,location=field("location|job location"),
            text=body[:30000],salary=field("salary|compensation"),deadline=deadline,default_country="GB"))
    if not links: raise RuntimeError("no candidate advert links; layout may have changed")
    return url,out


FETCHERS = {"personio":fetch_personio,"jobtech":fetch_jobtech,"yubhub":fetch_yubhub,"targeted_page":fetch_targeted_page,"workable": fetch_workable, "recruitee": fetch_recruitee, "workday": fetch_workday, "pinpoint": fetch_pinpoint, "himalayas": fetch_himalayas, "jobicy": fetch_jobicy, "smartrecruiters": fetch_smartrecruiters, "greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby, "arbeitnow": fetch_arbeitnow,
            "adzuna": fetch_adzuna, "reed": fetch_reed, "jooble": fetch_jooble, "jsearch": fetch_jsearch,
            "rss": fetch_feed, "page": fetch_page}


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


def due(src):
    """Sources with every_hours > 1 run only on matching hours, to stay inside free API quotas."""
    every = int(src.get("every_hours", 1) or 1)
    return every <= 1 or os.getenv("GOR_RUN_ALL") == "1" or NOW.hour % every == 0


def normalise(item, src, registers):
    cc, region, remote = geo.parse_location(item["location"], item.pop("default_country", "") or src.get("country", ""))
    item.update({"country": cc, "region": region, "remote": remote})
    if not item["domain"]:
        item["domain"] = host_domain(item["url"]) if src["kind"] in ("rss", "page", "targeted_page") else ""
    reg = registers.get(cc)
    item["on_register"] = bool(reg and on_register(item["org"], reg))
    item["register_label"] = {"GB": "On the UK licensed sponsor register", "NL": "On the Dutch IND recognised sponsor register"}.get(cc, "")
    keep, why = classifier.classify(item, src)
    if not keep and not (SET.get("personal_targeting") and why == "advert rules out sponsorship"):
        return False, why
    item["visa_pay"] = scoring.visa_pay(item, SET.get("visa_rules", {}))
    item["fit"], item["fit_terms"] = PROFILE.score(item)
    item["id"] = make_id(item["url"] or "", item["title"], item["org"])
    item["summary"] = one_line(item["text"], 240)
    if SET.get("personal_targeting"):
        if not item.get("deadline"):
            item["deadline"] = extract_deadline(item["text"]) or None
        keep, why = targeting.assess(item, NOW.date())
        if not keep: return False, why
        item["last_verified_at"] = NOW_ISO
        if item.get("category") != "phd" and item.get("target_status") == "ready":
            item["visa_pay"] = {"status": "n/a", "label": "Student work: Skilled Worker pay threshold does not apply", "rule": ""}
    return True, ""


def build_sources():
    out = []
    for s in CFG.get("ats", []):
        out.append(dict(s, key=f"{s['ats']}-{s['slug']}", name=s["org"], kind=s["ats"]))
    for s in CFG.get("apis", []):
        out.append(dict(s, key=s.get("key") or f"api-{s['type']}-{s.get('country', 'x')}", kind=s["type"]))
    for s in CFG.get("feeds", []):
        out.append(dict(s, key="feed-" + re.sub(r"[^a-z0-9]+", "-", s["name"].lower()).strip("-"), kind="rss"))
    for s in CFG.get("pages", []):
        out.append(dict(s, key="page-" + re.sub(r"[^a-z0-9]+", "-", s["name"].lower()).strip("-"), kind=s.get("type","page")))
    return out


def run():
    previous = load_previous()
    registers = {}
    if SET.get("uk_register", True):
        registers["GB"] = cached_register("uk_register", "UK licensed sponsor register", load_uk)
    if SET.get("register_nl", True):
        registers["NL"] = cached_register("nl_register", "Dutch IND recognised sponsor register", load_nl)
    max_board = SET.get("max_per_board", 150)
    fresh, carry_keys, dropped = [], set(), {}
    blocked = False

    if SET.get("expansion_enabled"):
        try:
            postings = expansion.discover(DATA, polite_get, S, health, NOW, NOW_ISO)
            for row in postings:
                source = {"name":row["org"] + " official careers", "key":"discovered-" + make_id(row["org"]), "kind":"page", "country":row["default_country"]}
                it = new_item(source, **row)
                keep, why = normalise(it, source, registers)
                if keep: fresh.append(it)
                else: dropped[why] = dropped.get(why, 0) + 1
            expansion.research(DATA, polite_get, health, NOW, NOW_ISO)
        except Exception as e:
            health("Expanded discovery", "directory", False, 0, e)

    for src in build_sources():
        if src.get("enabled") is False:
            health(src["name"], src["kind"], True, 0, src.get("off_reason", "switched off in sources.json"), status="off")
            continue
        if not due(src):
            carry_keys.add(src["key"])
            n = sum(1 for p in previous.values() if p.get("source_key") == src["key"])
            health(src["name"], src["kind"], True, n, f"runs every {src['every_hours']}h; kept {n} from the last run", status="scheduled")
            continue
        if blocked:
            health(src["name"], src["kind"], False, 0, "skipped: network blocked", url=src.get("url", ""))
            carry_keys.add(src["key"])
            continue
        t = time.time()
        try:
            url, items = FETCHERS[src["kind"]](src)
            kept_here = 0
            items.sort(key=lambda x: x.get("posted_at") or "", reverse=True)
            for it in items:
                if not it["title"] or not it["url"]:
                    continue
                keep, why = normalise(it, src, registers)
                if not keep:
                    dropped[why] = dropped.get(why, 0) + 1
                    continue
                if kept_here >= max_board:
                    dropped["over per-source cap"] = dropped.get("over per-source cap", 0) + 1
                    continue
                fresh.append(it)
                kept_here += 1
            health(src["name"], src["kind"], True, kept_here, ms=int((time.time() - t) * 1000), url=url)
        except NotConfigured as e:     # optional source without a key
            health(src["name"], src["kind"], True, 0, str(e), status="disabled")
        except requests.exceptions.ProxyError as e:
            health(src["name"], src["kind"], False, 0, e, ms=int((time.time() - t) * 1000), url=src.get("url", ""))
            carry_keys.add(src["key"])
            blocked = True
        except Exception as e:
            health(src["name"], src["kind"], False, 0, e, ms=int((time.time() - t) * 1000), url=src.get("url", ""))
            carry_keys.add(src["key"])


    # A rotating direct-employer queue. Never delete adverts merely because their board was not scanned today.
    bulk_complete = set()
    if SET.get("bulk_boards_enabled", False) and not blocked:
        def keep_bulk(src, rows):
            n = 0
            for it in rows:
                if not it.get("url") or not targeting.candidate_title(it.get("title"), src["org"]):
                    continue
                if not re.match(r"^https?://", it["url"]):
                    continue
                ok, why = normalise(it, src, registers)
                if ok and n < max_board:
                    fresh.append(it)
                    n += 1
                elif not ok:
                    dropped[why] = dropped.get(why,0) + 1
            return n
        try:
            fixed = {s["key"].lower() for s in build_sources()}
            bulk_complete = bulk_boards.scan(DATA,S,fixed,registers,norm_org,FETCHERS,keep_bulk,health,NOW_ISO)
        except Exception as exc:
            health("Bulk direct employer boards","directory",False,0,exc)
    for old in previous.values():
        key = old.get("source_key","")
        if key.startswith("bulk-") and key not in bulk_complete:
            carry_keys.add(key)

    # de-duplicate: same canonical URL, or same title + organisation + city
    seen_url, seen_sig, items = set(), set(), []
    for it in fresh:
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
    for it in items:
        it["first_seen_at"] = previous.get(it["id"], {}).get("first_seen_at") or NOW_ISO
    for pid, p in previous.items():
        if pid in by_id or p.get("source_key", "").startswith("preview-"):
            continue
        kind = p.get("source_key", "").split("-")[0]
        if p.get("source_key") in carry_keys or kind in ("feed", "page", "discovered"):
            items.append(p)
        # board/API listings missing from a successful fetch were closed by the employer: dropped

    rescore_carried(items)
    if SET.get("personal_targeting"):
        items = [i for i in items if i.get("target_status") in ("ready", "review", "career")]

    cutoff = (NOW - dt.timedelta(days=SET.get("prune_days", 30))).isoformat(timespec="seconds").replace("+00:00", "Z")
    today = NOW.strftime("%Y-%m-%d")
    kept = []
    for it in items:
        when = it.get("posted_at") or it.get("first_seen_at") or NOW_ISO
        # Current authoritative ATS boards list open jobs even if first posted more than a month ago.
        # Never extend the life of a stale listing solely because it had an old verification.
        active_board = SET.get("personal_targeting") and it.get("last_verified_at") == NOW_ISO and it.get("source_key", "").split("-")[0] in {"greenhouse","lever","ashby","smartrecruiters","pinpoint","workday","personio","bulk"}
        if when < cutoff and not active_board:
            dropped["older than 30 days"] = dropped.get("older than 30 days", 0) + 1
        elif it.get("deadline") and it["deadline"] < today:
            dropped["deadline passed"] = dropped.get("deadline passed", 0) + 1
        else:
            kept.append(it)
    kept.sort(key=lambda x: (x.get("posted_at") or x.get("first_seen_at") or ""), reverse=True)
    kept = kept[: SET.get("max_total", 6000)]
    new_count = sum(1 for it in kept if it["id"] not in previous)
    write_outputs(kept, new_count, dropped)
    return 0


def rescore_carried(items):
    """Listings carried over from earlier runs get today's profile score and visa check, using their stored description."""
    shards = {}
    for it in items:
        if "text" in it:           # fetched this run: already scored in normalise()
            continue
        key = it.get("source_key", "")
        if key not in shards:
            f = DETAILS / f"{key}.json"
            try:
                shards[key] = json.loads(f.read_text()) if f.exists() else {}
            except ValueError:
                shards[key] = {}
        text = (shards[key].get(it["id"]) or {}).get("text") or it.get("summary", "")
        it["visa_pay"] = scoring.visa_pay(it, SET.get("visa_rules", {}))
        it["fit"], it["fit_terms"] = PROFILE.score(dict(it, text=text))
        if SET.get("personal_targeting"):
            probe = dict(it, text=text)
            keep, _ = targeting.assess(probe, NOW.date())
            if keep:
                probe.pop("text", None)
                it.update(probe)
                if it.get("target_status") != "career":
                    it["target_status"] = "review"
                it["target_label"] = "Career lead • not reverified" if it.get("target_status") == "career" else "Source not reverified"
                it["target_reason"] = "Retained from an earlier scan. Verify the original advert is still open and its conditions are unchanged. " + it["target_reason"]
            else:
                it["target_status"] = "excluded"


PUBLIC_FIELDS = ("id", "title", "org", "category", "fellowship", "field", "location", "country", "region", "remote", "badge", "signals",
                 "clauses", "salary", "visa_pay", "fit", "fit_terms", "posted_at", "first_seen_at", "deadline", "url", "source",
                 "source_key", "summary", "domain", "team", "job_types", "target_status", "target_label", "target_reason", "sponsorship_status", "funding_status", "priority", "start_date", "work_hours", "last_verified_at", "on_register", "visa_feed")


def write_outputs(items, new_count, dropped):
    DATA.mkdir(parents=True, exist_ok=True)
    DETAILS.mkdir(parents=True, exist_ok=True)
    max_chars = SET.get("max_detail_chars", 5000)

    # full descriptions, sharded by source; only rewritten when they change
    shards, carried = {}, {i["id"] for i in items if not i.get("text")}
    for it in items:
        if it.get("text"):
            shards.setdefault(it["source_key"], {})[it["id"]] = {"text": it["text"][:max_chars]}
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
        "generated_at": NOW_ISO, "run_seconds": run["seconds"], "total": len(items), "new_this_run": new_count,
        "by_category": count(lambda i: i.get("category")), "by_region": count(lambda i: i.get("region")),
        "by_field": count(lambda i: i.get("field")), "by_badge": count(lambda i: i.get("badge")),
        "by_visa_pay": count(lambda i: (i.get("visa_pay") or {}).get("status")),
        "strong_matches": sum(1 for i in items if (i.get("fit") or 0) >= 60 and (not SET.get("personal_targeting") or i.get("target_status") == "ready")),
        "ready": sum(1 for i in items if i.get("target_status") == "ready"),
        "review": sum(1 for i in items if i.get("target_status") == "review"),
        "career": sum(1 for i in items if i.get("target_status") == "career"),
        "sponsorship_confirmed": sum(1 for i in items if i.get("category") == "job" and i.get("sponsorship_status") == "Confirmed"),
        "sponsorship_marked": sum(1 for i in items if i.get("category") == "job" and i.get("sponsorship_status") == "Employer marked"),
        "sponsor_employer": sum(1 for i in items if i.get("category") == "job" and i.get("sponsorship_status") == "Licensed employer"),
        "remote": sum(1 for it in items if it.get("remote")), "with_salary": sum(1 for it in items if it.get("salary")),
        "dropped": dropped, "sources": HEALTH, "history": ([run] + prev_stats.get("history", []))[:48],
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
    write_rss(DATA / "feed-best-matches.xml", "GlobalOpp Radar: strong matches for you", [i for i in newest if (i.get("fit") or 0) >= 60 and (not SET.get("personal_targeting") or i.get("target_status") == "ready")][:100])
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
