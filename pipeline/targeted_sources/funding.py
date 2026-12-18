"""Official reporting grants, fellowships, and application calls."""

import re

from bs4 import BeautifulSoup
from requests import RequestException

from .adverts import advert, public_links


ROLLING = re.compile(r"\b(?:rolling (?:basis|deadline)|applications? throughout the year|no (?:fixed |application )?deadline)\b", re.I)
APPLY = re.compile(r"\b(?:apply (?:now|today|here)|apply for (?:a|this) grant|how to apply|"
                   r"accept(?:s|ing)? (?:applications?|(?:grant )?proposals?)|"
                   r"submit (?:an? |your )?(?:application|proposal)|(?:this )?grant opportunity is now open)\b", re.I)
CLOSED = re.compile(r"\b(?:applications? (?:for this (?:round|call) )?(?:(?:are|is|have) )?(?:now )?closed|"
                    r"(?:this call|this round) is closed|no longer accepting applications?)\b", re.I)


def fetch(ctx, src):
    url = src["url"]
    detail = advert(ctx, url)
    text = detail["text"]
    state = ctx.programme_status(text)
    # Some providers put the application deadline after the date on their timeline.
    timeline = re.compile(rf"{ctx.DATE_PAT}[^.\n]{{0,64}}\b(?:application deadline|applications? close)\b", re.I)
    dated = [d.isoformat() for match in timeline.finditer(text) if (d := ctx.parse_day(match["date"]))]
    closing = state["deadline"] or detail["deadline"] or min(dated, default="")
    if src.get("deadline_pattern"):
        # Only the labelled deadline for this competition. Ignore unrelated dates on the same page.
        found = re.search(src["deadline_pattern"], text, re.I)
        closing = ctx.deadline_in("Deadline " + found[1]) if found else ""
        if not closing:
            return url, []
    if CLOSED.search(text) or state["status"] == "upcoming":
        return url, []
    if closing and closing < ctx.NOW.date().isoformat() and ROLLING.search(text) and APPLY.search(text):
        closing = ""  # an older round's date sometimes appears below an active rolling call
    elif closing and closing < ctx.NOW.date().isoformat():
        return url, []
    if not closing and not (ROLLING.search(text) and APPLY.search(text)):
        return url, []
    return url, [ctx.new_item(src, src["title"], url, location=src.get("location", ""), text=text,
                              posted=detail["posted_at"], deadline=closing, category_hint=src.get("category", "fellowship"))]


def journalismfund(ctx, src):
    url = src["url"]
    if not ctx.robots_ok(url):
        raise RuntimeError("robots.txt disallows the grant index")
    soup = BeautifulSoup(ctx.polite_get(url, tries=2).text, "html.parser")
    out, seen, failed = [], set(), 0
    for heading in soup.select(".teaser__content h2, .teaser__content h3"):
        title = heading.get_text(" ", strip=True)
        card = heading.find_parent(class_="teaser-inner")
        if not card:
            continue
        link = next(public_links(ctx, card, url, r"/[^/?#]+$"), None)
        if not link or link[1] in seen:
            continue
        deadline = ctx.deadline_in(card.get_text(" ", strip=True))
        if not deadline or deadline < ctx.NOW.date().isoformat():
            continue
        address = link[1]
        seen.add(address)
        try:
            detail = advert(ctx, address)
        except (RequestException, RuntimeError):
            failed += 1
            continue
        if not CLOSED.search(detail["text"]):
            out.append(ctx.new_item(src, title, address, text=detail["text"], location="Europe",
                                    deadline=deadline, category_hint="fellowship"))
    if seen and len(seen) == failed:
        raise RuntimeError("grant details could not be read")
    return url, out
