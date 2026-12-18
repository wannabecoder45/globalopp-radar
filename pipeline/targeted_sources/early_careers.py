"""UK graduate and internship listings plus specialist remote feeds."""

import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from requests import RequestException

from .adverts import advert, enrich, with_schedule
from .careers import CLOSED_JOB
from .rotation import DOMAIN, EARLY, FOREIGN_ONLY


def _index(ctx, src):
    url = src["url"]
    if not ctx.robots_ok(url):
        raise RuntimeError("robots.txt disallows the vacancy index")
    return BeautifulSoup(ctx.polite_get(url, tries=2).content, "html.parser")


def _link(ctx, src, a):
    if not a:
        return ""
    url = urljoin(src["url"], a.get("href") or "")
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname != urlsplit(src["url"]).hostname:
        return ""
    return ctx.canonical(url) if ctx.deep_link(url) else ""


def gradcracker(ctx, src):
    soup = _index(ctx, src)
    cards = soup.select("article[data-search-result]:not([aria-hidden=true])")
    if not cards:
        raise RuntimeError("no Gradcracker job cards found")
    rows = {}
    for card in cards:
        link = card.select_one("h2 a[href]")
        url = _link(ctx, src, link)
        if not url or not re.search(r"/(?:graduate-job|work-placement-internship)/\d+/", url):
            continue
        title = link.get_text(" ", strip=True)
        if not DOMAIN.search(title) or re.search(r"\b(?:engineer\w*|technician|data cent(?:re|er)|sales|clinical)\b", title, re.I):
            continue
        label = link.get("aria-label") or ""
        org = label.partition(" opportunity with ")[2] or urlsplit(url).path.split("/")[3].replace("-", " ").title()
        fields = {term.get_text(" ", strip=True): value.get_text(" ", strip=True)
                  for term in card.select("dl dt") if (value := term.find_next_sibling("dd"))}
        deadline = ctx.deadline_in("Deadline " + fields.get("Deadline", ""))
        if deadline and deadline < ctx.NOW.date().isoformat():
            continue
        pay = fields.get("Salary", "")
        text = "\n".join(f"{k}: {v}" for k, v in fields.items())
        rows[url] = ctx.new_item(src, title, url, org=org, location=fields.get("Location", ""),
                                 text=text, deadline=deadline, salary=pay if re.search(r"\d", pay) else "")
    return src["url"], list(rows.values())


def remote_worker(ctx, src):
    soup = _index(ctx, src)
    cards = soup.select("li.job")
    if not cards:
        raise RuntimeError("no Remote Worker job cards found")
    rows = {}
    for card in cards:
        link = card.select_one(".jt a[href]")
        url = _link(ctx, src, link)
        if not url or "/jobs/" not in url:
            continue
        title = link.get_text(" ", strip=True)
        if not (EARLY.search(title) or DOMAIN.search(title) or ctx.worth_reading(title)):
            continue
        def field(selector):
            el = card.select_one(selector)
            return el.get_text(" ", strip=True) if el else ""
        place = field(".pat")
        salary = field(".pay")
        rows[url] = ctx.new_item(src, title, url, org=field(".m a"), location=place, text=card.get_text(" ", strip=True),
                                 salary=salary if re.search(r"\d", salary) else "")
    # Read contracts for internships before other roles. Never infer hours from a remote tag.
    candidates = sorted(rows.values(), key=lambda r: (not EARLY.search(r["title"]), "remote" not in r["location"].lower()))
    for row in candidates[:src.get("detail_limit", 12)]:
        try:
            detail = advert(ctx, row["url"])
        except (RequestException, RuntimeError):
            continue
        enrich(ctx, row, detail)
        # Aggregators often set a later generic expiry than the employer's actual deadline.
        dates = [d for d in (ctx.deadline_in(row["text"]), row.get("deadline")) if d]
        row["deadline"] = min(dates, default="")
    return src["url"], [r for r in candidates if not CLOSED_JOB.search(r["text"])]


def remote_feed(ctx, src):
    """Read the location, contract, publisher and expiry fields specific to each feed."""
    url = src["url"]
    if not ctx.robots_ok(url):
        raise RuntimeError("robots.txt disallows the jobs feed")
    root = ET.fromstring(ctx.polite_get(url, tries=2).content)
    if root.find("channel") is None:
        raise RuntimeError("not an RSS job feed")
    out = []
    for el in root.iter("item"):
        title = el.findtext("title") or ""
        link = el.findtext("link") or ""
        text = ctx.text_of(el.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or el.findtext("description") or "")
        if src["provider"] == "wwr":
            org, separator, name = title.partition(": ")
            title, org = (name, org) if separator else (title, "")
            where = el.findtext("region") or el.findtext("country") or ""
            text = with_schedule(text, el.findtext("type"))
        else:
            org, _, where = ctx.text_of(el.findtext("description") or "").partition("⚲")
        if (not ctx.remote_geo_ok(where) or FOREIGN_ONLY.search(where)
                or not ctx.worth_reading(title) or urlsplit(link).scheme != "https"):
            continue
        deadline = ctx.iso(el.findtext("expires_at"))[:10] or ctx.deadline_in(text)
        out.append(ctx.new_item(src, title, link, org=org.strip(), location=f"Remote ({where.strip()})" if where.strip() else "Remote",
                                text=text, posted=el.findtext("pubDate"), deadline=deadline))
    return url, out
