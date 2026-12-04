"""Programmes opportunity source."""


import requests
from .common import new_item


def fetch(ctx, src):
    """Official fellowship and PhD-funding pages from watchlist.json: a programme becomes a listing while its page shows
    applications are open (a future deadline, or 'applications are open' with nothing saying they're closed)."""
    out, failed, entries = [], 0, [e for e in ctx.load_programmes() if e.get("listing")]
    for e in entries:
        try:
            text = ctx.page_text(e["url"])
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            failed += 1
            continue
        st = ctx.programme_status(text)
        if st["status"] != "open" or not st["deadline"]:      # listed only with a future deadline read from the page
            continue
        it = new_item(src, e.get("title") or e["name"], e["url"], org=e.get("org", ""), location=e.get("location", ""),
                      text=text, default_country=e.get("country", ""),
                      category_hint=e.get("category", "fellowship"), deadline=st["deadline"])
        it["evidence"] = st.get("evidence", "")
        if e.get("category") == "phd":
            it["general_scholarship"] = True          # a scholarship round open to many fields: no topic test
        out.append(it)
    if entries and failed == len(entries):
        raise RuntimeError("no programme page could be read")
    return src.get("url", ""), out
