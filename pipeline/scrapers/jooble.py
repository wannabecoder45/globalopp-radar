"""Jooble opportunity source."""


import html
import os
import requests
from .common import new_item, text_of


def fetch(ctx, src):
    """Jooble REST API: POST https://<country>.jooble.org/api/<key>. Free key on request (jooble.org/api/about)."""
    key = os.getenv("JOOBLE_API_KEY")
    if not key:
        raise ctx.NotConfigured("needs a free key: request one at jooble.org/api/about, then add the JOOBLE_API_KEY secret (see README)")
    host = src.get("host", "uk.jooble.org")
    out, errors = [], 0
    for term in src["terms"]:
        try:
            r = ctx.polite_post(f"https://{host}/api/{key}", json={"keywords": term, "location": src.get("location", ""),
                                                              "page": "1", "ResultOnPage": str(src.get("per_term", 50))})
            rows = r.json().get("jobs") or []
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            errors += 1
            continue
        for j in rows:
            out.append(new_item(src, html.unescape(j.get("title") or ""), j.get("link"), org=j.get("company", ""),
                                location=j.get("location", ""), text=text_of(j.get("snippet", "")), posted=j.get("updated"),
                                salary=html.unescape(j.get("salary") or ""), team=j.get("type", ""),
                                default_country=src.get("country", "").upper()))
    if errors == len(src["terms"]):
        raise RuntimeError("every Jooble request failed (check the key, or whether it works on this country's site)")
    return f"https://{host}/api/", out
