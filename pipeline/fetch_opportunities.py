"""
GlobalOpp Radar: collect, verify and publish profile-matched opportunities.

Fetches employer job boards (Greenhouse, Lever, Ashby), job-search APIs (Arbeitnow without a key;
Adzuna and Reed with free keys), PhD and research feeds (RSS/Atom) and public listing pages.
Normalises, classifies (sponsorship / funding badge), checks pay against visa salary rules,
scores personal fit, de-duplicates and prunes. Writes:
  public/data/opportunities.json      verified opportunities and site metadata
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
from functools import wraps
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlparse
from xml.sax.saxutils import escape as xml_escape

import requests
from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import classifier  # noqa: E402
import geo  # noqa: E402
import scoring  # noqa: E402
import radar_rules  # noqa: E402
from scrapers import (  # noqa: E402
    academictransfer,
    journalismfund,
    programme_page,
    serpapi,
    structured,
    greenhouse,
    lever,
    ashby,
    arbeitnow,
    adzuna,
    reed,
    jooble,
    jsearch,
    smartrecruiters,
    journoresources,
    w4mp,
    rss,
    page,
    programmes,
    workday,
    avature,
    wp_json,
    workable,
    recruitee,
    personio,
    teamtailor,
    bamboohr,
    breezy,
    jobtech,
    oracle_hcm,
    themuse,
    pinpoint,
    remote,
)
from scrapers.common import (  # noqa: E402
    canonical, deep_link, host_domain, new_item, norm_org, one_line, text_of,
)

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
_http_threads = threading.local()
_USER_AGENTS = (
    "GlobalOppRadar/2.0 (public opportunity index)",
    "GlobalOppRadar/2.0 (job and funding feed reader)",
    "GlobalOppRadar/2.0 (public vacancy reader)",
)
_accept = "application/json, text/html;q=0.9, application/xml;q=0.8, */*;q=0.5"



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
        if host == dom or host.endswith("." + dom):
            host, delay = dom, d
    last = None
    session = S
    if threading.current_thread().name.startswith("fetch") and isinstance(S.get, type(requests.Session.get.__get__(S))):
        if not hasattr(_http_threads, "session"):
            _http_threads.session = requests.Session()
            _http_threads.session.headers["Accept"] = _accept
        session = _http_threads.session
    send = session.post if method == "POST" else session.get
    headers = kw.pop("headers", None) or {}
    lock = _host_lock(host)
    for attempt in range(tries):
        if STOP.is_set() and threading.current_thread().name.startswith("fetch"):
            raise TimeUp("the run's time limit was reached")      # only source fetchers stop; the watchlist still runs
        try:
            with lock:
                wait = delay - (time.monotonic() - _last_hit.get(host, 0))
                worker = threading.current_thread().name.startswith("fetch")
                if worker and STOP.is_set():
                    raise TimeUp("the run's time limit was reached")
                if wait > 0:
                    if worker and STOP.wait(wait):
                        raise TimeUp("the run's time limit was reached")
                    if not worker:
                        time.sleep(wait)
                try:
                    r = send(url, timeout=(8, 20), headers={"User-Agent": _USER_AGENTS[(len(host) + attempt) % len(_USER_AGENTS)],
                                                            **headers}, **kw)
                    if r.status_code == 429 or r.status_code >= 500:
                        retry = r.headers.get("Retry-After", "")
                        backoff = min(int(retry), 60) if retry.isdigit() else 2 ** attempt * 3
                finally:
                    _last_hit[host] = time.monotonic()
                if r.status_code == 429 or r.status_code >= 500:
                    _last_hit[host] += backoff
            if r.status_code == 429 or r.status_code >= 500:
                last = requests.HTTPError(f"HTTP {r.status_code}", response=r)
                continue
            r.raise_for_status()
            return r
        except requests.exceptions.ProxyError:
            raise
        except requests.RequestException as e:
            last = e
            if getattr(getattr(e, "response", None), "status_code", 0) in (400, 401, 403, 404, 410):
                break
            if attempt + 1 < tries:
                time.sleep(2 ** attempt * 2)
    raise last


def polite_get(url, tries=3, **kw):
    return polite("GET", url, tries, **kw)


def polite_post(url, tries=3, **kw):
    return polite("POST", url, tries, **kw)


SECRET_ENV = ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "REED_API_KEY", "JOOBLE_API_KEY", "RAPIDAPI_KEY", "SERPAPI_KEY")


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
        err = "HTTP 401/403: refused (check the API key)" if kind in ("adzuna", "reed", "jooble", "jsearch") else "HTTP 403: refused"
    HEALTH.append({"name": name, "type": kind, "ok": ok, "status": status or ("ok" if ok else "failed"), "count": count,
                   "error": err[:180], "ms": ms, "url": url, "ran_at": NOW_ISO if ran_at is None else ran_at})
    print(f"[{(status or ('ok' if ok else 'ERR'))[:4]:4}] {kind:9} {name}: {count} {err}", flush=True)










# ------------------------------------------------------------------------ more job-board platforms (December 2026)
class NotABoard(Exception):
    """The address answered, but not with a job board (a redirect to a sales page, an empty template...)."""


# ======================================================================== feeds and pages
DL_KEYS = (r"deadline|due date|closing date|last application date|applications? (?:must|should) be (?:received|submitted) no later than|application period ends|applications? close[sd]?|closes|apply by|apply before|"
           r"søknadsfrist|ansøgningsfrist|sista ansökningsdag|sista dag för ansökan|ansökan senast|hakuaika päättyy|haku päättyy|frist")
MON = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "mai": 5, "maj": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10,
       "okt": 10, "nov": 11, "dec": 12, "des": 12}
MON_PAT = r"(?:jan|feb|mar|apr|may|mai|maj|jun|jul|aug|sep|oct|okt|nov|dec|des)[a-zæøåä]*\.?"
CARD_DATE = (rf"(?P<d1>\d{{1,2}})\.(?P<m1>\d{{1,2}})\.(?P<y1>\d{{4}})|(?P<y2>\d{{4}})-(?P<m2>\d{{2}})-(?P<d2>\d{{2}})|"
             rf"(?P<d3>\d{{1,2}})(?:st|nd|rd|th)?\.?\s+(?:of\s+)?(?P<m3>{MON_PAT}),?\s+(?P<y3>\d{{4}})|"
             rf"(?P<m4>{MON_PAT})\s+(?P<d4>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y4>\d{{4}})|"
             rf"(?P<d5>\d{{1,2}})\.(?P<m5>[A-Za-z]{{3,9}})\.?(?P<y5>\d{{4}})")
CARD_DL_RX = re.compile(rf"(?:{DL_KEYS})\b[^0-9.!?]{{0,40}}?(?:{CARD_DATE})", re.I)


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


def page_text(url):
    if url not in PAGE_TEXT:
        try:
            if not robots_ok(url):
                raise RuntimeError("robots.txt disallows this page")
            PAGE_TEXT[url] = structured.read(sys.modules[__name__], url)["text"]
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


# ======================================================================== remote / work-from-home internships
INTERNISH_RX = re.compile(r"\b(intern|interns|internship|internships|trainee|traineeship|apprentice(ship)?|fellow|fellowship|graduate (scheme|programme|program))\b", re.I)
REMOTE_GEO_OK = re.compile(r"worldwide|anywhere|global|international|europe|emea|\buk\b|united kingdom|britain|england|wales|\bgmt\b|\bbst\b|\bcet\b|\butc\b|\beu\b|european", re.I)
REMOTE_GEO_BAD = re.compile(r"\b(usa?|united states|u\.s\.|canada|north america|americas|latam|latin america|brazil|mexico|argentina|colombia|apac|asia|"
                            r"australia|new zealand|india|philippines|pakistan|africa|nigeria|kenya|south africa|israel)\b", re.I)


def remote_geo_ok(where):
    """Can someone living in the UK take this remote role? 'USA only' or 'LATAM' can't; 'Worldwide', 'Europe', 'UK' or nothing stated can."""
    where = (where or "").strip()
    return not where or bool(REMOTE_GEO_OK.search(where)) or not REMOTE_GEO_BAD.search(where)


# ======================================================================== company career sites: Workday and Avature
WD_POSTED = re.compile(r"posted\s+(today|yesterday|(\d+)\+?\s+days?\s+ago)", re.I)


def wd_posted(s):
    m = WD_POSTED.search(s or "")
    if not m:
        return ""
    days = 0 if m.group(1).lower() == "today" else 1 if m.group(1).lower() == "yesterday" else int(m.group(2))
    return (NOW - dt.timedelta(days=days)).isoformat(timespec="seconds").replace("+00:00", "Z")


def worth_reading(title):
    """Read the full advert only for roles the profile could keep (saves requests on big career sites)."""
    return radar_rules.should_read(title)


def adapter(fetch):
    """Bind the shared HTTP client and run context to one scraper."""
    @wraps(fetch)
    def run(source):
        return fetch(sys.modules[__name__], source)

    return run


fetch_greenhouse = adapter(greenhouse.fetch)
fetch_lever = adapter(lever.fetch)
fetch_ashby = adapter(ashby.fetch)
fetch_arbeitnow = adapter(arbeitnow.fetch)
fetch_adzuna = adapter(adzuna.fetch)
fetch_reed = adapter(reed.fetch)
fetch_jooble = adapter(jooble.fetch)
fetch_jsearch = adapter(jsearch.fetch)
fetch_smartrecruiters = adapter(smartrecruiters.fetch)
fetch_journoresources = adapter(journoresources.fetch)
fetch_w4mp = adapter(w4mp.fetch)
fetch_feed = adapter(rss.fetch)
fetch_page = adapter(page.fetch)
fetch_programmes = adapter(programmes.fetch)
fetch_workday = adapter(workday.fetch)
fetch_avature = adapter(avature.fetch)
fetch_wp_json = adapter(wp_json.fetch)
fetch_workable = adapter(workable.fetch)
fetch_recruitee = adapter(recruitee.fetch)
fetch_personio = adapter(personio.fetch)
fetch_teamtailor = adapter(teamtailor.fetch)
fetch_bamboohr = adapter(bamboohr.fetch)
fetch_breezy = adapter(breezy.fetch)
fetch_jobtech = adapter(jobtech.fetch)
fetch_oracle_hcm = adapter(oracle_hcm.fetch)
fetch_themuse = adapter(themuse.fetch)
fetch_pinpoint = adapter(pinpoint.fetch)
fetch_remote = adapter(remote.fetch)


FETCHERS = {
    "academictransfer": adapter(academictransfer.fetch),
    "journalismfund": adapter(journalismfund.fetch),
    "programme_page": adapter(programme_page.fetch),
    "serpapi": adapter(serpapi.fetch),
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "ashby": fetch_ashby,
    "arbeitnow": fetch_arbeitnow,
    "adzuna": fetch_adzuna,
    "reed": fetch_reed,
    "jooble": fetch_jooble,
    "jsearch": fetch_jsearch,
    "smartrecruiters": fetch_smartrecruiters,
    "journoresources": fetch_journoresources,
    "w4mp": fetch_w4mp,
    "rss": fetch_feed,
    "page": fetch_page,
    "programmes": fetch_programmes,
    "workday": fetch_workday,
    "avature": fetch_avature,
    "wp_json": fetch_wp_json,
    "workable": fetch_workable,
    "recruitee": fetch_recruitee,
    "personio": fetch_personio,
    "teamtailor": fetch_teamtailor,
    "bamboohr": fetch_bamboohr,
    "breezy": fetch_breezy,
    "jobtech": fetch_jobtech,
    "oracle_hcm": fetch_oracle_hcm,
    "themuse": fetch_themuse,
    "pinpoint": fetch_pinpoint,
    "remote": fetch_remote,
}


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
    try:
        feed = json.loads((DATA / "opportunities.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if feed.get("schema_version") != 2:
        return {}
    meta = feed.get("metadata", {})
    return {
        row["id"]: {**meta.get(row["id"], {}), **row, "org": row["organization"],
                    "pillar": row["category"], "category": meta.get(row["id"], {}).get("listing_type")}
        for row in feed["items"]
    }


def on_hour(src):
    """Is this one of the source's hours? hour_offset spreads slow sources over different hours."""
    every = int(src.get("every_hours", 1) or 1)
    return every <= 1 or (NOW.hour - int(src.get("hour_offset", 0) or 0)) % every == 0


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
    except (Exception, TimeUp) as e:
        return src.get("url", ""), [], int((time.time() - t) * 1000), e


REMOTE_TEXT_RX = re.compile(r"\b(fully remote|remote[- ]first|100% remote|work(ing)? (fully )?remotely|this is a remote (role|position|internship)|"
                            r"remote (internship|role|position) (open|available) to|can be done (fully )?remotely)\b", re.I)


def normalise(item, src, registers=None, *, upcoming=False):
    programme = src.get("kind") in {"programme_page", "programmes", "watch"}
    link = item.get("url")
    if not item.get("title") or not item.get("org") or not (deep_link(link) or (programme and canonical(link))):
        return False, "missing title, organisation or direct listing URL"
    text = item.get("text") or ""
    if src.get("part_time_hint") and not classifier.PT_RX.search(text):
        text += "\n\nPart-time listing."
        item["text"] = text
    deadline = item.get("deadline") or deadline_in(text)
    result, reason = radar_rules.qualify(item, src, NOW.date(), deadline, upcoming=upcoming)
    if result is None:
        return False, reason
    item.update(result, deadline=deadline or "Rolling", org=one_line(item["org"], 120))
    work = classifier.category_of(item["title"], item.get("category_hint") or "job")
    item["category"] = {
        radar_rules.PHD: "phd",
        radar_rules.FELLOWSHIP: "fellowship",
    }.get(item["pillar"], "internship" if work == "internship" else "job")
    item["field"] = {
        radar_rules.PHD: "Academia & PhDs",
        radar_rules.OSINT: "Policy & Think Tanks",
    }.get(item["pillar"], "Data & Journalism")
    item["role"] = classifier.role_of(item["title"], item["category"], text)
    item["fellowship"] = item["category"] == "fellowship"
    item["langs"] = classifier.languages_required(item["title"], text)
    item["salary"] = item.get("salary") or classifier.salary_of(text)
    item["hours_raw"] = classifier.hours_of(item["title"], text)
    item["hours"] = PROFILE.hours_check(item)
    item["intl"] = item["category"] in {"phd", "fellowship"}
    item["badge"] = "Verified"
    item["checks"] = item["signals"] = [item["funding_or_visa"]]
    country = item["country"]
    if item["funding_or_visa"] == radar_rules.SPONSORED and registers and country in {"GB", "NL"}:
        names = src.get("register_name") or item["org"]
        if any(on_register(name, registers.get(country) or set()) for name in (names if isinstance(names, list) else [names])):
            item["signals"].append({"GB": "UK licensed sponsor register", "NL": "Dutch IND sponsor register"}[country])
    item["visa_pay"] = scoring.visa_pay(item, SET.get("visa_rules", {}))
    item["brand"] = bool(src.get("brand")) or PROFILE.is_brand(item["org"])
    item["domain"] = item.get("domain") or src.get("domain") or host_domain(item["url"])
    item["id"] = radar_rules.listing_id(item["url"], item["title"], item["org"])
    parts = radar_rules.clauses(text)
    item["summary"] = one_line(" ".join(parts[:2]), 320)
    return True, ""


# ======================================================================== job-board discovery
# discovery.json lists employers that fit your profile. For each, the radar tries likely board addresses on the common
# job-board platforms; boards that exist become regular sources, missing ones are not tried again for a month.
# Progress is kept in public/data/discovery_state.json, so each hourly run tries a new batch.
DISCOVERY_FILE = Path(os.getenv("GOR_DISCOVERY", HERE / "discovery.json"))
DISC_STATE_FILE = DATA / "discovery_state.json"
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


def build_sources():
    out = []
    for s in CFG.get("ats", []):
        out.append(dict(s, key=f"{s['ats']}-{s['slug']}", name=s["org"], kind=s["ats"]))
    for s in CFG.get("apis", []):
        out.append(dict(s, key=f"api-{s['type']}-{s.get('provider') or s.get('country', 'x')}", kind=s["type"]))
    for s in CFG.get("sites", []):
        out.append(dict(s, name=s.get("name") or s["org"], key=f"site-{s['type']}-" + re.sub(r"[^a-z0-9]+", "-", s["org"].lower()).strip("-"), kind=s["type"]))
    for s in CFG.get("feeds", []):
        out.append(dict(s, key="feed-" + re.sub(r"[^a-z0-9]+", "-", s["name"].lower()).strip("-"), kind="rss"))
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
    global _DISC
    _DISC = None
    PAGE_TEXT.clear()
    HEALTH.clear()
    previous = load_previous()
    previous_sources = {}
    for row in previous.values():
        previous_sources.setdefault(row.get("source_key"), []).append(row)
    stats = read_json(DATA / "stats.json", {})
    last_ran = {entry["name"]: entry.get("ran_at", "") for entry in stats.get("sources", [])}
    sources = build_sources()
    registers = {}
    if SET.get("uk_register", True):
        registers["GB"] = cached_register("uk_register", "UK licensed sponsor register", load_uk)
    if SET.get("register_nl", True):
        registers["NL"] = cached_register("nl_register", "Dutch IND recognised sponsor register", load_nl)
    dropped, fresh, fallback, successful, vetoes = {}, [], {}, set(), set()
    budget = time.monotonic() + SET.get("fetch_budget_s", 1260)
    _, _, disc_state, disc_cfg = discovery()
    source_plan = {}
    for source in sources:
        key = source["key"]
        if not source.get("enabled", True):
            source_plan[key] = "off"
        elif not source_due(source, last_ran.get(source["name"], "")):
            source_plan[key] = "scheduled"
        else:
            source_plan[key] = "run"

    STOP.clear()
    pool = ThreadPoolExecutor(max_workers=int(SET.get("fetch_workers", 16)), thread_name_prefix="fetch")
    try:
        futures = {}
        for source in sorted(sources, key=lambda s: -SLOW_FIRST.get(s["kind"], 0)):
            if source_plan[source["key"]] == "run":
                futures[source["key"]] = pool.submit(timed_fetch, source)
        for source in sources:
            key, name, kind = source["key"], source["name"], source["kind"]
            state = source_plan[key]
            if state == "off":
                if not source.get("discovered"):
                    health(name, kind, True, status="off", error=source.get("off_reason", "Switched off in sources.json"))
                continue
            if state == "scheduled":
                fallback[key] = source
                if not source.get("discovered"):
                    health(name, kind, True, len(previous_sources.get(key, [])), status="scheduled", ran_at=last_ran.get(name, ""))
                continue
            try:
                url, items, ms, error = futures[key].result(timeout=max(0, budget - time.monotonic()))
            except FuturesTimeout:
                url, items, ms, error = "", [], 0, TimeUp("source exceeded the run's time budget")
            if source.get("probe"):
                if isinstance(error, (TimeUp, requests.exceptions.ProxyError)):
                    continue
                outcome = probe_failure(error) if error else source.get("_probe", "ok")
                disc_state[source["cid"]] = {"status": outcome, "checked": NOW.date().isoformat(),
                                            "org": source["org"], "jobs": len(items)}
                if outcome != "ok":
                    continue
                kind = source["kind"] = source["platform"]
            if isinstance(error, NotConfigured):
                health(name, kind, True, status="disabled", error=error)
                continue
            if error:
                fallback[key] = source
                health(name, kind, False, len(previous_sources.get(key, [])), error=error, ms=ms, url=url, ran_at=last_ran.get(name, ""))
                continue
            successful.add(key)
            passed = []
            for item in items:
                try:
                    keep, reason = normalise(item, source, registers)
                except (TypeError, AttributeError, ValueError):
                    keep, reason = False, "malformed listing"
                if not keep:
                    dropped[reason] = dropped.get(reason, 0) + 1
                    if reason in {"excluded role or eligibility restriction", "closed or not an opportunity"} and item.get("url"):
                        vetoes.add(item["url"])
                    continue
                item["checked_at"] = NOW_ISO
                passed.append(item)
            passed.sort(key=lambda item: (item["fit"], item.get("posted_at") or ""), reverse=True)
            passed = passed[:source.get("max_items", SET.get("max_per_board", 150))]
            fresh.extend(passed)
            if not source.get("discovered") or passed:
                note = source.get("_diag", "")
                if not note and items and not passed:
                    note = f"Read {len(items)} listings. None met the eligibility and subject rules."
                health(name, kind, True, len(passed), note, ms=ms, url=url)
    finally:
        STOP.set()
        pool.shutdown(wait=True, cancel_futures=True)
        STOP.clear()

    if disc_cfg:
        write_json(DISC_STATE_FILE, {"boards": dict(sorted(disc_state.items()))})
        organisations = {row["org"] for row in disc_state.values() if row.get("status") == "ok"}
        health("Job-board discovery", "discovery", True, error=f"boards found for {len(organisations)} of {len(disc_cfg['employers'])} employers")
    carried = list(cached_matches(previous_sources, fallback))
    before = len(fresh) + len(carried)
    items = [it for it in fresh + carried if it["url"] not in vetoes]
    if before > len(items):
        dropped["conflicting eligibility or closure evidence"] = before - len(items)
    for it in items:
        it["first_seen_at"] = previous.get(it["id"], {}).get("first_seen_at") or NOW_ISO
    live_ids = {it["id"] for it in items}
    items = collapse(items, dropped)
    items.sort(key=lambda it: (it["fit"], it.get("posted_at") or it["first_seen_at"], it["id"]), reverse=True)
    items = items[:SET.get("max_total", 6000)]
    new_count = sum(it["id"] not in previous for it in items)
    write_outputs(items, new_count, dropped)
    archive_closed({k: p for k, p in previous.items()
                    if p.get("source_key") in successful or (p.get("deadline") or "Rolling") < NOW.date().isoformat()}, live_ids)
    watch(items)
    return 0


def source_due(source, last_ran):
    """Run a missed source on the next hourly tick, without exceeding API quotas."""
    hours = int(source.get("every_hours", 1) or 1)
    if hours <= 1:
        return True
    if os.getenv("GOR_RUN_ALL") == "1" and not source.get("strict_schedule"):
        return True
    if not last_ran:
        return True
    try:
        elapsed_hours = (NOW - dt.datetime.fromisoformat(last_ran.replace("Z", "+00:00"))).total_seconds() / 3600
    except ValueError:
        return True
    if os.getenv("GOR_FIXED_SYNC") == "1" and not source.get("strict_schedule"):
        return elapsed_hours >= min(hours, 12) - 0.25
    return elapsed_hours >= hours - 0.10


def cached_matches(previous, fallback):
    """Use recent, previously read adverts when a source is unavailable, and re-apply today's rules."""
    cutoff = NOW - dt.timedelta(hours=SET.get("cache_hours", 36))
    for key, source in fallback.items():
        if not previous.get(key):
            continue
        detail = read_json(DETAILS / f"{key}.json", {})
        for row in previous[key]:
            checked = row.get("checked_at", "")
            if checked < cutoff.isoformat(timespec="seconds").replace("+00:00", "Z"):
                continue
            text = (detail.get(row["id"]) or {}).get("text")
            if not text:
                continue
            candidate = dict(row, text=text, default_country=row.get("country"))
            keep, _ = normalise(candidate, source)
            if keep:
                yield candidate


# ======================================================================== "Coming up": archive and watchlist
OPEN_RX = re.compile(r"applications? (are |is )?(now )?open|apply now|now accepting applications|accepting applications|"
                     r"application (window|period) (is )?open|deadline( for applications)?( is)?:? \d{1,2}", re.I)
CLOSED_RX = re.compile(r"applications? (are |is |have )?(now )?(closed|close[sd]? for)|not (currently )?(open|recruiting|accepting)|"
                       r"(will|is expected to) (re)?open|opens? (in|on|again)|next (round|intake|call)|no (current )?vacancies", re.I)


BADGE_RANK = {"Verified": 0, "Likely": 1, "Check Description": 2}


PLACE_TAIL = re.compile(r"\s+[-–|]\s+.*$|\s*\((?=[^)]*(,|\b(19|20)\d\d\b|summer|winter|spring|autumn|remote|london|new york)).*?\)\s*", re.I)
QUALIFIERS = re.compile(r"\b(19|20)\d\d\b|\b(summer|winter|spring|autumn|fall)\b|\blevel \d\b|\bscqf \d+\b|\bfixed[- ]term\b|\bmaternity cover\b", re.I)


def title_key(title):
    t = PLACE_TAIL.sub(" ", re.sub(r"\s*\(MMJ\)$", "", title or ""))
    t = QUALIFIERS.sub(" ", t)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t.lower())).strip()


def link_key(url):
    p = urlparse(url or "")
    return (p.netloc.lower().removeprefix("www."), (p.path or "/").rstrip("/").lower(), p.query)


def collapse(items, dropped):
    """Group duplicate links and matching titles at the same employer, retaining location variants."""
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        parent[find(i)] = find(j)

    by_key, by_link = {}, {}
    for i, it in enumerate(items):
        org = norm_org(it.get("org", ""))
        tk = title_key(it["title"])
        if org and tk:
            if (tk, org) in by_key:
                union(i, by_key[(tk, org)])
            else:
                by_key[(tk, org)] = i
        lk = link_key(it.get("url"))
        if lk[1] not in ("", "/"):
            if lk in by_link:
                union(i, by_link[lk])
            else:
                by_link[lk] = i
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
            g.sort(key=lambda x: (BADGE_RANK.get(x.get("badge"), 3), not x.get("source_key", "").startswith("prog-"),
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


def archive_closed(previous, live):
    """Listings that closed or expired go into an archive, so recurring schemes show when they last opened."""
    f = DATA / "archive.json"
    try:
        arch = json.loads(f.read_text()) if f.exists() else {"items": []}
    except ValueError:
        arch = {"items": []}
    seen = {(norm_org(a.get("org", "")), a.get("title", "").lower()): a for a in arch["items"] if a.get("funding_or_visa")}
    today = NOW.strftime("%Y-%m-%d")
    for pid, p in previous.items():
        if pid in live or p.get("source_key", "").startswith("preview-"):
            continue
        k = (norm_org(p.get("org", "")), p.get("title", "").lower())
        rec = seen.get(k) or {"title": p.get("title"), "org": p.get("org"), "category": p.get("category"), "fellowship": p.get("fellowship"),
                              "country": p.get("country"), "url": p.get("url"), "first_seen": (p.get("first_seen_at") or "")[:10]}
        rec["last_seen"] = today
        rec["fit"] = p.get("match_score")
        rec["funding_or_visa"] = p["funding_or_visa"]
        seen[k] = rec
    items = sorted(seen.values(), key=lambda a: a.get("last_seen", ""), reverse=True)[:3000]
    write_json(f, {"updated_at": NOW_ISO, "items": items})


def watch(items):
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
    last = prev.get("checked_at", "") if prev.get("schema_version") == 2 else ""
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
                rec["status"] = "ok"
            else:
                rec.update(programme_status(text))
                current = next((it for it in items if it["url"] == canonical(entry["url"])), None)
                if not current and rec["status"] == "upcoming":
                    source = {"name": entry["name"], "key": "watch", "kind": "watch", "country": entry.get("country", "")}
                    current = new_item(source, entry.get("title") or entry["name"], entry["url"], org=entry.get("org"),
                                       location=entry.get("location"), text=text, deadline=rec.get("deadline"))
                    keep, _ = normalise(current, source, upcoming=True)
                    if not keep:
                        current = None
                if not current:
                    return None
                rec["funding_or_visa"] = current["funding_or_visa"]
                if current.get("checked_at"):
                    rec.update(status="open", deadline=current["deadline"], evidence=current["clauses"][0])
        except Exception as e:
            rec.update(status="error", error=scrub(e)[:160], changed_at=old.get("changed_at", ""))
            if old.get("hash"):
                rec["hash"] = old["hash"]
        return rec

    result = {"schema_version": 2, "checked_at": NOW_ISO, "visa": [], "programmes": []}
    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="watch") as pool:
        result["visa"] = list(pool.map(page_check, (dict(e, kind="visa") for e in cfg.get("visa", []))))
        result["programmes"] = [record for record in pool.map(page_check, cfg.get("programmes", []))
                                if record and record.get("funding_or_visa")]
    write_json(out_file, result)
    ok = sum(1 for x in result["visa"] + result["programmes"] if x.get("status") != "error")
    print(f"watchlist: {ok}/{len(result['visa']) + len(result['programmes'])} pages checked")


DETAIL_FIELDS = ("fellowship", "intl", "checks", "field", "role", "langs", "brand", "variants", "also",
                 "hours", "country", "remote", "badge", "signals", "clauses", "salary", "visa_pay",
                 "posted_at", "first_seen_at", "checked_at", "source_key", "domain", "team")


def read_json(file, default):
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_text(file, text):
    file.parent.mkdir(parents=True, exist_ok=True)
    if file.exists() and file.read_text(encoding="utf-8") == text:
        return
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=file.parent, delete=False) as tmp:
        tmp.write(text)
    Path(tmp.name).replace(file)


def write_json(file, data):
    write_text(file, json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def public_item(it):
    return {
        "id": it["id"],
        "title": it["title"],
        "organization": it["org"],
        "category": it["pillar"],
        "location": it["location"],
        "region": it["region"],
        "funding_or_visa": it["funding_or_visa"],
        "deadline": it["deadline"],
        "posted_date": (it.get("posted_at") or "")[:10],
        "url": it["url"],
        "source": it["source"],
        "match_score": it["fit"],
        "matched_keywords": it["fit_terms"],
        "summary": it["summary"],
    }


def write_outputs(items, new_count, dropped):
    DATA.mkdir(parents=True, exist_ok=True)
    DETAILS.mkdir(parents=True, exist_ok=True)
    max_chars = SET.get("max_detail_chars", 5000)

    shards = {}
    for it in items:
        shards.setdefault(it["source_key"], {})[it["id"]] = {"text": it["text"][:max_chars]}
    for key, content in shards.items():
        write_json(DETAILS / f"{key}.json", content)
    public = [public_item(it) for it in items]
    metadata = {it["id"]: {"listing_type": it["category"], **{k: it[k] for k in DETAIL_FIELDS if k in it}}
                for it in items}
    write_json(DATA / "opportunities.json", {"schema_version": 2, "generated_at": NOW_ISO,
                                           "count": len(public), "items": public, "metadata": metadata})
    for file in DETAILS.glob("*.json"):
        if file.stem not in shards:
            file.unlink()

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
        "by_category": count(lambda i: i.get("pillar")), "by_region": count(lambda i: i.get("region")),
        "by_field": count(lambda i: i.get("field")), "by_role": count(lambda i: i.get("role")), "by_badge": count(lambda i: i.get("badge")),
        "by_visa_pay": count(lambda i: (i.get("visa_pay") or {}).get("status")),
        "strong_matches": sum(1 for i in items if (i.get("fit") or 0) >= 60),
        "remote": sum(1 for it in items if it.get("remote")), "with_salary": sum(1 for it in items if it.get("salary")),
        "dropped": dropped, "dropped_languages": dict(sorted(LANG_DROPS.items(), key=lambda x: -x[1])), "sources": HEALTH, "history": ([run] + prev_stats.get("history", []))[:48],
    }
    write_json(DATA / "stats.json", stats)

    od = json.loads(OUTREACH_SRC.read_text())
    for f in od["fields"]:
        assert f["name"] in classifier.FIELDS, f["name"]
        for t in f["templates"]:
            assert "{{Role}}" in t["body"] or "{{Organization}}" in t["body"], t["name"]
    write_json(DATA / "outreach_directory.json", od)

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
        desc = " · ".join(x for x in [it.get("org"), it.get("location"), it.get("salary"), it.get("funding_or_visa"), vp,
                                      f"Match {it['fit']}" if it.get("fit") is not None else ""] if x)
        parts.append(f"<item><title>{xml_escape(it['title'] + (' at ' + it['org'] if it.get('org') else ''))}</title><link>{xml_escape(it.get('url', ''))}</link>"
                     f"<guid isPermaLink=\"false\">{it['id']}</guid><pubDate>{when.strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate>"
                     f"<description>{xml_escape(desc)}</description></item>")
    parts.append("</channel></rss>")
    write_text(path, "".join(parts))


if __name__ == "__main__":
    sys.exit(run())
