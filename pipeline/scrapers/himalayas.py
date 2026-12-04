"""himalayas remote listings API."""

import datetime as dt
from .common import text_of


def fetch(ctx, src, add):
    # free public API: jobs may be shown with a visible Himalayas credit and its own apply link (applicationLink)
    url = "https://himalayas.app/jobs/api/search"
    for q in src.get("searches", []):
        for page in range(1, int(src.get("pages", 1)) + 1):
            rows = ctx.polite_get(url, params={"q": q, "country": src.get("open_to", "GB"), "sort": "recent", "page": page}).json().get("jobs", [])
            for j in rows:
                places = [l.get("name", "") for l in j.get("locationRestrictions") or [] if isinstance(l, dict)]
                when = dt.datetime.fromtimestamp(int(j["pubDate"]), dt.timezone.utc).isoformat() if str(j.get("pubDate") or "").isdigit() else ""
                lo, hi, cur = j.get("minSalary"), j.get("maxSalary"), j.get("currency") or ""
                pay = f"{cur} {lo:,}–{hi:,}".strip() if isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and lo and hi else ""
                add(j.get("title"), j.get("applicationLink") or j.get("guid"), j.get("companyName", ""), ", ".join(places) or "Worldwide",
                    text_of(j.get("description") or j.get("excerpt") or ""), when, intern_type=j.get("employmentType") == "Intern", salary=pay)
            if len(rows) < 20:
                break
    return url
