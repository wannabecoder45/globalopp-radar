"""Workday opportunity source."""


import requests
from .common import new_item, one_line, text_of


def fetch(ctx, src):
    """Workday career sites (Thomson Reuters for Reuters News, Dow Jones for the WSJ): the public JSON the site itself
    uses. Every posting is listed; the full advert is read for roles whose title fits the profile."""
    host, tenant, site = src["host"], src["tenant"], src["site"]
    api = f"https://{host}/wday/cxs/{tenant}/{site}"
    hdrs = {"Accept": "application/json", "Content-Type": "application/json", "Accept-Language": "en-GB,en;q=0.8"}
    try:
        ctx.polite_get(f"https://{host}/{site}")          # the careers page sets the session cookies the JSON API expects
    except requests.exceptions.ProxyError:
        raise
    except Exception:
        pass
    rows, seen_paths, total, stopped = [], set(), 0, ""
    for search in src.get("searches", [src.get("search", "")]):     # big employers: one search per keyword
        offset, found = 0, None
        try:
            while offset < src.get("max_jobs", 2500):
                data = ctx.polite_post(f"{api}/jobs", headers=hdrs,
                                   json={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": search}).json()
                if found is None:
                    found = data.get("total") or 0       # Workday only reports the total on the first page
                    total += found
                page = data.get("jobPostings") or []
                rows += [p for p in page if p.get("externalPath") not in seen_paths]
                seen_paths.update(p.get("externalPath") for p in page)
                offset += 20
                if not page or offset >= found:
                    break
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            if not rows:
                raise
            stopped = f"; the site refused more requests at the '{search}' search ({ctx.scrub(e)}), so the rest wait for the next run"
            break
    rows.sort(key=lambda p: 0 if ctx.INTERNISH_RX.search(p.get("title") or "") else 1)    # internships read first
    out, budget, refused = [], src.get("detail_limit", 120), 0
    for p in rows:
        title, path = p.get("title") or "", p.get("externalPath") or ""
        if not title or not path:
            continue
        where = (path.split("/")[2] if path.count("/") >= 3 else "").replace("-", " ")
        it = new_item(src, title, f"https://{host}/{site}{path}", org=src["org"], location=p.get("locationsText") or where,
                      posted=ctx.wd_posted(p.get("postedOn")))
        if budget > 0 and refused < 2 and ctx.worth_reading(title):
            budget -= 1
            try:
                info = ctx.polite_get(f"{api}{path}", headers=hdrs).json().get("jobPostingInfo") or {}
                it["text"] = text_of(info.get("jobDescription") or "")
                it["location"] = one_line(info.get("location") or it["location"], 120) + (" (Remote)" if "remote" in str(info.get("remoteType") or "").lower() else "")
            except requests.exceptions.ProxyError:
                raise
            except Exception:
                refused += 1                 # stop reading adverts once the site starts refusing
        out.append(it)
    if total and not out:
        raise RuntimeError("the site reported jobs but none could be read")
    src["_diag"] = f"listed {len(rows)} of {total} postings{stopped}"
    return f"https://{host}/{site}", out
