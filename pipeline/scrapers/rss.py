"""Rss opportunity source."""


import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

from requests import RequestException

from radar_rules import classify_topic, clean

from .common import new_item, text_of
from .structured import hydrate


def fetch(ctx, src):
    raw = ctx.polite_get(src["url"]).text
    start = min([i for i in (raw.find("<rss"), raw.find("<feed"), raw.find("<rdf")) if i >= 0] or [0])
    raw = raw[start:]
    # escape stray ampersands outside CDATA sections (inside CDATA they're literal text)
    parts = re.split(r"(<!\[CDATA\[.*?\]\]>)", raw, flags=re.S)
    raw = "".join(pt if pt.startswith("<![CDATA[") else re.sub(r"&(?!(amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", pt) for pt in parts)
    try:
        root = ET.fromstring(raw.encode("utf-8", "ignore"))
    except ET.ParseError:
        return src["url"], with_details(ctx, src, ctx.loose_feed(src, raw))
    if root.tag.rsplit("}", 1)[-1].lower() not in {"rss", "rdf", "feed"}:
        raise RuntimeError("response is not an RSS or Atom feed")
    ns = {"a": "http://www.w3.org/2005/Atom", "c": "http://purl.org/rss/1.0/modules/content/"}
    out = []
    for e in root.findall(".//{*}item") or root.findall(".//a:entry", ns):
        g = lambda tag: (e.findtext(tag) or e.findtext(f"a:{tag}", namespaces=ns) or "").strip()
        link = g("link")
        if not link:
            le = e.find("a:link", ns)
            link = le.get("href", "") if le is not None else ""
        text = text_of(e.findtext("c:encoded", namespaces=ns) or g("description") or g("summary") or g("content"))
        title, where = g("title"), src.get("location", "")
        if src.get("title_location"):
            m = re.match(r"^(.*\S)\s*\(([^()]+)\)\s*$", title)
            if m:
                title, where = m.group(1), ", ".join(m.group(2).split(", ")[:2])
        if src.get("title_must") and not re.search(src["title_must"], title or "", re.I):
            continue                       # feeds that mix vacancies with news, events and calls for papers
        org, where = ctx.feed_org_place(src, text, where)
        title = ctx.with_org(src, title, org)
        it = new_item(src, title, urljoin(src["url"], link) if link else "", org=org, text=text,
                      posted=g("pubDate") or g("published") or g("updated"), location=where)
        dl = ctx.deadline_in(text)
        if dl:
            it["deadline"] = dl
        out.append(it)
    return src["url"], with_details(ctx, src, out)


def with_details(ctx, src, items):
    if not src.get("details"):
        return items
    budget = src.get("detail_limit", 12)
    for item in sorted(items, key=lambda row: classify_topic(clean(row["title"]), []) is None):
        if not budget:
            break
        if not item["url"] or not ctx.worth_reading(item["title"]):
            continue
        budget -= 1
        try:
            hydrate(ctx, item)
        except (RequestException, RuntimeError):
            continue
        item["deadline"] = item.get("deadline") or ctx.deadline_in(item["text"])
        if not item["org"] or not item["location"]:
            org, location = ctx.feed_org_place(src, item["text"], item["location"])
            item["org"] = item["org"] or org
            item["location"] = item["location"] or location
    return items
