"""Open job APIs and boards added in December 2026: 4 Day Week, EURES, DevITjobs, Environmentjob,
Real Work From Anywhere, Internwise and Relocate.me. None needs a key. Each reader returns ordinary items, and the
usual gate decides what is kept. Where a board only hosts a copy, the employer's own link is read from the advert page."""

import re

from bs4 import BeautifulSoup
from requests import RequestException

import classifier

TRACKING = re.compile(r"[?&](?:utm_[a-z]+|ref|source|from_rss)=[^&#]*", re.I)


BAD_LINK = re.compile(r"aiapply\.co|storage\.googleapis|cv-library|totaljobs|indeed\.|linkedin\.|/pages/|benefits|privacy|cookie|/about", re.I)


def clean_link(url):
    url = TRACKING.sub("", url or "")
    return url if "?" in url else url.replace("&", "?", 1)


def employer_links(ctx, src, items):
    """Read a few advert pages for the employer's own link, best titles first."""
    budget = src.get("detail_limit", 40)
    for item in items:
        if budget <= 0:
            break
        if not ctx.worth_reading(item["title"]) or not ctx.robots_ok(item["url"]):
            continue
        budget -= 1
        try:
            raw = ctx.polite_get(item["url"], tries=1).text
        except RequestException:
            continue
        soup = BeautifulSoup(raw, "html.parser")
        for a in soup.find_all("a", href=True):
            if BAD_LINK.search(a["href"]):
                a.decompose()
        link = ctx.official_link(str(soup), item["url"])
        if link:
            item["apply_url"] = ctx.canonical(link)
        if len(item.get("text") or "") < 300:
            item["text"] = ctx.text_of(raw)[:5000]


def _hours(row):
    """'Part-time. 16 hours per week' from the board's own fields, so the Student visa check can use it."""
    kind, low, high = str(row.get("contract_type") or ""), row.get("hours_per_week_min"), row.get("hours_per_week_max")
    # the board fills in 40 when the advert gives no hours, so only a shorter week is passed on
    top = high or low
    if isinstance(top, (int, float)) and 0 < top <= 30:
        return f"Part-time. {top:g} hours per week.\n\n"
    return "Part-time.\n\n" if re.search(r"part", kind, re.I) else ""


def fourday(ctx, src):
    url, rows, done = "https://4dayweek.io/api/v2/jobs", {}, 0
    for country in src.get("countries", ["United Kingdom"]):
        for query in src["queries"]:
            for page in range(1, src.get("pages", 1) + 1):
                try:
                    data = ctx.polite_get(url, params={"q": query, "country": country, "limit": 100, "page": page,
                                                       "posted_after": src.get("days", 45)}, tries=2).json()
                except RequestException:
                    break
                done += 1
                for row in data.get("data") or []:
                    rows.setdefault(row.get("slug"), (row, country))
                if not data.get("has_more"):
                    break
    if not done:
        raise RuntimeError("4 Day Week refused every search")
    out = []
    for row, country in rows.values():
        places = [p for p in row.get("locations") or row.get("office_locations") or [] if isinstance(p, dict)]
        here = next((p for p in places if p.get("country") == country), places[0] if places else {})
        remote = row.get("work_arrangement") == "remote"
        where = ", ".join(x for x in (here.get("city"), here.get("country") or country) if x) + (" (Remote)" if remote else "")
        company = row.get("company") if isinstance(row.get("company"), dict) else {}
        low, high, currency = row.get("salary_min"), row.get("salary_max"), row.get("salary_currency") or ""
        pay = ctx.money(currency, round(low / 100), round(high / 100) if high else None, "a year") if low and currency else ""
        kind = str(row.get("contract_type") or "")
        out.append(ctx.new_item(src, row.get("title"), row.get("url"), org=company.get("name") or row.get("company_name"),
                                location=where, text=_hours(row) + ctx.text_of(row.get("description") or ""),
                                posted=row.get("posted_at") or row.get("posted") or row.get("created_at"), salary=pay,
                                **({"category_hint": "internship"} if re.search(r"intern", kind, re.I) else {})))
    out.sort(key=lambda i: not re.search(r"intern|placement|journalis|editor|data|research", i["title"], re.I))
    employer_links(ctx, src, out)
    return "https://4dayweek.io/", [i for i in out if i.get("apply_url")] if src.get("official_only") else out


EURES = "https://europa.eu/eures/api/jv-searchengine/public/jv-search/search"


def eures(ctx, src):
    """The EU's own job portal. Adverts abroad count only when they mention a visa, so every search asks for that too."""
    rows, done = {}, 0
    for query in src["queries"]:
        words = [{"keyword": query, "specificSearchCode": "TITLE"}]
        if src.get("also"):
            words.append({"keyword": src["also"], "specificSearchCode": "DESCRIPTION"})
        body = {"resultsPerPage": 50, "page": 1, "sortSearch": "MOST_RECENT", "keywords": words, "publicationPeriod": None,
                "occupationUris": [], "skillUris": [], "requiredExperienceCodes": [], "positionScheduleCodes": [], "sectorCodes": [],
                "educationAndQualificationLevelCodes": [], "positionOfferingCodes": [], "locationCodes": src["countries"],
                "euresFlagCodes": [], "otherBenefitsCodes": [], "requiredLanguages": [], "minNumberPost": None, "sessionId": "globalopp"}
        try:
            data = ctx.polite_post(EURES, json=body, tries=2).json()
        except RequestException:
            continue
        done += 1
        for row in data.get("jvs") or []:
            if "en" in (row.get("availableLanguages") or []):
                rows[row["id"]] = row
    if not done:
        raise RuntimeError("EURES refused every search")
    out = []
    for key, row in rows.items():
        english = (row.get("translations") or {}).get("en") or row
        country = next(iter(row.get("locationMap") or {}), "")
        schedule = " ".join(row.get("positionScheduleCodes") or [])
        text = ctx.text_of(ctx.html.unescape(ctx.html.unescape(english.get("description") or "")))
        out.append(ctx.new_item(src, english.get("title"), f"https://europa.eu/eures/portal/jv-se/jv-details/{key}?lang=en",
                                org=(row.get("employer") or {}).get("name") or "", location="", default_country=country,
                                text=("Part-time.\n\n" if "part" in schedule else "") + text,
                                posted=(row.get("creationDate") or 0) and ctx.dt.datetime.fromtimestamp(
                                    row["creationDate"] / 1000, ctx.dt.timezone.utc).isoformat()))
    return "https://europa.eu/eures/portal/jv-se/home", out


def devitjobs(ctx, src):
    """UK data and tech roles with the employer's own application link, pay, and a yes or no on visa sponsorship."""
    out = []
    for row in ctx.polite_get("https://devitjobs.uk/api/jobsLight").json():
        link = clean_link(row.get("redirectJobUrl"))
        if row.get("isPaused") or not link.startswith("http") or BAD_LINK.search(link):   # the employer's own page only
            continue
        low, high = row.get("annualSalaryFrom"), row.get("annualSalaryTo")
        kind = row.get("jobType") or ""
        visa = row.get("hasVisaSponsorship") == "Yes"
        text = f"{kind}. {row.get('expLevel') or ''} level. Skills: {', '.join(row.get('technologies') or [])}."
        out.append(ctx.new_item(src, row.get("name"), link, org=row.get("company"),
                                location=", ".join(x for x in (row.get("actualCity"), "United Kingdom") if x)
                                + (" (Remote)" if row.get("workplace") == "remote" else ""),
                                text=text, posted=row.get("activeFrom"), visa_feed=visa,
                                salary=ctx.money("GBP", low, high, "a year") if low else "",
                                **({"category_hint": "internship"} if kind == "Internship" else {})))
    return "https://devitjobs.uk/", out


def _feed(ctx, url):
    soup = BeautifulSoup(re.sub(r"<link>(.*?)</link>", r"<feedlink>\1</feedlink>", ctx.polite_get(url).text, flags=re.S), "html.parser")
    for item in soup.find_all("item"):
        text = lambda tag: (item.find(tag).get_text() if item.find(tag) else "").strip()
        yield (re.sub(r"^<!\[CDATA\[|\]\]>$", "", text("title")).strip(), text("feedlink") or text("guid"),
               re.sub(r"^<!\[CDATA\[|\]\]>$", "", text("description")), text("pubdate"))


def environmentjob(ctx, src):
    """'Employer, place, £pay. The advert…' in each description."""
    out = []
    for title, link, body, posted in _feed(ctx, src["url"]):
        body = ctx.text_of(ctx.html.unescape(body))
        head = re.split(r"(?<=[a-z0-9)])\.\s", body, maxsplit=1)[0]
        parts = [p.strip() for p in head.split(", ")]
        pay = re.search(r"£[\d,.]+(?:\s*(?:-|–|to)\s*£?[\d,.]+)?[^,.]*", head)
        out.append(ctx.new_item(src, title, clean_link(link), org=parts[0] if len(parts) > 1 else "",
                                location=parts[1] if len(parts) > 2 else "", text=body, posted=posted,
                                salary=pay.group(0).strip() if pay else "", default_country="GB"))
    employer_links(ctx, src, out)
    return src["url"], out


def anywhere(ctx, src):
    out = []
    for title, link, body, posted in _feed(ctx, src["url"]):
        role, _, org = title.rpartition(" at ")
        out.append(ctx.new_item(src, role or title, link, org=org if role else "", location="Remote (Worldwide)",
                                text=ctx.text_of(ctx.html.unescape(body)), posted=posted))
    employer_links(ctx, src, out)
    return src["url"], out


def cards(ctx, src):
    """Listing cards: the title is the link, and the employer and place are read from the card or the advert page."""
    found, rx = {}, re.compile(src["link_regex"])
    for url in [src["url"], *src.get("more_urls", [])]:
        if not ctx.robots_ok(url):
            raise RuntimeError("robots.txt disallows this page")
        soup = BeautifulSoup(ctx.polite_get(url).text, "html.parser")
        for a in soup.find_all("a", href=True):
            link = ctx.urljoin(url, a["href"]).split("#")[0]
            if not rx.search(link):
                continue
            box = a
            for _ in range(5):              # climb to the biggest block that is still about this one job
                up = box.parent
                if up is None or len({ctx.urljoin(url, x["href"]).split("#")[0] for x in up.find_all("a", href=True)
                                      if rx.search(ctx.urljoin(url, x["href"]))}) > 1:
                    break
                box = up
            title = ctx.one_line(a.get_text(" "), 160)
            if len(title) > len(found.get(link, ("", ""))[0]) or link not in found:
                found[link] = (title, box.get_text("\n", strip=True))
    if not found:
        raise RuntimeError("page loaded but no listings matched: the layout may have changed")
    out = []
    for link, (title, card) in found.items():
        parts = [x for x in ctx.urlparse(link).path.split("/") if x]
        title = re.sub(src.get("title_strip", r"(?!)"), "", title).strip()
        if len(title) < 8 or re.match(r"(?:view|read|see|apply|details|more)\b", title, re.I):     # 'View Details': use the address
            title = parts[-1].replace("-", " ").strip().capitalize()
        lines = [x.strip() for x in card.split("\n") if x.strip()]
        org, place = "", src.get("location", "")
        if src.get("org_after_title") and title in lines[:-1]:
            org = lines[lines.index(title) + 1]
        if src.get("path_fields"):           # /country/city/company/title-123
            country, city, org = (x.replace("-", " ").title() for x in parts[:3])
            place = f"{city}, {country}"
        if src.get("place_rx") and (m := re.search(src["place_rx"], card)):
            place = m.group(1).strip()
        closing = re.search(r"Closing\s+(\d{1,2})(?:st|nd|rd|th)?\s+([A-Z][a-z]+ \d{4})", card)
        if len(title) >= 8:
            out.append(ctx.new_item(src, title, link, org=org, location=place, text=card, visa_feed=bool(src.get("visa_feed")),
                                    default_country=src.get("country", ""),
                                    **({"deadline": ctx.deadline_in(f"Deadline: {closing[1]} {closing[2]}")} if closing else {})))
    employer_links(ctx, src, out)
    return src["url"], [i for i in out if classifier.category_of(i["title"])]
