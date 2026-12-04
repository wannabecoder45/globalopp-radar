"""Bounded discovery from public employer career indexes and specialist feeds."""

from bs4 import BeautifulSoup
from requests import RequestException

import focus
from .adverts import advert, enrich, public_links


def _read_details(ctx, src, prospects, *, retain_feed_text):
    out = []
    for row in prospects[:src.get("detail_limit", 12)]:
        try:
            detail = advert(ctx, row["url"])
        except (RequestException, RuntimeError):
            if not retain_feed_text:
                continue
        else:
            enrich(ctx, row, detail)
        if row.get("org") and row.get("text"):
            out.append(row)
    if prospects and not out and not retain_feed_text:
        raise RuntimeError("matching adverts could not be read")
    return out


def rss(ctx, src):
    url, rows = ctx.fetch_feed(src)
    prospects = [row for row in rows if row["url"] and focus.relevant_title(row["title"])]
    for row in prospects:
        row["title"] = ctx.english_half(row["title"])
    prospects.sort(key=lambda row: bool(focus.DATA.search(row["title"]) or focus.OSINT.search(row["title"])
                                        or focus.ACADEMIC.search(row["title"])), reverse=True)
    return url, _read_details(ctx, src, prospects, retain_feed_text=True)


def index(ctx, src):
    url = src["url"]
    if not ctx.robots_ok(url):
        raise RuntimeError("robots.txt disallows the careers index")
    html = BeautifulSoup(ctx.polite_get(url, tries=2).text, "html.parser")
    found = {}
    for link, address in public_links(ctx, html, url, src["link_regex"], same_host=not src.get("external_links")):
        title = (link.select_one("h2, h3, h4") or link).get_text(" ", strip=True)
        if not focus.relevant_title(title) or address in found:
            continue
        card = link.find_parent(["article", "tr", "li"]) or link.parent
        context = ctx.text_of(str(card))
        found[address] = ctx.new_item(src, ctx.english_half(title), address, text=context, location=src.get("location", ""),
                                      deadline=ctx.deadline_in(context))
    return url, _read_details(ctx, src, list(found.values()), retain_feed_text=False)
