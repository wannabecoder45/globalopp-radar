"""Shared advertisement normalisation used by the scraper adapters."""

import datetime as dt
import hashlib
import html
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from bs4 import BeautifulSoup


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


def deep_link(url):
    """True when the link points at one opening (a path below the site's job index, or an id parameter), not a homepage."""
    try:
        p = urlparse(url or "")
    except ValueError:
        return False
    if p.scheme not in ("https", "http") or not p.hostname or p.username or p.password:
        return False
    if ID_PARAM.search(p.query or ""):
        return True
    segs = [s for s in (p.path or "").split("/") if s]
    return bool(segs) and not (len(segs) == 1 and segs[0].lower() in GENERIC_PATHS)


def canonical(url):
    if not url:
        return ""
    if not isinstance(url, str):
        return ""
    try:
        p = urlparse(url.strip())
    except ValueError:
        return ""
    if p.scheme.lower() not in ("https", "http") or not p.hostname or p.username or p.password:
        return ""
    # drop tracking parameters only; ids such as ?ref=ENG422 or ?gh_jid=123 identify the listing
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not re.match(r"(utm_|gh_src$|lever-(source|origin)|fbclid$|gclid$|mc_cid$|mc_eid$)", k, re.I)]
    host = p.netloc.lower()
    if host.endswith("indeed.com"):
        q = [(k, v) for k, v in q if k == "jk"]
    elif host.endswith("totaljobs.com"):
        q = []
    return urlunparse((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/") or "/", "", urlencode(sorted(q)), ""))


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
