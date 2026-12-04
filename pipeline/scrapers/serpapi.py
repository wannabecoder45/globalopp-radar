"""Quota-limited Google Jobs results from the optional SerpApi integration."""

import datetime as dt
import os
import re

from .common import new_item, text_of

URL = "https://serpapi.com/search.json"
AGE = re.compile(r"(\d+)\+?\s*(hour|day|week|month)s? ago$", re.I)


def reported_date(now, value):
    match = AGE.search(value or "")
    if not match:
        return ""
    count, unit = int(match[1]), match[2].lower()
    return now - dt.timedelta(hours=count * {"hour": 1, "day": 24, "week": 168, "month": 720}[unit])


def fetch(ctx, src):
    key = os.environ.get("SERPAPI_KEY")
    if not key:
        raise ctx.NotConfigured("needs a free key: add the SERPAPI_KEY repository secret")
    out = []
    for search in src["searches"]:
        params = dict(engine="google_jobs", api_key=key, hl="en", **search)
        response = ctx.polite_get(URL, tries=2, params=params).json()
        if response.get("error") and response.get("search_metadata", {}).get("status") != "Success":
            raise RuntimeError(ctx.scrub(response["error"]))
        for row in response.get("jobs_results", []):
            title = row.get("title") or ""
            if not ctx.worth_reading(title):
                continue
            options = row.get("apply_options") or []
            link = next((opt.get("link") for opt in options if opt.get("link") and ctx.deep_link(opt["link"])), "")
            if not link:
                continue
            body = [row.get("description") or ""]
            body.extend(
                item for group in row.get("job_highlights") or []
                for item in group.get("items") or [] if isinstance(item, str)
            )
            attrs = row.get("detected_extensions") or {}
            out.append(new_item(src, title, link, org=row.get("company_name"), location=row.get("location"),
                                text=text_of("\n\n".join(body)), posted=reported_date(ctx.NOW, attrs.get("posted_at")),
                                salary=attrs.get("salary") or ""))
    return URL, out
