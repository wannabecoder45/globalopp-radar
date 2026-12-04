"""Bamboohr opportunity source."""


import requests
from .common import new_item, text_of


def fetch(ctx, src):
    """BambooHR careers pages (common at charities and NGOs): {slug}.bamboohr.com/careers/list, plus a few full adverts."""
    base = f"https://{src['slug']}.bamboohr.com/careers"
    try:
        rows = ctx.polite_get(f"{base}/list", tries=2, headers={"Accept": "application/json"}).json().get("result")
    except ValueError as e:
        raise ctx.NotABoard("not a BambooHR board") from e
    if not isinstance(rows, list):
        raise ctx.NotABoard("not a BambooHR board")
    out = []
    for k, j in enumerate(rows):
        loc = j.get("atsLocation") or j.get("location") or {}
        where = ", ".join(x for x in (loc.get("city"), loc.get("state"), loc.get("country")) if x) + (" (Remote)" if j.get("isRemote") else "")
        text = ""
        if k < src.get("detail_limit", 8):
            try:
                d = ctx.polite_get(f"{base}/{j.get('id')}/detail", tries=1, headers={"Accept": "application/json"}).json()
                text = text_of(((d.get("result") or {}).get("jobOpening") or {}).get("description", ""))
            except requests.exceptions.ProxyError:
                raise
            except Exception:
                pass
        out.append(new_item(src, j.get("jobOpeningName"), f"{base}/{j.get('id')}", location=where, text=text,
                            team=j.get("departmentLabel") or "", posted=j.get("datePosted") or ""))
    return base, out
