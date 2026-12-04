"""Ashby opportunity source."""


from .common import new_item, text_of


def fetch(ctx, src):
    url = f"https://api.ashbyhq.com/posting-api/job-board/{src['slug']}?includeCompensation=true"
    data = ctx.polite_get(url).json()
    out = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        loc = j.get("location") or ""
        sec = [s.get("location", "") for s in (j.get("secondaryLocations") or []) if isinstance(s, dict)]
        if sec:
            loc = " / ".join([loc] + sec[:3])
        if j.get("isRemote"):
            loc += " (Remote)"
        out.append(new_item(src, j.get("title"), j.get("jobUrl"), location=loc, text=j.get("descriptionPlain") or text_of(j.get("descriptionHtml", "")),
                            posted=j.get("publishedAt"), salary=(j.get("compensation") or {}).get("compensationTierSummary") or "",
                            team=j.get("department") or j.get("team") or ""))
    return url, out
