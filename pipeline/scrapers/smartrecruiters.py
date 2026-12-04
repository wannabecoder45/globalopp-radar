"""Smartrecruiters opportunity source."""


import requests
from .common import new_item, text_of


def fetch(ctx, src):
    """SmartRecruiters public postings API (e.g. Reach plc), with each advert's text from its detail endpoint."""
    base = f"https://api.smartrecruiters.com/v1/companies/{src['slug']}/postings"
    rows = ctx.polite_get(base, params={"limit": 100}).json().get("content", [])
    out, budget = [], src.get("detail_limit", 150)
    if src.get("probe") and not rows:
        raise ctx.NotABoard("no SmartRecruiters postings under this name")
    for j in rows[: src.get("max_items", ctx.SET.get("max_per_board", 150))]:
        loc = j.get("location") or {}
        where = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("region"), (loc.get("country") or "").upper()) if x)
        if loc.get("remote"):
            where += " (Remote)"
        text, url = "", f"https://jobs.smartrecruiters.com/{src['slug']}/{j.get('id')}"
        if budget <= 0 or not ctx.worth_reading(j.get("name") or ""):
            out.append(new_item(src, (j.get("name") or "").strip(), url, org=(j.get("company") or {}).get("name") or src["org"], location=where,
                                posted=j.get("releasedDate"), team=(j.get("department") or {}).get("label", ""),
                                default_country=(loc.get("country") or "").upper()))
            continue
        budget -= 1
        try:
            dj = ctx.polite_get(j.get("ref") or f"{base}/{j.get('id')}").json()
            secs = (dj.get("jobAd") or {}).get("sections") or {}
            text = "\n\n".join(t for t in (text_of((secs.get(k) or {}).get("text", "")) for k in
                                            ("jobDescription", "qualifications", "additionalInformation", "companyDescription")) if t)
            url = dj.get("postingUrl") or url
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            pass
        out.append(new_item(src, (j.get("name") or "").strip(), url, org=(j.get("company") or {}).get("name") or src["org"], location=where,
                            text=text, posted=j.get("releasedDate"), team=(j.get("department") or {}).get("label", ""),
                            default_country=(loc.get("country") or "").upper()))
    return base, out
