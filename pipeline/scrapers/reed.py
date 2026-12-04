"""Reed opportunity source."""


import os
import requests
from .common import iso, money, new_item, text_of


def fetch(ctx, src):
    key = os.getenv("REED_API_KEY")
    if not key:
        raise ctx.NotConfigured("needs a free key: add the REED_API_KEY secret (see README)")
    out, errors = [], 0
    calls = [(t, p) for t in src["terms"] for p in range(int(src.get("pages", 1)))]
    short, ok_calls = set(), 0             # terms whose first page wasn't full get no second page
    for term, page in calls:
        if term in short:
            continue
        try:
            r = ctx.polite_get("https://www.reed.co.uk/api/1.0/search", params={"keywords": term, "resultsToTake": 100, "resultsToSkip": page * 100,
                                                                             **(src.get("params") or {})}, auth=(key, ""))
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            errors += 1
            continue
        results = r.json().get("results", [])
        ok_calls += 1
        if len(results) < 100:
            short.add(term)
        for j in results:
            lo, hi = j.get("minimumSalary"), j.get("maximumSalary")
            out.append(new_item(src, j.get("jobTitle"), j.get("jobUrl"), org=j.get("employerName", ""), location=j.get("locationName", ""),
                                text=text_of(j.get("jobDescription", "")), posted=iso(j.get("date")),
                                salary=money("GBP", lo, hi, "a year") if lo else "", salary_min=lo, salary_max=hi,
                                deadline=(iso(j.get("expirationDate")) or "")[:10], default_country="GB", job_id=j.get("jobId")))
    if errors and not ok_calls:
        raise RuntimeError("every Reed request failed (check the key)")
    if errors > ok_calls:                  # a half-failed run must not replace what was there: report it, so last run's listings stay
        raise RuntimeError(f"Reed refused {errors} of {errors + ok_calls} searches (probably its rate limit); last run's listings are kept")
    if errors:
        src["_diag"] = f"{errors} of {errors + ok_calls} searches failed"
    # Search results carry only the first ~450 characters of the advert, where sponsorship lines are rarely found:
    # fetch the full advert for roles whose title could fit the profile.
    seen, uniq = set(), []
    for it in out:
        if it.get("job_id") not in seen:
            seen.add(it.get("job_id"))
            uniq.append(it)
    budget = src.get("detail_limit", 150)
    for it in uniq:
        if budget <= 0 or not it.get("job_id"):
            continue
        if not ctx.worth_reading(it["title"]):
            continue
        budget -= 1
        try:
            d = ctx.polite_get(f"https://www.reed.co.uk/api/1.0/jobs/{it['job_id']}", auth=(key, "")).json()
            full = text_of(d.get("jobDescription", ""))
            if len(full) > len(it["text"]):
                it["text"] = full
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            pass
    return "https://www.reed.co.uk/api/1.0/search", uniq
