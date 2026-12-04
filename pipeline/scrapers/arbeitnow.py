"""Arbeitnow opportunity source."""


from .common import new_item, text_of


def fetch(ctx, src):
    base = src.get("base", "https://www.arbeitnow.com/api/job-board-api") + "?visa_sponsorship=true"
    out = []
    for page in range(1, src.get("pages", 3) + 1):
        data = ctx.polite_get(f"{base}&page={page}").json()
        rows = data.get("data", [])
        for j in rows:
            loc = (j.get("location") or "") + (" (Remote)" if j.get("remote") else "")
            out.append(new_item(src, j.get("title"), j.get("url"), org=j.get("company_name", ""), location=loc,
                                text=text_of(j.get("description", "")), posted=j.get("created_at"),
                                team=", ".join((j.get("tags") or [])[:3]), visa_feed=True,
                                job_types=", ".join(j.get("job_types") or []), default_country=src.get("country", "").upper()))
        if not rows or not (data.get("links") or {}).get("next"):
            break
    return base, out
