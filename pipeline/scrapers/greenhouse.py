"""Greenhouse opportunity source."""


import requests
from .common import new_item, text_of


def fetch(ctx, src):
    hosts = ["https://boards-api.eu.greenhouse.io", "https://boards-api.greenhouse.io"] if src.get("eu") else \
            ["https://boards-api.greenhouse.io", "https://boards-api.eu.greenhouse.io"]
    first = None
    for h in hosts:
        url = f"{h}/v1/boards/{src['slug']}/jobs?content=true"
        try:
            jobs = ctx.polite_get(url, tries=2).json().get("jobs", [])
            return url, [new_item(src, j.get("title"), j.get("absolute_url"), location=(j.get("location") or {}).get("name", ""),
                                  text=text_of(j.get("content", "")), posted=j.get("first_published"),
                                  team=", ".join(d.get("name", "") for d in (j.get("departments") or [])[:2])) for j in jobs]
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            first = first or e
    raise first
