"""Workable opportunity source."""


import requests
from .common import new_item, text_of


def fetch_workable_widget(ctx, src):
    """Workable's older public widget feed: every job the account shows in its widget."""
    url = f"https://apply.workable.com/api/v1/widget/accounts/{src['slug']}?details=true"
    data = ctx.polite_get(url, tries=2).json()
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise ctx.NotABoard("not a Workable board")
    src["_board_name"] = data.get("name") or ""
    out = []
    for j in data["jobs"]:
        locs = [l for l in (j.get("locations") or [{"city": j.get("city"), "country": j.get("country")}]) if isinstance(l, dict)]
        where = " / ".join(", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in locs[:3])
        if j.get("telecommuting"):
            where += " (Remote)"
        link = j.get("url") or j.get("application_url") or f"https://apply.workable.com/{src['slug']}/j/{j.get('shortcode', '')}"
        out.append(new_item(src, j.get("title"), link, org=data.get("name") or src.get("org", ""), location=where,
                            text=text_of((j.get("description") or "") + " " + (j.get("requirements") or "")),
                            posted=j.get("published_on") or j.get("created_at"), team=j.get("department") or ""))
    return url, out


def fetch(ctx, src):
    """Workable careers pages. The API the careers page itself uses (v3) lists every published job, with the full advert from
    v2 for titles worth reading; the older widget feed (v1) is the fallback."""
    slug, out = src["slug"], []
    base = f"https://apply.workable.com/api/v3/accounts/{slug}/jobs"
    try:
        rows, token = [], None
        for _ in range(src.get("pages", 10)):
            body = {"query": "", "location": [], "department": [], "worktype": [], "remote": []}
            if token:
                body["token"] = token
            data = ctx.polite_post(base, json=body, tries=2, headers={"Accept": "application/json"}).json()
            if not isinstance(data, dict) or not isinstance(data.get("results"), list):
                raise ctx.NotABoard("not a Workable board")
            rows += data["results"]
            token = data.get("nextPage")
            if not token or not data["results"]:
                break
    except (ctx.TimeUp, requests.exceptions.ProxyError):
        raise
    except Exception as e:
        if isinstance(e, ctx.NotABoard) or getattr(getattr(e, "response", None), "status_code", 0) in (404, 410):
            return fetch_workable_widget(ctx, src)
        raise
    budget = src.get("detail_limit", 40)
    for j in rows:
        if j.get("isInternal") or (j.get("state") and j.get("state") != "published"):
            continue
        sc = j.get("shortcode") or ""
        locs = [l for l in (j.get("locations") or [j.get("location") or {}]) if isinstance(l, dict)]
        where = " / ".join(", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in locs[:3])
        if j.get("remote") or str(j.get("workplace") or "").lower() == "remote":
            where += " (Remote)"
        text = ""
        if sc and budget > 0 and ctx.worth_reading(j.get("title") or ""):
            budget -= 1
            try:
                d = ctx.polite_get(f"https://apply.workable.com/api/v2/accounts/{slug}/jobs/{sc}", tries=1).json()
                text = text_of(" ".join(d.get(k) or "" for k in ("description", "requirements", "benefits")))
            except (ctx.TimeUp, requests.exceptions.ProxyError):
                raise
            except Exception:
                pass
        kind = {"full": "Full-time.", "part": "Part-time.", "contract": "Contract.", "temporary": "Temporary.", "internship": "Internship."}.get(str(j.get("type") or ""), "")
        dept = j.get("department")
        out.append(new_item(src, j.get("title"), f"https://apply.workable.com/{slug}/j/{sc}/", location=where,
                            text=(kind + " " + text).strip(), posted=j.get("published") or j.get("created"),
                            team=", ".join(dept) if isinstance(dept, list) else (dept or "")))
    src["_diag"] = f"listed {len(out)} published jobs"
    return base, out
