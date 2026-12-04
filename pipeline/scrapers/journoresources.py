"""Journoresources opportunity source."""


from bs4 import BeautifulSoup
from urllib.parse import urljoin
import re
from .common import canonical, new_item, text_of


def fetch(ctx, src):
    """Journo Resources' jobs and internships page: links read 'Title, Employer'."""
    url = src["url"]
    if not ctx.robots_ok(url):
        raise RuntimeError("robots.txt disallows this page")
    soup = BeautifulSoup(ctx.polite_get(url).text, "html.parser")
    rx = re.compile(src["link_regex"], re.I)
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = urljoin(url, a["href"]).split("#")[0]
        text = " ".join(a.get_text(" ").split())
        if not rx.search(href) or "," not in text or len(text) < 12 or text.lower().startswith(("read ", "apply")):
            continue
        key = canonical(href)
        if key in seen:
            continue
        seen.add(key)
        title, org = (x.strip() for x in text.rsplit(",", 1))
        card = a.find_parent(["li", "article", "div", "p"])
        advert = text_of(str(card))[:800] if card else ""
        out.append(new_item(src, title, href, org=org, text=advert, default_country="GB"))
    if not out:
        raise RuntimeError("page loaded but no listings matched: the layout may have changed")
    return url, out
