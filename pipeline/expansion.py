"""Bounded, evidence-first discovery. Research leads and institution discovery are NOT vacancies."""
import datetime as dt
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
import requests
from urllib.parse import urlparse, urljoin
from urllib.robotparser import RobotFileParser
from bs4 import BeautifulSoup

TOPICS = ["computational journalism", "data journalism", "political communication",
          "algorithmic accountability", "AI transparency", "platform governance", "misinformation"]
COUNTRIES = [("GB", 16), ("DE", 22), ("NL", 10), ("BE", 8), ("IE", 5), ("DK", 5),
             ("SE", 6), ("NO", 5), ("FI", 5), ("AT", 5), ("CH", 5), ("FR", 12),
             ("CA", 14), ("US", 26), ("AU", 9), ("NZ", 4)]
TARGET = 1500
PAGE_BUDGET = 80
PROBE_BUDGET = 144
DISCOVERY_SECONDS = 180
PROBE_SECONDS = 220
PROBE_WORKERS = 12
QUERY_VERSION = 2
NEWSROOM_DIRECTORY = 'https://www.indiemedia.directory/'
NEWSROOM_TARGET = 1400
COUNTRY_SET = {c for c, _ in COUNTRIES}
CAREER_RX = re.compile(r"\b(?:careers?|job vacancies|vacancies|jobs|work (?:with|for|at) us|employment|stellenangebote|karriere|vacatures|ledige stillinger|offres d'emploi|recrutement)\b", re.I)
MATCH_RX = re.compile(r"\b(?:journalis\w*|newsroom|news media|political communication|misinformation|disinformation|algorithmic (?:accountability|governance|transparency)|platform (?:governance|accountability|transparency)|(?:AI|artificial intelligence) (?:transparency|governance|accountability|policy)|computational social science|digital (?:media|democracy)|media studies|data visuali[sz]ation|fact.checking|OSINT|policy analyst|research assistant|editorial|doctoral|phd|studentship|doktorand\w*|promovend\w*)\b", re.I)

def read(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default

def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")))

def domain(url):
    p = urlparse(url or "")
    h = (p.hostname or "").lower()
    if p.scheme not in ("http", "https") or p.username or p.password or p.port not in (None, 80, 443):
        return ""
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,63}", h) or h.endswith((".local", ".internal", ".localhost")):
        return ""
    return h.removeprefix("www.")

def related(url, site):
    h, s = domain(url), domain(site)
    return bool(h and s and (h == s or h.endswith("." + s) or s.endswith("." + h)))

def official_home(row):
    names = row.get("names") or []
    name = next((n.get("value") for n in names if "ror_display" in n.get("types", [])), "")
    sites = [v.get("value", "") for v in row.get("links", []) if v.get("type") == "website"]
    website = next((u for u in sites if domain(u)), "")
    cc = next((v.get("geonames_details", {}).get("country_code") for v in row.get("locations", [])), "")
    if not name or not website or cc not in COUNTRY_SET:
        return None
    return {"id": row["id"], "name": name, "website": website, "country": cc, "status": "discovered",
            "careers_url": "", "checked_at": "", "attempts": 0, "posting_count": 0}

def crawl_html(session, url, site, robots_cache):
    """No login, no CAPTCHA bypass, no redirects to untrusted websites, fail closed on robots errors."""
    if not related(url, site):
        raise ValueError("external domain: manual review")
    p = urlparse(url)
    base = p.scheme + "://" + p.netloc
    if base not in robots_cache:
        r = session.get(base + "/robots.txt", timeout=5, allow_redirects=False)
        if r.status_code not in (200, 404):
            raise ValueError("robots.txt unavailable or access refused")
        rp = RobotFileParser()
        rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        robots_cache[base] = rp
        time.sleep(0.3)
    if not robots_cache[base].can_fetch("GlobalOppRadar", url):
        raise ValueError("robots.txt disallows this path")
    r = session.get(url, timeout=6, allow_redirects=False, stream=True)
    if r.status_code in (301, 302, 303, 307, 308):
        new = urljoin(url, r.headers.get("Location", ""))
        r.close()
        if not related(new, site) or new == url:
            raise ValueError("external or looping redirect")
        # Resolve one redirect on the next scheduled scan, rather than following unbounded chains.
        return None, new
    r.raise_for_status()
    if "html" not in r.headers.get("Content-Type", "").lower():
        r.close()
        raise ValueError("not an HTML page")
    data = bytearray()
    try:
        for chunk in r.iter_content(32768):
            data.extend(chunk)
            if len(data) > 2_000_000:
                raise ValueError("page exceeds discovery size limit")
    finally:
        r.close()
    return BeautifulSoup(bytes(data), "html.parser"), url

def career_links(soup, url, site):
    matches = []
    for a in soup.find_all("a", href=True):
        label = a.get_text(" ", strip=True)
        href = urljoin(url, a["href"]).split("#")[0]
        if related(href, site) and href != url and CAREER_RX.search(label) and len(label) < 90:
            if re.search(r"\b(?:student careers|careers advice|career advice|career services|career centre|career center)\b", label, re.I):
                continue
            score = 2 if re.search(r"\b(?:vacancies|job opportunities|current jobs|stellenangebote|vacatures)\b", label, re.I) else 1
            matches.append((score, href))
    return [u for _, u in sorted(set(matches), reverse=True)]

def job_objects(obj):
    if isinstance(obj, list):
        for item in obj:
            yield from job_objects(item)
    elif isinstance(obj, dict):
        ty = obj.get("@type", [])
        if ty == "JobPosting" or isinstance(ty, list) and "JobPosting" in ty:
            yield obj
        if "@graph" in obj:
            yield from job_objects(obj["@graph"])

def parse_structured(soup, url, site, country, organisation):
    out = []
    for s in soup.select('script[type="application/ld+json"]')[:50]:
        try:
            payload = json.loads(s.string or s.get_text())
        except (ValueError, TypeError):
            continue
        for j in job_objects(payload):
            title = j.get("title") or j.get("name") or ""
            if not isinstance(title, str) or not MATCH_RX.search(title):
                continue
            href = j.get("url") or url
            if not isinstance(href, str):
                continue
            href = urljoin(url, href)
            if not related(href, site):
                continue
            description = BeautifulSoup(str(j.get("description") or ""), "html.parser").get_text("\n", strip=True)
            locs = j.get("jobLocation") or []
            locs = locs if isinstance(locs, list) else [locs]
            addresses = [l.get("address", {}) for l in locs if isinstance(l, dict)]
            addresses = [a for a in addresses if isinstance(a, dict)]
            loc = ", ".join(str(x) for a in addresses[:1] for x in (a.get("addressLocality"), a.get("addressCountry")) if isinstance(x, str))
            kind = j.get("employmentType") or ""
            kind = " ".join(str(x) for x in kind) if isinstance(kind, list) else str(kind)
            kind = kind.replace("FULL_TIME", "Full-time").replace("PART_TIME", "Part-time")
            out.append({"title": title, "url": href, "org": organisation, "location": loc,
                        "text": description[:5000], "posted": str(j.get("datePosted") or ""),
                        "deadline": str(j.get("validThrough") or "")[:10], "job_types": kind,
                        "default_country": country})
    return out


def media_directory_rows(soup):
    """Import only external domain links from active newsroom cards, never navigation."""
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        host = domain(href)
        if not host or related(href, NEWSROOM_DIRECTORY):
            continue
        label = a.get_text(" ", strip=True).strip("↗ ").lower().removeprefix("www.").rstrip("/")
        if label != host:
            continue
        card = None
        for p in a.parents:
            if getattr(p, "name", None) in ("main", "body", "html"):
                break
            txt = p.get_text("\n", strip=True)
            if len(txt) > 2500:
                break
            if re.search(r"(?m)^Active(?:\s+Local)?\s*$", txt) and not re.search(r"(?m)^Inactive\s*$", txt):
                heading = p.find(["h2", "h3", "h4"])
                other = next((k for k in p.find_all("a", href=True) if k != a and related(urljoin(NEWSROOM_DIRECTORY,k["href"]), NEWSROOM_DIRECTORY) and k.get_text(strip=True)), None)
                if heading or other:
                    card = p
                    break
        if card is None:
            continue
        name = (heading or other).get_text(" ", strip=True)[:120]
        if not name or len(name) < 2:
            continue
        desc = card.get_text(" ", strip=True)
        cc = "GB" if re.search(r"\b(?:United Kingdom|England|Wales|Scotland|Northern Ireland|UK)\b", desc, re.I) or host.endswith((".co.uk", ".org.uk", ".uk")) else "NL" if host.endswith(".nl") else "DE" if host.endswith(".de") else "BE" if host.endswith(".be") else ""
        if not cc and re.search(r"\b(?:United States|U\.S\.|Canada)\b", desc, re.I):
            cc = "CA" if "Canada" in desc else "US"
        priority = int(cc in {"GB","NL","DE","BE"}) * 4 + int(bool(re.search(r"\b(?:investigat\w*|data journalism|financial|economics|technology|policy|accountability|fact.check\w*)\b", desc, re.I)))
        yield {"id": "newsroom:" + host, "name": name, "website": href, "country": cc, "kind": "newsroom",
               "directory": NEWSROOM_DIRECTORY, "priority": priority, "status": "discovered", "careers_url": "",
               "checked_at": "", "attempts": 0, "posting_count": 0}

def discover_newsrooms(records, old, session, health, now_iso):
    if old.get("media_directory_checked", "")[:10] == now_iso[:10]:
        return old.get("media_directory_checked", "")
    count = 0
    try:
        soup, _ = crawl_html(session, NEWSROOM_DIRECTORY, NEWSROOM_DIRECTORY, {})
        if soup is None:
            raise ValueError("directory redirected")
        rows = sorted(media_directory_rows(soup), key=lambda r: -r["priority"])
        for row in rows[:NEWSROOM_TARGET]:
            host = domain(row["website"])
            if host not in records:
                records[host] = row
                count += 1
        if not rows:
            raise ValueError("no active newsroom cards matched; check directory format")
        health("Indie Media Directory", "directory", True, count, url=NEWSROOM_DIRECTORY)
        return now_iso
    except Exception as exc:
        health("Indie Media Directory", "directory", False, 0, exc, url=NEWSROOM_DIRECTORY)
        return old.get("media_directory_checked", "")

def discover(data, get, session, health, now, now_iso):
    """Find real institution websites with ROR; progressively probe a bounded queue.
    Distinct websites, completed checks, and successful posting sources are reported separately."""
    file = data / "institutions.json"
    old = read(file, {})
    records = {domain(x.get("website", "")): x for x in old.get("institutions", []) if domain(x.get("website", ""))}
    cursor = int(old.get("cursor", 0)) if old.get("query_version") == QUERY_VERSION else 0
    # Alternate countries so that a large UK or US directory cannot starve EU coverage.
    queries = [(cc, page) for page in range(1, max(n for _, n in COUNTRIES) + 1) for cc, n in COUNTRIES if page <= n]
    base = "https://api.ror.org/v2/organizations"
    added = 0
    academic_count = sum(x.get('kind') != 'newsroom' for x in records.values())
    discovery_started = time.monotonic()
    try:
        for _ in range(PAGE_BUDGET if academic_count < 1000 else 12):
            if academic_count + added >= TARGET or cursor >= len(queries) or time.monotonic() - discovery_started > DISCOVERY_SECONDS:
                break
            cc, page = queries[cursor]
            res = get(base, tries=1, params={"query": "university", "filter": "types:education,locations.geonames_details.country_code:" + cc, "page": page}).json()
            for row in res.get("items", []):
                item = official_home(row)
                if item and domain(item["website"]) not in records:
                    records[domain(item["website"])] = item
                    added += 1
            cursor += 1
        health("ROR institution discovery", "directory", True, added, url=base)
    except Exception as e:
        health("ROR institution discovery", "directory", False, 0, e, url=base)
    media_checked = discover_newsrooms(records, old, session, health, now_iso)
    # Prioritise unfinished career discovery, then unchecked sites; refresh established sources regularly.
    cutoff = (now - dt.timedelta(days=7)).isoformat()[:10]
    due = [x for x in records.values() if not x.get("checked_at") or x.get("checked_at", "")[:10] < cutoff
           or x.get("status") in ("career found", "redirect pending")
           or (x.get("status") == "posting source" and x.get("checked_at", "")[:10] < now_iso[:10])]
    due.sort(key=lambda x: (0 if x.get("status") in ("career found", "redirect pending") else 1 if not x.get("checked_at") else 2,
                            -x.get("priority", 0), x.get("checked_at", ""), x.get("attempts", 0)))
    started = time.monotonic()
    def probe(item):
        if time.monotonic() - started > PROBE_SECONDS:
            return 0, []
        with requests.Session() as local_session:
            local_session.headers.update(session.headers)
            return probe_one(item, local_session)

    def probe_one(item, session):
        robots = {}
        postings = []
        for item in [item]:
            site = item["website"]
            url = item.get("careers_url") or item.get("probe_url") or site
            item["attempts"] = item.get("attempts", 0) + 1
            item["checked_at"] = now_iso
            try:
                soup, final = crawl_html(session, url, site, robots)
                if soup is None:
                    if item["attempts"] > 3 and not item.get("posting_count"):
                        item["status"] = "manual review: redirect chain"
                    else:
                        if item.get("careers_url"):
                            item["careers_url"] = final
                        else:
                            item["probe_url"] = final
                        item["status"] = "redirect pending"
                    continue
                if not item.get("careers_url"):
                    links = career_links(soup, final, site)
                    if links:
                        item["careers_url"] = links[0]
                        item["status"] = "career found"
                    else:
                        item["status"] = "manual review: no careers link"
                    continue
                jobs = parse_structured(soup, final, site, item["country"], item["name"])
                # Inspect at most two highly relevant advert links per institution within the time budget.
                if not jobs:
                    checked = set()
                    for a in soup.find_all("a", href=True):
                        label = a.get_text(" ", strip=True)
                        href = urljoin(final, a["href"]).split("#")[0]
                        if (not MATCH_RX.search(label) or not related(href, site) or href == final or href in checked
                            or len(label) > 180 or time.monotonic() - started > PROBE_SECONDS):
                            continue
                        checked.add(href)
                        try:
                            detail, resolved = crawl_html(session, href, site, robots)
                            if detail is not None:
                                jobs.extend(parse_structured(detail, resolved, site, item["country"], item["name"]))
                        except Exception:
                            pass
                        if len(checked) >= 2:
                            break
                item["posting_count"] = len(jobs)
                item["status"] = "posting source" if jobs else "career page checked: no matching structured ads"
                postings.extend(jobs)
            except Exception as e:
                item["status"] = "manual review: access or format"
                item["note"] = str(e)[:100]
        return 1, postings

    # One independent session per domain; no parallel requests to the same institution.
    postings = []
    probes = 0
    # Reserve half the capacity for academic websites and half for newsroom websites.
    academics = [x for x in due if x.get('kind') != 'newsroom']
    newsrooms = [x for x in due if x.get('kind') == 'newsroom']
    selected = academics[:PROBE_BUDGET//2] + newsrooms[:PROBE_BUDGET//2]
    selected += (academics[PROBE_BUDGET//2:] + newsrooms[PROBE_BUDGET//2:])[:PROBE_BUDGET-len(selected)]
    with ThreadPoolExecutor(max_workers=PROBE_WORKERS) as pool:
        for checked, jobs in pool.map(probe, selected):
            probes += checked
            postings.extend(jobs)
    summary = {"generated_at": now_iso, "target": TARGET, "query_version": QUERY_VERSION, "cursor": cursor, "query_pages": len(queries),
               "institutions": list(records.values()), "discovered": len(records),
               "academic_discovered": sum(x.get("kind") != "newsroom" for x in records.values()),
               "newsroom_discovered": sum(x.get("kind") == "newsroom" for x in records.values()),
               "media_directory_checked": media_checked,
               "checked": sum(bool(x.get("checked_at")) for x in records.values()),
               "career_pages": sum(bool(x.get("careers_url")) for x in records.values()),
               "posting_sources": sum(x.get("status") == "posting source" for x in records.values()),
               "probes_this_run": probes}
    write(file, summary)
    health("Institution careers discovery", "directory", True, probes, "Checked websites; not a vacancy count")
    return postings

def research(data, get, health, now, now_iso):
    file = data / "research-intelligence.json"
    old = read(file, {})
    if old.get("generated_at", "")[:10] == now_iso[:10]:
        return
    groups = {}
    for key in ("Crossref", "OpenAlex", "UKRI"):
        groups[key] = [x for x in old.get("leads", []) if x.get("source") == key]
    terms = TOPICS[:]
    def crossref():
        out = {}
        base = "https://api.crossref.org/works"
        for term in terms:
            response = get(base, tries=1, params={"query.bibliographic": term, "filter": "from-pub-date:2024-01-01", "rows": 12,
                           "select": "DOI,title,author,published,URL"}).json()
            for w in response["message"]["items"]:
                title = (w.get("title") or [""])[0]
                if not MATCH_RX.search(title):
                    continue
                for a in (w.get("author") or [])[:4]:
                    name = " ".join(x for x in (a.get("given"), a.get("family")) if x)
                    affiliation = "; ".join(x.get("name", "") for x in a.get("affiliation", []) if x.get("name"))
                    if not name or not affiliation:
                        continue
                    id = (name.lower(), affiliation.lower())
                    out[id] = {"source":"Crossref","type":"Researcher lead","title":name,"organisation":affiliation,
                               "evidence":title,"url":w.get("URL") or "https://doi.org/" + w["DOI"],"topic":term}
        return list(out.values()), base
    def openalex():
        out = {}
        base = "https://api.openalex.org/works"
        # Keyless trial: bounded requests. No paid key or overage.
        for term in terms[:4]:
            response = get(base, tries=1, params={"search":term, "filter":"from_publication_date:2024-01-01",
                           "per-page":20, "select":"id,display_name,doi,authorships"}).json()
            for w in response.get("results", []):
                title = w.get("display_name") or ""
                if not MATCH_RX.search(title):
                    continue
                for a in (w.get("authorships") or [])[:4]:
                    person = a.get("author") or {}
                    inst = [i for i in a.get("institutions", []) if i.get("country_code") in COUNTRY_SET]
                    if not person.get("id") or not inst:
                        continue
                    out[person["id"]] = {"source":"OpenAlex","type":"Researcher lead","title":person.get("display_name") or "",
                        "organisation":", ".join(i["display_name"] for i in inst[:2]),"evidence":title,
                        "url":person["id"],"topic":term}
        return list(out.values()), base
    def ukri():
        out = {}
        base = "https://gtr.ukri.org/api/search/project"
        for term in terms:
            response = get(base, tries=1, params={"term":term,"page":1,"fetchSize":20,"selectedSortableField":"score",
                            "selectedSortOrder":"DESC","fields":"project.abs"}).json()
            for row in response.get("facetedSearchResultBean", {}).get("results", []):
                comp = row.get("projectComposition") or {}
                proj = comp.get("project") or {}
                title = proj.get("title") or ""
                if not MATCH_RX.search(title):
                    continue
                fund = proj.get("fund") or {}
                end = fund.get("end")
                if not isinstance(end,(int,float)) or end < now.timestamp()*1000:
                    continue
                url = proj.get("resourceUrl") or ""
                if not url.startswith("https://gtr.ukri.org/"):
                    continue
                end_date = dt.datetime.fromtimestamp(end/1000,dt.timezone.utc).date().isoformat()
                out[url] = {"source":"UKRI","type":"Active funded project","title":title,"organisation":"UKRI-funded research",
                            "evidence":"Grant end "+end_date,"url":url,"topic":term}
        return list(out.values()), base
    for label, fn in (("Crossref", crossref), ("OpenAlex", openalex), ("UKRI", ukri)):
        try:
            leads, base = fn()
            groups[label] = leads[:150]
            health(label + " research leads", "research", True, len(leads), url=base)
        except Exception as e:
            health(label + " research leads", "research", False, 0, e)
    write(file, {"generated_at":now_iso, "leads":[i for rows in groups.values() for i in rows],
                 "note":"Research and funding leads only. No vacancy, supervisor availability or personal funding eligibility is implied."})
