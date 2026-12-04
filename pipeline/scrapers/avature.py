"""Avature opportunity source."""


from bs4 import BeautifulSoup
from urllib.parse import urljoin
import re
import requests
from .common import new_item, one_line, text_of


def fetch(ctx, src):
    """Avature career sites (Bloomberg): the public search pages, 12 results a page, one search per keyword."""
    base = src["base"].rstrip("/")
    seen, out = set(), []
    for q in src.get("searches", ["intern"]):
        for off in range(0, src.get("max_per_search", 300), 12):
            soup = BeautifulSoup(ctx.polite_get(f"{base}/SearchJobs/", params={"search": q, "jobOffset": off}).text, "html.parser")
            found = 0
            for a in soup.find_all("a", href=re.compile(r"/JobDetail/")):
                title = one_line(a.get_text(" "), 200)
                if not title or title.lower() in ("apply", "save", "apply now"):
                    continue
                href = urljoin(base + "/", a["href"]).split("?")[0]
                if href in seen:
                    continue
                seen.add(href)
                found += 1
                card = a
                while card.parent is not None and len({x["href"] for x in card.parent.find_all("a", href=re.compile(r"/JobDetail/"))}) <= 1:
                    card = card.parent
                lines = [l.strip() for l in card.get_text("\n").split("\n") if l.strip()]
                where = next((l for l in lines if l != title and l.upper() not in ("APPLY", "SAVE", "APPLY NOW") and len(l) < 90), "")
                out.append(new_item(src, title, href, org=src["org"], location=where))
            if not found:
                break
    budget = src.get("detail_limit", 80)
    for it in out:
        if budget > 0 and ctx.worth_reading(it["title"]):
            budget -= 1
            try:
                it["text"] = text_of(ctx.polite_get(it["url"]).text)[:9000]
            except requests.exceptions.ProxyError:
                raise
            except Exception:
                pass
    if not out:
        raise RuntimeError("search pages loaded but no jobs were found: the layout may have changed")
    src["_diag"] = f"listed {len(out)} postings"
    return f"{base}/SearchJobs/", out
