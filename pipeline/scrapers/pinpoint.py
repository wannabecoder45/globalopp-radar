"""Pinpoint opportunity source."""


from .common import new_item, text_of


def fetch(ctx, src):
    """Pinpoint careers sites (a UK applicant-tracking system used by charities, research groups and publishers):
    {slug}.pinpointhq.com/postings.json."""
    url = f"https://{src['slug']}.pinpointhq.com/postings.json"
    try:
        data = ctx.polite_get(url, tries=2).json()
    except ValueError as e:
        raise ctx.NotABoard("not a Pinpoint board") from e
    rows = data.get("data") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ctx.NotABoard("not a Pinpoint board")
    out = []
    for j in rows:
        if not isinstance(j, dict):
            continue
        j = dict(j, **(j.get("attributes") or {}))
        loc = j.get("location") or {}
        where = (loc.get("name") or ", ".join(x for x in (loc.get("city"), loc.get("country")) if x)) if isinstance(loc, dict) else str(loc)
        wp = str(j.get("workplace_type_text") or j.get("workplace_type") or "")
        if "remote" in wp.lower():
            where += " (Remote)"
        kind = j.get("employment_type_text") or j.get("employment_type") or ""
        link = j.get("url") or j.get("path") or f"https://{src['slug']}.pinpointhq.com/en/postings/{j.get('id', '')}"
        if link.startswith("/"):
            link = f"https://{src['slug']}.pinpointhq.com{link}"
        dept = j.get("department") or {}
        out.append(new_item(src, j.get("title"), link, location=where,
                            text=(f"{kind}. " if kind else "") + text_of(j.get("description") or j.get("content") or ""),
                            posted=j.get("published_at") or j.get("created_at") or "", team=dept.get("name", "") if isinstance(dept, dict) else str(dept),
                            deadline=(j.get("deadline_at") or "")[:10]))
    return url, out
