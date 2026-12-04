"""remoteok remote listings API."""

import re
from .common import text_of


def fetch(ctx, src, add):
    url = "https://remoteok.com/api"
    for j in ctx.polite_get(url).json():
        if not isinstance(j, dict) or not j.get("position"):
            continue
        tags = " ".join(j.get("tags") or [])
        add(j.get("position"), j.get("url") or j.get("apply_url"), j.get("company", ""), j.get("location", ""), text_of(j.get("description", "")),
            j.get("date") or j.get("epoch"), intern_type=bool(re.search(r"\bintern", tags, re.I)))
    return url
