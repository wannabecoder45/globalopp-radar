"""Read an official advertisement and its optional schema.org JobPosting fields."""

import json
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from .common import iso, one_line, text_of


def job_posting(data):
    if isinstance(data, list):
        return next((job for node in data if (job := job_posting(node))), {})
    if not isinstance(data, dict):
        return {}
    kinds = data.get("@type") or []
    if "JobPosting" in ([kinds] if isinstance(kinds, str) else kinds):
        return data
    return job_posting(data.get("@graph", []))


def names(nodes, fields):
    nodes = nodes if isinstance(nodes, list) else [nodes]
    for node in nodes:
        if isinstance(node, str):
            yield node
        if isinstance(node, dict):
            yield ", ".join(node[field] for field in fields if isinstance(node.get(field), str))


def read(ctx, url):
    if not ctx.robots_ok(url):
        raise RuntimeError("robots.txt disallows this advert")
    response = ctx.polite_get(url, tries=2)
    soup = BeautifulSoup(response.text, "html.parser")
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            job = job_posting(json.loads(script.string or script.get_text()))
        except ValueError:
            continue
        if job:
            places = job.get("jobLocation") or []
            places = places if isinstance(places, list) else [places]
            addresses = [p.get("address") for p in places if isinstance(p, dict)]
            location = " / ".join(filter(None, names(addresses, ("addressLocality", "addressRegion", "addressCountry"))))
            if str(job.get("jobLocationType") or "").upper() == "TELECOMMUTE":
                restrictions = ", ".join(filter(None, names(job.get("applicantLocationRequirements"), ("name",))))
                location = f"Remote ({restrictions})" if restrictions else (f"{location} (Remote)" if location else "Remote")
            return {
                "title": one_line(job.get("title"), 180),
                "org": one_line(" ".join(names(job.get("hiringOrganization"), ("name",))), 120),
                "location": location,
                "text": text_of(job.get("description") or "") or body(soup),
                "posted_at": iso(job.get("datePosted")),
                "deadline": iso(job.get("validThrough"))[:10],
            }
    return {"text": body(soup)}


def body(soup):
    for element in soup.select("script, style, nav, header, footer, aside, form, [role='navigation']"):
        element.decompose()
    main = soup.select_one("main, [role='main'], article") or soup.body or soup
    return text_of(str(main))


def hydrate(ctx, item, *, strict=False):
    listing = read(ctx, item["url"])
    for field in ("org", "location", "posted_at", "deadline"):
        if listing.get(field) and (field in ("deadline", "posted_at") or not item.get(field)):
            item[field] = listing[field]
    if strict:
        item["text"] = listing["text"]
    elif listing["text"] and listing["text"] not in item["text"]:
        item["text"] += "\n\n" + listing["text"]
    return item


def same_host(link, index):
    return (urlparse(link).hostname or "").removeprefix("www.") == (urlparse(index).hostname or "").removeprefix("www.")
