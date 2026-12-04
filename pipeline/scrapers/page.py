"""Page opportunity source."""


from bs4 import BeautifulSoup
import radar_rules
from urllib.parse import urljoin
from urllib.parse import urlparse
import classifier
import re
import requests
from .common import iso, new_item, one_line, text_of
from .structured import read


def fetch(ctx, src):
    url = src["url"]
    if not ctx.robots_ok(url):
        raise RuntimeError("robots.txt disallows this page")
    soup = BeautifulSoup(ctx.polite_get(url).text, "html.parser")
    for more in src.get("more_urls", []):              # the board's next pages
        try:
            soup.append(BeautifulSoup(ctx.polite_get(more).text, "html.parser"))
        except (ctx.TimeUp, requests.exceptions.ProxyError):
            raise
        except Exception:
            break
    rx = re.compile(src["link_regex"])
    out, seen, budget = [], set(), src.get("detail_limit", 25)
    links = soup.find_all("a", href=True)
    if src.get("title_must"):
        links.sort(key=lambda link: radar_rules.classify_topic(radar_rules.clean(link.get_text(" ", strip=True)), []) is None)
    for a in links:
        href = urljoin(url, a["href"]).split("#")[0]
        if not rx.search(href) or href in seen:
            continue
        card = a.find_parent(["li", "article", "tr", "div"])
        title = one_line(a.get_text(" ") or a.get("aria-label") or a.get("title") or "", 200)
        if len(title) < 15 and card:                      # overlay links: the title sits in the card's heading
            h = card.find(["h1", "h2", "h3", "h4", "h5"])
            title = one_line(h.get_text(" "), 200) if h else title
        if len(title) < 15:                                # last resort: the readable slug in the address
            slug = urlparse(href).path.rstrip("/").split("/")[-1]
            if re.search(r"[a-z]{3,}-[a-z]{2,}", slug):
                title = slug.replace("-", " ").strip().capitalize()
        title = re.sub(r"\s*\((www\.)?[a-z0-9-]+\.(no|se|dk|fi|com|org)[^)]*\)\s*$", "", title, flags=re.I)   # '(jobbnorge.no)'
        if src.get("bilingual_titles"):
            title = ctx.english_half(title)
        if len(title) < src.get("min_title", 15):
            continue
        if src.get("title_must") and not re.search(src["title_must"], title, re.I):
            continue
        seen.add(href)
        advert = text_of(str(card))[:1200] if card else ""
        dl = ctx.deadline_in(advert)
        detail = {}
        if src.get("details") and budget > 0 and (classifier.PHD_RX.search(title) or ctx.worth_reading(title)):
            budget -= 1                      # the full advert: its deadline, funding and topic
            try:
                detail = read(ctx, href)
                full = detail["text"]
                advert, dl = full, detail.get("deadline") or ctx.deadline_in(full) or dl
            except requests.exceptions.ProxyError:
                raise
            except Exception:
                pass
        org, where = src.get("org", ""), src.get("location", "")
        if not org and src.get("org_rx"):                # job boards that label the employer: 'Employer: News UK'
            m = re.search(src["org_rx"], advert)
            org = one_line(m.group(1), 100) if m else ""
        if not org:
            m = re.search(r"\n\s*([^\n]*(?:Universit|College|Institute|School|Centre|Center)[^\n]{0,80})", advert)
            if m:
                org = one_line(m.group(1), 100)
        if src.get("location_rx"):
            m = re.search(src["location_rx"], advert)
            where = one_line(m.group(1), 100) if m else where
        org = detail.get("org") or org or src.get("org", "")
        where = detail.get("location") or where
        posted = detail.get("posted_at") or ""
        if not posted:
            published = re.search(r"(?im)\b(?:published|posted)\s+([0-9]{1,2}\.[a-z]{3}\.[0-9]{4})", advert)
            if published:
                posted = iso(published[1].replace(".", " "))
        it = new_item(src, ctx.with_org(src, title, org), href, org=org, text=advert, location=where, posted=posted)
        if dl:
            it["deadline"] = dl
        out.append(it)
    if not out and not src.get("may_be_empty"):
        raise RuntimeError("page loaded but no listings matched: the layout may have changed")
    return url, out
