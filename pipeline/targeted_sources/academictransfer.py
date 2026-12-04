"""AcademicTransfer topic searches followed by the full advertised vacancy."""

from bs4 import BeautifulSoup
from requests import RequestException

import focus
from .adverts import advert, enrich, public_links


def fetch(ctx, src):
    url = src["url"]
    if not ctx.robots_ok(url):
        raise RuntimeError("robots.txt disallows AcademicTransfer searches")
    candidates, answered = {}, 0
    for query in src["queries"]:
        try:
            html = ctx.polite_get(url, params={"q": query}, tries=2).text
        except RequestException:
            continue
        answered += 1
        cards = BeautifulSoup(html, "html.parser")
        for link, address in public_links(ctx, cards, url, r"/(?:en|nl)/jobs/\d+/"):
            if address in candidates:
                continue
            card = link.find_parent(["article", "li"]) or link.parent
            heading = card.select_one("h2, h3, h4") if card else None
            title = link.get_text(" ", strip=True) or (heading.get_text(" ", strip=True) if heading else "")
            if not title:
                title = address.rstrip("/").rsplit("/", 1)[-1].replace("-", " ")
            if focus.relevant_title(title):
                candidates[address] = ctx.new_item(src, title, address, default_country="NL", text=ctx.text_of(str(card)))
    if not answered:
        raise RuntimeError("AcademicTransfer topic searches failed")
    ready = []
    ordered = sorted(candidates.values(), key=lambda it: bool(focus.ACADEMIC.search(it["title"])), reverse=True)
    for item in ordered[:src.get("detail_limit", 22)]:
        try:
            enrich(ctx, item, advert(ctx, item["url"]))
        except (RequestException, RuntimeError):
            continue
        if not item["org"]:
            # The card has the university as a separate line when JobPosting markup omits it.
            match = ctx.ORG_RX.search(item["text"])
            if match:
                item["org"] = ctx.one_line(match[0], 120)
        if item["org"]:
            ready.append(item)
    return url, ready
