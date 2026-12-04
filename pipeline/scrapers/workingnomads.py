"""workingnomads remote listings API."""

import re
from .common import text_of


def fetch(ctx, src, add):
    url = "https://www.workingnomads.com/api/exposed_jobs/"
    for j in ctx.polite_get(url).json():
        add(j.get("title"), j.get("url"), j.get("company_name", ""), j.get("location", ""), text_of(j.get("description", "")), j.get("pub_date"),
            intern_type=bool(re.search(r"\bintern", str(j.get("tags") or ""), re.I)))
    return url
