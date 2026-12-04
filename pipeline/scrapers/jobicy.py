"""jobicy remote listings API."""

import re
from .common import money, text_of


def fetch(ctx, src, add):
    url = "https://jobicy.com/api/v2/remote-jobs"
    for q in src.get("searches", ["intern"]):
        for j in ctx.polite_get(url, params={"count": 50, "tag": q}).json().get("jobs", []):
            types = " ".join(j.get("jobType") or []) if isinstance(j.get("jobType"), list) else str(j.get("jobType") or "")
            lo, hi, cur = j.get("annualSalaryMin"), j.get("annualSalaryMax"), j.get("salaryCurrency") or ""
            add(j.get("jobTitle"), j.get("url"), j.get("companyName", ""), j.get("jobGeo", ""), text_of(j.get("jobDescription") or j.get("jobExcerpt") or ""),
                j.get("pubDate"), intern_type=bool(re.search(r"intern", types, re.I)), salary=money(cur, lo, hi, "a year") if lo and cur else "")
    return url
