"""Read an advert from the employer, university or funding provider."""

import json
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup


def _job_posting(node):
    if isinstance(node, list):
        return next((job for value in node if (job := _job_posting(value))), {})
    if not isinstance(node, dict):
        return {}
    kinds = node.get("@type") or []
    if "JobPosting" in ([kinds] if isinstance(kinds, str) else kinds):
        return node
    return _job_posting(node.get("@graph", []))


def job_posting(soup):
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            job = _job_posting(json.loads(script.string or script.get_text()))
        except ValueError:
            continue
        if job:
            return job
    return {}


def _names(nodes, keys):
    for node in nodes if isinstance(nodes, list) else [nodes]:
        if isinstance(node, str):
            yield node
        elif isinstance(node, dict):
            yield ", ".join(node[key] for key in keys if isinstance(node.get(key), str))


def with_schedule(text, employment):
    """Keep an advert's structured contract type alongside its description."""
    values = employment if isinstance(employment, list) else [employment]
    schedules = {re.sub(r"[\s_-]+", "", value.lower()) for value in values if isinstance(value, str)}
    schedules &= {"fulltime", "parttime"}
    if len(schedules) == 1:
        label = "Part-time" if "parttime" in schedules else "Full-time"
        return f"Working pattern: {label}.\n\n{text}".rstrip()
    return text


def advert(ctx, url, *, apply_selector=""):
    if not url or urlsplit(url).scheme not in {"https", "http"} or not ctx.robots_ok(url):
        raise RuntimeError("public advert is unavailable or disallowed by robots.txt")
    response = ctx.polite_get(url, tries=2)
    soup = BeautifulSoup(getattr(response, "content", None) or response.text, "html.parser")
    job = job_posting(soup)
    for block in soup.select("nav, header, footer, form, script, style, [role=navigation], .site-footer"):
        block.decompose()
    body = soup.find("main") or soup.select_one("[role=main]") or soup.find("article") or soup.body or soup
    text = ctx.text_of(job.get("description") or "") or ctx.text_of(str(body))
    if isinstance(job.get("workHours"), str):
        text = f'Hours: {job["workHours"]}\n\n{text}'
    text = with_schedule(text, job.get("employmentType"))
    location = ""
    places = job.get("jobLocation") or []
    addresses = [p.get("address") for p in places if isinstance(p, dict)] if isinstance(places, list) else [places.get("address")] if isinstance(places, dict) else []
    location = " / ".join(filter(None, _names(addresses, ("addressLocality", "addressRegion", "addressCountry"))))
    if str(job.get("jobLocationType") or "").upper() == "TELECOMMUTE":
        restrictions = ", ".join(filter(None, _names(job.get("applicantLocationRequirements"), ("name",))))
        location = "Remote" + (f" ({restrictions or location})" if restrictions or location else "")
    detail = {
        "org": " ".join(_names(job.get("hiringOrganization"), ("name",))),
        "location": location,
        "text": text[:20000],
        "posted_at": ctx.iso(job.get("datePosted")),
        "deadline": ctx.iso(job.get("validThrough"))[:10] or ctx.deadline_in(text),
    }
    if apply_selector:
        apply = soup.select_one(apply_selector)
        target = ctx.canonical(urljoin(url, apply["href"])) if apply and apply.get("href") else ""
        if ctx.deep_link(target) and not ctx.same_site(url, target):
            detail["apply_url"] = target
    return detail


def enrich(ctx, row, detail):
    if detail["text"]:
        row["text"] = detail["text"]
    for key in ("org", "location", "posted_at", "deadline", "apply_url"):
        if detail.get(key):
            row[key] = detail[key]
    if not row.get("org") or not row.get("location"):
        org, where = ctx.feed_org_place({}, row["text"], row["location"])
        row["org"] = row.get("org") or org
        row["location"] = row["location"] or where
    return row


def public_links(ctx, soup, url, link_regex, *, same_host=True):
    regex = re.compile(link_regex, re.I)
    host = urlsplit(url).hostname
    for link in soup.select("a[href]"):
        address = ctx.canonical(urljoin(url, link["href"]))
        parsed = urlsplit(address)
        if parsed.scheme in {"http", "https"} and (not same_host or parsed.hostname == host) and regex.search(address):
            yield link, address
