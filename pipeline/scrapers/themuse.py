"""Themuse opportunity source."""


from urllib.parse import quote
from urllib.parse import urlencode
import requests
from .common import new_item, text_of


def fetch(ctx, src):
    """The Muse's public jobs API (no key needed for light use): editorial, communications and data jobs by city,
    including The Washington Post's London hub and POLITICO Europe."""
    url, out, seen, failed, first, bad = "https://www.themuse.com/api/public/jobs", [], set(), 0, "", []
    for q in src.get("searches", []):
        base = [("descending", "true")]
        base += [("category", c) for c in q.get("categories", src.get("categories", []))]
        base += [("location", l) for l in q.get("locations", src.get("locations", []))]
        base += [("company", c) for c in q.get("companies", [])]
        base += [("level", l) for l in q.get("levels", src.get("levels", []))]
        for page in range(1, q.get("pages", src.get("pages", 3)) + 1):
            try:
                # spaces as %20: The Muse reads '+' literally, so 'London,+United+Kingdom' matches nothing and answers 404
                data = ctx.polite_get(url + "?" + urlencode([("page", page)] + base, quote_via=quote), tries=2).json()
            except (ctx.TimeUp, requests.exceptions.ProxyError):
                raise
            except Exception as e:
                failed += 1
                first = first or ctx.scrub(str(e))[:120]
                bad.append(" + ".join(v for k, v in base if k != "descending")[:60])
                break
            for j in data.get("results", []):
                link = (j.get("refs") or {}).get("landing_page")
                if not link or link in seen:
                    continue
                seen.add(link)
                levels = ", ".join(l.get("name", "") for l in j.get("levels") or [])
                where = " / ".join(l.get("name", "") for l in (j.get("locations") or [])[:3])
                out.append(new_item(src, j.get("name"), link, org=(j.get("company") or {}).get("name", ""), location=where,
                                    text=(f"Level: {levels}.\n\n" if levels else "") + text_of(j.get("contents") or ""),
                                    posted=j.get("publication_date"), team=", ".join(c.get("name", "") for c in (j.get("categories") or [])[:2])))
            if page >= int(data.get("page_count") or 0):
                break
    if failed and not out:
        raise RuntimeError(f"every search failed ({first})")
    if failed:
        src["_diag"] = f"{failed} of {len(src.get('searches', []))} searches refused ({first}): " + "; ".join(bad)
    return url, out
