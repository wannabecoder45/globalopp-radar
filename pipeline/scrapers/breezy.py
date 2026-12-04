"""Breezy opportunity source."""


from .common import new_item


def fetch(ctx, src):
    """Breezy HR careers pages: {slug}.breezy.hr/json."""
    url = f"https://{src['slug']}.breezy.hr/json"
    try:
        rows = ctx.polite_get(url, tries=2).json()
    except ValueError as e:
        raise ctx.NotABoard("not a Breezy board") from e
    if not isinstance(rows, list):
        raise ctx.NotABoard("not a Breezy board")
    out = []
    for j in rows:
        loc = j.get("location") or {}
        where = loc.get("name") or ", ".join(x for x in (loc.get("city"), ((loc.get("country") or {}).get("name") if isinstance(loc.get("country"), dict) else loc.get("country"))) if x)
        if loc.get("is_remote"):
            where += " (Remote)"
        kind = (j.get("type") or {}).get("name", "") if isinstance(j.get("type"), dict) else ""
        company = (j.get("company") or {}).get("name", "") if isinstance(j.get("company"), dict) else ""
        out.append(new_item(src, j.get("name"), j.get("url"), org=company, location=where, text=(kind + ". " if kind else ""), posted=j.get("published_date"),
                            team=(j.get("department") or "") if isinstance(j.get("department"), str) else ""))
    return url, out
