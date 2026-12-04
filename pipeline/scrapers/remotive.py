"""remotive remote listings API."""

from .common import text_of


def fetch(ctx, src, add):
    url = "https://remotive.com/api/remote-jobs"
    queries = [{"search": q} for q in src.get("searches", ["intern"])] + [{"category": c} for c in src.get("categories", [])]
    for q in queries:
        for j in ctx.polite_get(url, params=dict(q, limit=200)).json().get("jobs", []):
            add(j.get("title"), j.get("url"), j.get("company_name", ""), j.get("candidate_required_location", ""), text_of(j.get("description", "")),
                j.get("publication_date"), intern_type=(j.get("job_type") or "").lower() == "internship", salary=j.get("salary") or "")
    return url
