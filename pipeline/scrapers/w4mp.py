"""W4Mp opportunity source."""


from bs4 import BeautifulSoup
from urllib.parse import urljoin
import re
from .common import iso, new_item


def fetch(ctx, src):
    """w4mpjobs.org: jobs in MPs' offices, parliament, campaigns and policy (schema.org microdata)."""
    url = src["url"]
    if not ctx.robots_ok(url):
        raise RuntimeError("robots.txt disallows this page")
    soup = BeautifulSoup(ctx.polite_get(url).text, "html.parser")
    out = []
    for t in soup.select('span[itemprop="title"]'):
        box = t.find_parent("div")
        a = box.find("a", href=True) if box else None
        if not a:
            continue
        col = box.find_parent("div") or box
        text = " ".join(col.get_text(" ").split())
        org = box.find(attrs={"itemprop": "hiringOrganization"})
        loc = re.search(r"Location:\s*(.+?)\s+Salary:", text)
        sal = re.search(r"Salary:\s*(.+?)\s+Posted on", text)
        posted = re.search(r"Posted on (\d{1,2} \w+ \d{4})", text)
        closes = re.search(r"closes on (\d{1,2} \w+ \d{4})", text)
        it = new_item(src, t.get_text(" ", strip=True), urljoin(url, a["href"]), org=org.get_text(" ", strip=True) if org else "",
                      location=loc.group(1) if loc else "", text=text, posted=posted.group(1) if posted else "",
                      salary=sal.group(1) if sal else "", default_country="GB")
        if closes:
            it["deadline"] = iso(closes.group(1))[:10]
        out.append(it)
    if not out and not src.get("may_be_empty"):
        raise RuntimeError("page loaded but no listings matched: the layout may have changed")
    return url, out
