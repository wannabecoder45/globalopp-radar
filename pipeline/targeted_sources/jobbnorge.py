"""Jobbnorge's public vacancy API for relevant Norwegian research jobs."""

from urllib.parse import urljoin, urlsplit
import re

from requests import RequestException

import focus
from .adverts import advert, enrich


URL = "https://publicapi.jobbnorge.no/v1/Jobs"
SITE = "https://www.jobbnorge.no"


def fetch(ctx, src):
    rows, completed = {}, 0
    for term in src["queries"]:
        try:
            data = ctx.polite_get(URL, params={"term": term, "results": 25}, tries=2).json()
        except RequestException:
            continue
        if not isinstance(data, list):
            raise RuntimeError("Jobbnorge returned an unexpected result")
        completed += 1
        for entry in data:
            title = entry.get("title") or ""
            if entry.get("isInternal") or not focus.relevant_title(title):
                continue
            address = urljoin(SITE, entry.get("link") or "")
            if not ctx.deep_link(address) or urlsplit(address).hostname not in {"jobbnorge.no", "www.jobbnorge.no"}:
                continue
            if match := re.search(r"/(?:stilling|job)/(\d+)", urlsplit(address).path):
                address = f"{SITE}/en/available-jobs/job/{match[1]}"
            closing = ctx.deadline_in("Closing date: " + (entry.get("deadline") or ""))
            rows[address] = ctx.new_item(src, ctx.english_half(title), address, org=entry.get("employer"),
                                         location=entry.get("location"), default_country="NO",
                                         text=ctx.text_of(entry.get("summary") or ""),
                                         deadline=closing or ctx.iso(entry.get("deadline"))[:10])
    if not completed:
        raise RuntimeError("Jobbnorge vacancy searches could not be read")
    for row in list(rows.values())[:src.get("detail_limit", 12)]:
        try:
            enrich(ctx, row, advert(ctx, row["url"]))
        except (RequestException, RuntimeError):
            continue
    return URL, list(rows.values())
