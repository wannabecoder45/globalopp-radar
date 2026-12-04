"""Recruitee opportunity source."""


from .common import new_item, text_of


def fetch(ctx, src):
    """Recruitee careers sites (common in the Netherlands): {slug}.recruitee.com/api/offers/."""
    url = f"https://{src['slug']}.recruitee.com/api/offers/"
    data = ctx.polite_get(url, tries=2).json()
    if not isinstance(data, dict) or not isinstance(data.get("offers"), list):
        raise ctx.NotABoard("not a Recruitee board")
    out = []
    for j in data["offers"]:
        where = j.get("location") or ", ".join(x for x in (j.get("city"), j.get("country")) if x)
        if j.get("remote"):
            where += " (Remote)"
        code = (j.get("employment_type_code") or "").replace("_", "").replace("-", "")
        hours = "Part-time." if code.startswith("parttime") else "Full-time." if code.startswith("fulltime") else ""
        if j.get("min_hours") or j.get("max_hours"):
            lo, hi = j.get("min_hours"), j.get("max_hours")
            hours += f" {lo}-{hi} hours per week." if lo and hi and lo != hi else f" {hi or lo} hours per week."
        out.append(new_item(src, j.get("title"), j.get("careers_url") or j.get("careers_apply_url"), org=j.get("company_name") or src.get("org", ""),
                            location=where, text=(hours + " " + text_of((j.get("description") or "") + " " + (j.get("requirements") or ""))).strip(),
                            posted=j.get("published_at") or j.get("created_at"), team=j.get("department") or ""))
    return url, out
