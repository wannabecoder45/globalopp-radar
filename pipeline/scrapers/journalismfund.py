"""Application rounds published by Journalismfund Europe."""

from urllib.parse import urljoin

from bs4 import BeautifulSoup
from requests import RequestException

from .common import canonical, new_item
from .structured import same_host, read


def fetch(ctx, source):
    url = source["url"]
    if not ctx.robots_ok(url):
        raise RuntimeError("robots.txt disallows the Journalismfund Europe grants index")
    html = ctx.polite_get(url, tries=2).text
    soup = BeautifulSoup(html, "html.parser")
    out, seen, attempted, failed = [], set(), 0, 0
    for heading in soup.select("main h2, main h3, #main-content h2, #main-content h3"):
        title = heading.get_text(" ", strip=True)
        if not ctx.worth_reading(title) and "grant" not in title.lower():
            continue
        card = heading.find_parent("article") or heading.parent
        if not card:
            continue
        link = card.find("a", href=True)
        if not link and card.parent:
            card = card.parent
            link = card.find("a", href=True)
        if not link:
            continue
        address = canonical(urljoin(url, link["href"]))
        if not address or address == canonical(url) or not same_host(address, url) or address in seen:
            continue
        seen.add(address)
        attempted += 1
        try:
            detail = read(ctx, address)["text"]
        except (RequestException, RuntimeError):
            failed += 1
            continue
        deadline = ctx.deadline_in(card.get_text(" ", strip=True)) or ctx.deadline_in(detail)
        if deadline:
            out.append(new_item(source, title, address, text=detail, location="Europe", deadline=deadline))
    if attempted and attempted == failed:
        raise RuntimeError("grant pages could not be read")
    return url, out
