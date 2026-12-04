"""Jobtech opportunity source."""


from .common import new_item, text_of


def fetch(ctx, src):
    """Sweden's public employment service (Arbetsförmedlingen) JobSearch API: open, no key."""
    url, out = "https://jobsearch.api.jobtechdev.se/search", []
    for q in src.get("searches", []):
        hits = ctx.polite_get(url, params={"q": q, "limit": 100}, headers={"accept": "application/json"}).json().get("hits", [])
        for j in hits:
            w = j.get("workplace_address") or {}
            hours = (j.get("working_hours_type") or {}).get("label") or ""
            out.append(new_item(src, j.get("headline"), j.get("webpage_url") or (j.get("application_details") or {}).get("url"),
                                org=(j.get("employer") or {}).get("name", ""), location=", ".join(x for x in (w.get("municipality"), w.get("country") or "Sverige") if x),
                                text=((("Part-time. " if hours.lower().startswith("deltid") else "") + text_of((j.get("description") or {}).get("text", "")))),
                                posted=j.get("publication_date"), deadline=(j.get("application_deadline") or "")[:10]))
    return url, out
