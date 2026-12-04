"""Optional Google Jobs results from SerpApi."""

import datetime as dt
import os
import re

from requests import RequestException

import focus


ENDPOINT = "https://serpapi.com/search.json"
AGE = re.compile(r"(\d+)\+?\s*(hour|day|week|month)s? ago$", re.I)


def fetch(ctx, src):
    key = os.getenv("SERPAPI_KEY")
    if not key:
        raise ctx.NotConfigured("needs a key: add SERPAPI_KEY to GitHub Actions secrets for the optional SerpApi searches")
    candidates, failures = [], 0
    for query in src["queries"][:4]:
        try:
            result = ctx.polite_get(ENDPOINT, tries=1, params=dict(engine="google_jobs", api_key=key, hl="en", **query)).json()
        except RequestException:
            failures += 1
            continue
        if result.get("error") and result.get("search_metadata", {}).get("status") != "Success":
            failures += 1
            continue
        for row in result.get("jobs_results", []):
            title = row.get("title") or ""
            if not focus.relevant_title(title):
                continue
            link = ctx.jsearch_link({"apply_options": [{"apply_link": entry.get("link"), "publisher": entry.get("title")}
                                                       for entry in row.get("apply_options") or []]})
            if not link or not ctx.deep_link(link):
                continue
            meta = row.get("detected_extensions") or {}
            age = AGE.search(meta.get("posted_at") or "")
            elapsed = int(age[1]) * {"hour": 1, "day": 24, "week": 168, "month": 720}[age[2].lower()] if age else 0
            posted = (ctx.NOW - dt.timedelta(hours=elapsed)).isoformat() if age else ""
            lines = [row.get("description") or ""]
            lines.extend(text for group in row.get("job_highlights") or [] for text in group.get("items") or [] if isinstance(text, str))
            candidates.append(ctx.new_item(src, title, link, org=row.get("company_name"), location=row.get("location"),
                                           text=ctx.text_of("\n\n".join(lines)), salary=meta.get("salary") or "", posted=posted))
    if failures == len(src["queries"][:4]):
        raise RuntimeError("SerpApi searches failed; check the key and account quota")
    return ENDPOINT, candidates
