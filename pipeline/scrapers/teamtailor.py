"""Teamtailor opportunity source."""


import re
import xml.etree.ElementTree as ET
from .common import new_item, text_of


def fetch(ctx, src):
    """Teamtailor careers sites (common in the Nordics and the UK): {slug}.teamtailor.com/jobs.rss."""
    url = f"https://{src['slug']}.teamtailor.com/jobs.rss"
    try:
        root = ET.fromstring(ctx.polite_get(url, tries=2).content)
    except ET.ParseError as e:
        raise ctx.NotABoard("not a Teamtailor feed") from e
    ch = root.find("channel")
    if ch is None:
        raise ctx.NotABoard("not a Teamtailor feed")
    company = re.sub(r"^(jobs|careers|lediga jobb|karriär|jobb) (at|hos|på|i) ", "", (ch.findtext("title") or "").strip(), flags=re.I)
    out = []
    for it in ch.findall("item"):
        places = []
        for e in it.iter():
            if e.tag.split("}")[-1] in ("city", "country") and (e.text or "").strip() and e.text.strip() not in places:
                places.append(e.text.strip())
        remote = any(e.tag.split("}")[-1] in ("remoteStatus", "remote_status") and (e.text or "").lower() in ("fully", "remote", "true")
                     for e in it.iter())
        out.append(new_item(src, it.findtext("title"), it.findtext("link"), org=company if src.get("probe") else "",
                            location=", ".join(places[:3]) + (" (Remote)" if remote else ""),
                            text=text_of(it.findtext("description") or ""), posted=it.findtext("pubDate")))
    return url, out
