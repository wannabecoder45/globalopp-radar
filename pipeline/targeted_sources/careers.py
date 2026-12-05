"""Bounded discovery from public employer career indexes and specialist feeds."""

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from requests import RequestException

import focus
from .adverts import advert, enrich, public_links, with_schedule


CLOSED_JOB = re.compile(
    r"\b(?:no longer accepting applications|this (?:job|vacancy|position) (?:has|is) (?:now )?closed|"
    r"applications?(?: for [^.!?\n]{1,80})? (?:are|have) (?:now )?closed)\b", re.I,
)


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


def cards(ctx, src):
    """Read boards whose vacancy cards expose employer, location and closing date."""
    url = src["url"]
    found = {}
    for page in [url, *src.get("more_urls", [])]:
        if not ctx.robots_ok(page):
            raise RuntimeError("robots.txt disallows the vacancy index")
        soup = BeautifulSoup(ctx.polite_get(page, tries=2).text, "html.parser")
        if src.get("index_selector") and not soup.select_one(src["index_selector"]):
            raise RuntimeError("the vacancy index layout has changed")
        for card in soup.select(src["card_selector"]):
            link = card if card.name == "a" else card.select_one(src["link_selector"])
            heading = card.select_one(src["title_selector"])
            if not link or not link.get("href") or not heading:
                continue
            title = ctx.one_line(heading.get_text(" ", strip=True), 200)
            if src.get("title_must") and not re.search(src["title_must"], title, re.I):
                continue
            href = link["href"]
            if src.get("link_rewrite"):
                old, new = src["link_rewrite"]
                href = href.replace(old, new, 1)
            address = ctx.canonical(urljoin(page, href))
            if address in found or not ctx.deep_link(address):
                continue
            fields = {}
            for field in ("org", "location", "salary", "deadline", "posted", "schedule"):
                selector = src.get(f"{field}_selector")
                node = card.select_one(selector) if selector else None
                fields[field] = node.get_text(" ", strip=True) if node else ""
            if "allowed_countries" in src and ctx.geo.parse_location(fields["location"])[0] not in src["allowed_countries"]:
                continue
            text = with_schedule(ctx.text_of(str(card)), fields["schedule"])
            deadline = ctx.deadline_in(f'Deadline: {fields["deadline"]}') or ctx.iso(fields["deadline"])[:10] or ctx.deadline_in(text)
            if deadline and deadline < ctx.NOW.date().isoformat():
                continue
            row = ctx.new_item(src, title, address, org=fields["org"], location=fields["location"] or src.get("location", ""),
                               text=text, posted=fields["posted"], salary=fields["salary"], deadline=deadline)
            if src.get("apply_selector"):
                apply = card.select_one(src["apply_selector"])
                target = ctx.canonical(urljoin(page, apply["href"])) if apply and apply.get("href") else ""
                if ctx.deep_link(target) and not ctx.same_site(address, target):
                    row["apply_url"] = target
            found[address] = row
    rows = list(found.values())
    for row in rows[:src.get("detail_limit", 20)]:
        try:
            detail = advert(ctx, row["url"], apply_selector=src.get("detail_apply_selector", ""))
        except (RequestException, RuntimeError):
            continue
        index_text, index_org = row["text"], row["org"]
        enrich(ctx, row, detail)
        if index_org:
            row["org"] = index_org
        if row["text"] != index_text:
            row["text"] = f'{row["text"]}\n\n{index_text}'
    return url, [row for row in rows if not CLOSED_JOB.search(row["text"])
                 and (not row.get("deadline") or row["deadline"] >= ctx.NOW.date().isoformat())]


def inline_opening(ctx, src):
    """A specific rolling or dated opening advertised directly on a careers page."""
    url = src["url"]
    if not ctx.robots_ok(url):
        raise RuntimeError("robots.txt disallows the careers page")
    soup = BeautifulSoup(ctx.polite_get(url, tries=2).text, "html.parser")
    for heading in soup.select(src["title_selector"]):
        title = heading.get_text(" ", strip=True)
        if not re.search(src["title_must"], title, re.I):
            continue
        siblings = []
        for node in heading.find_next_siblings():
            if node.name in {"h1", "h2", heading.name}:
                break
            siblings.append(str(node))
        body = soup.select_one(src["text_selector"]) if src.get("text_selector") else None
        text = ctx.text_of(str(body) if body else "\n".join(siblings))
        deadline = ctx.deadline_in(text)
        if CLOSED_JOB.search(text):
            return url, []
        if not deadline and not re.search(r"\b(?:rolling|reviewed as they arrive|applications? (?:are )?open)\b", text, re.I):
            return url, []
        return url, [ctx.new_item(src, title, url, location=src.get("location", ""), text=text, deadline=deadline)]
    return url, []
