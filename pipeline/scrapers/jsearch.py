"""Jsearch opportunity source."""


import os
import requests
from .common import money, new_item, one_line
import re


TRUSTED = re.compile(r"linkedin\.com|indeed\.|glassdoor\.|reed\.co\.uk|totaljobs\.|guardian|jobs\.ac\.uk|greenhouse\.io|lever\.co|ashbyhq\.|"
                     r"workable\.|myworkdayjobs\.|smartrecruiters\.|icims\.|successfactors|taleo\.|teamtailor\.|recruitee\.|bamboohr\.|"
                     r"pinpointhq\.|careers\.|jobs\.", re.I)


WALLED = re.compile(r"bebee\.|jooble\.|talent\.com|jobrapido\.|jora\.com|careerjet\.|learn4good\.|jobilize\.|recruit\.net|jobsora\.|"
                    r"whatjobs\.|adzuna\.|jobleads\.|joblift\.|trabajo\.org|simplyhired\.|ziprecruiter\.|jobtome\.|jobisjob\.|neuvoo\.|"
                    r"getwork\.|jobcase\.|monster\.|tarta\.ai|lensa\.|grabjobs\.|jobgether\.|hiringcafe\.|bandana\.", re.I)


def jsearch_link(j):
    """The best link for a Google for Jobs result: the employer's own page, then a trusted board, never a walled aggregator."""
    opts = [o for o in (j.get("apply_options") or []) if isinstance(o, dict) and o.get("apply_link")]
    main = j.get("job_apply_link") or ""
    if main and j.get("job_apply_is_direct") and not WALLED.search(main):
        return main
    for o in opts:
        if o.get("is_direct") and not WALLED.search(o["apply_link"]):
            return o["apply_link"]
    for link in [main] + [o["apply_link"] for o in opts]:
        if link and TRUSTED.search(link) and not WALLED.search(link):
            return link
    for link in [main] + [o["apply_link"] for o in opts]:
        if link and not WALLED.search(link):
            return link
    return ""


def fetch(ctx, src):
    """JSearch on RapidAPI (Google for Jobs results). The free plan allows about 200 requests a month."""
    key = os.getenv("RAPIDAPI_KEY")
    if not key:
        raise ctx.NotConfigured("needs a free key: subscribe to JSearch's free plan on RapidAPI, then add the RAPIDAPI_KEY secret (see README)")
    host = "jsearch.p.rapidapi.com"
    per = {"year": "a year", "month": "a month", "week": "a week", "day": "a day", "hour": "an hour"}
    out, errors, first_error = [], 0, ""
    # several sets of searches, one set a day in turn: more coverage for the same monthly quota
    if src.get("query_sets"):
        queries = src["query_sets"][ctx.NOW.toordinal() % len(src["query_sets"])]
    else:
        queries = src.get("queries_alt") if src.get("queries_alt") and ctx.NOW.toordinal() % 2 else src["queries"]
    for q in queries:
        q = q if isinstance(q, dict) else {"q": q}
        params = {"query": q["q"], "num_pages": int(q.get("pages", 1)), "date_posted": q.get("date_posted", src.get("date_posted", "week")),
                  "country": q.get("country", src.get("country", "gb"))}
        if q.get("remote"):
            params["work_from_home"] = "true"
        if q.get("types"):
            params["employment_types"] = q["types"]
        try:
            # JSearch v5: GET /search-v2 (the old /search endpoint no longer answers)
            r = ctx.polite_get(f"https://{host}/search-v2", params=params, headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": host})
            data = r.json().get("data") or []
            rows = data.get("jobs", []) if isinstance(data, dict) else data
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            errors += 1
            resp = getattr(e, "response", None)
            first_error = first_error or (f"HTTP {resp.status_code}: {one_line(resp.text, 120)}" if resp is not None else str(e)[:160])
            continue
        for j in rows:
            if not isinstance(j, dict):
                continue
            cc = (j.get("job_country") or src.get("country", "")).upper()
            cur = j.get("job_salary_currency") or {"GB": "GBP", "NL": "EUR", "IE": "EUR", "DE": "EUR", "US": "USD"}.get(cc, "")
            lo, hi = j.get("job_min_salary"), j.get("job_max_salary")
            sal = money(cur, lo, hi, per.get((j.get("job_salary_period") or "").lower(), "")) if lo and cur else (j.get("job_salary_string") or "")
            loc = j.get("job_location") or ", ".join(x for x in (j.get("job_city"), j.get("job_state"), j.get("job_country")) if x)
            if j.get("job_is_remote"):
                loc += " (Remote)"
            link = jsearch_link(j)
            if not link:
                continue          # only reachable through a registration-walled aggregator
            pt = q.get("types") == "PARTTIME" or (j.get("job_employment_type") or "").upper() == "PARTTIME"
            out.append(new_item(src, j.get("job_title"), link, org=j.get("employer_name", ""),
                                location=loc, text=j.get("job_description", ""), posted=j.get("job_posted_at_datetime_utc") or j.get("job_posted_at_timestamp"),
                                salary=sal, team=j.get("job_publisher", ""), default_country=cc))
            if pt:
                out[-1]["part_time_hint"] = True
    if errors == len(queries):
        raise RuntimeError(f"every JSearch request failed ({first_error})")
    return f"https://{host}/search", out
