"""Personio opportunity source."""


import requests
import xml.etree.ElementTree as ET
from .common import new_item, text_of


def fetch(ctx, src):
    """Personio job feeds (common in Germany and Austria): {slug}.jobs.personio.de/xml."""
    last = None
    for dom in ("jobs.personio.de", "jobs.personio.com"):
        url = f"https://{src['slug']}.{dom}/xml?language=en"
        try:
            root = ET.fromstring(ctx.polite_get(url, tries=2).content)
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            last = e
            continue
        if root.tag != "workzag-jobs":
            last = ctx.NotABoard("not a Personio feed")
            continue
        out = []
        for p in root.findall("position"):
            g = lambda t: (p.findtext(t) or "").strip()
            body = "\n\n".join(f"{(d.findtext('name') or '').strip()}\n{text_of(d.findtext('value') or '')}" for d in p.findall("jobDescriptions/jobDescription"))
            sched = g("schedule").replace("-", " ")
            src["_board_name"] = src.get("_board_name") or g("subcompany")
            out.append(new_item(src, g("name"), f"https://{src['slug']}.{dom}/job/{g('id')}", location=g("office"),
                                text=(f"Schedule: {sched}.\n\n" if sched else "") + body, posted=g("createdAt"), team=g("department")))
        return url, out
    raise last
