"""Targeted vacancy searches on AcademicTransfer, followed by full doctoral adverts."""

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from requests import RequestException

from .common import canonical, new_item, one_line, text_of
from .structured import hydrate, same_host

DETAIL = re.compile(r"/(?:en|nl)/jobs/\d+/")


def fetch(ctx, source):
    url = source["url"]
    if not ctx.robots_ok(url):
        raise RuntimeError("robots.txt disallows AcademicTransfer search")
    rows = {}
    errors = 0
    for query in source.get("queries", []):
        try:
            html = ctx.polite_get(url, params={"q": query}, tries=2).text
        except RequestException:
            errors += 1
            continue
        soup = BeautifulSoup(html, "html.parser")
        for anchor in soup.select("a[href]"):
            link = canonical(urljoin(url, anchor["href"]))
            if not DETAIL.search(link) or not same_host(link, url) or link in rows:
                continue
            card = anchor.find_parent(["article", "li"]) or anchor.parent
            heading = card.select_one("h2, h3, h4") if card else None
            title = one_line(anchor.get_text(" ", strip=True) or (heading.get_text(" ", strip=True) if heading else ""), 180)
            if not title:
                title = link.rsplit("/", 1)[-1].replace("-", " ")
            if not ctx.worth_reading(title):
                continue
            rows[link] = new_item(source, title, link, text=text_of(str(card)), default_country="NL")
    if errors == len(source.get("queries", [])):
        raise RuntimeError("AcademicTransfer searches failed")
    out = []
    for item in list(rows.values())[:source.get("detail_limit", 30)]:
        try:
            hydrate(ctx, item, strict=True)
        except (RequestException, RuntimeError):
            continue
        if not item["org"]:
            match = re.search(r"(?im)^\s*(?:employer|organisation|organization)\s*:?\s*([^\n]+)", item["text"])
            if match:
                item["org"] = one_line(match[1], 120)
        out.append(item)
    return url, out
