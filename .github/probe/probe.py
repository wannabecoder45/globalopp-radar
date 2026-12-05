"""One-off probe, round 3: Sky careers, PA Media, GOV.UK's new job service, Hunt UK Visa Sponsors, and why some
newsroom data roles are dropped by the radar's gate."""
import json, re, sys
import requests
S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 (compatible; GlobalOppRadar/1.0; +https://github.com/wannabecoder45/globalopp-radar)", "Accept-Language": "en-GB,en;q=0.8"})


def p(*a):
    print(*a, flush=True)


def get(url, **kw):
    try:
        r = S.get(url, timeout=30, **kw)
        p(f"## {url[:110]} -> HTTP {r.status_code} {r.headers.get('content-type','')[:35]} {len(r.text)}B final={r.url[:90]}")
        return r.text
    except Exception as e:
        p(f"## {url[:110]} -> ERROR {type(e).__name__} {str(e)[:120]}")
        return ""


p("==== SKY CAREERS ====")
p(get("https://careers.sky.com/robots.txt")[:800])
sm = get("https://careers.sky.com/sitemap.xml")
locs = re.findall(r"<loc>\s*([^<\s]+)", sm)
p("sitemap locs:", len(locs), [l for l in locs if "/jobs/" in l][:5], [l for l in locs if "sitemap" in l][:10])
for sub in [l for l in locs if l.endswith(".xml")][:6]:
    t = get(sub)
    jl = re.findall(r"<loc>\s*([^<\s]+/jobs/[^<\s]+)", t)
    p("   sub:", sub, "jobs:", len(jl), jl[:3])
h = get("https://careers.sky.com/jobs/t-R0057698")
m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', h, re.S)
if m:
    nd = m.group(1)
    p("NEXT_DATA bytes", len(nd), "| buildId", re.findall(r'"buildId":"([^"]+)"', nd)[:1])
    p("   keys sample:", re.findall(r'"([a-zA-Z_]{3,30})":', nd)[:60])
    p("   sponsorship text:", re.findall(r"[^.]{0,80}sponsor[^.]{0,80}", nd, re.I)[:3])
    p("   title/location:", re.findall(r'"(?:title|jobTitle|location|locationsText|postedOn|startDate)":"([^"]{0,80})"', nd)[:10])
else:
    p("no NEXT_DATA; head:", re.sub(r"\s+", " ", h[:300]))
p("   api urls in page:", sorted(set(re.findall(r'https?://[a-z0-9.-]+/[a-zA-Z0-9_/.-]*(?:api|cxs|search)[a-zA-Z0-9_/.?=&-]*', h)))[:15])
p("   sponsor wording in html:", re.findall(r"[^.<>]{0,90}sponsor[^.<>]{0,90}", h, re.I)[:3])
for host, tenant, sites in [("sky.wd3.myworkdayjobs.com", "sky", ["Sky", "Sky_Careers", "SkyCareers", "External", "Careers", "Sky-Careers"]),
                            ("skyuk.wd3.myworkdayjobs.com", "skyuk", ["Sky", "External", "Careers"]),
                            ("comcast.wd5.myworkdayjobs.com", "comcast", ["Comcast_Careers", "Sky"])]:
    for site in sites:
        s2 = requests.Session(); s2.headers.update(S.headers)
        try:
            s2.get(f"https://{host}/{site}", timeout=20)
            r = s2.post(f"https://{host}/wday/cxs/{tenant}/{site}/jobs", json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "data journalist"},
                        headers={"Accept": "application/json", "Content-Type": "application/json"}, timeout=20)
            ok = r.status_code == 200 and "jobPostings" in r.text
            p(f"   workday {host}/{site}: HTTP {r.status_code} {'HIT total=' + str(r.json().get('total')) + ' ' + str([x['title'][:40] for x in r.json().get('jobPostings', [])[:5]]) if ok else r.text[:80]}")
        except Exception as e:
            p(f"   workday {host}/{site}: ERR {type(e).__name__}")
for guess in ["https://careers.sky.com/api/jobs?search=data", "https://careers.sky.com/api/search?keyword=data", "https://careers.sky.com/jobs?search=data%20journalist",
              "https://careers.sky.com/search?keywords=data%20journalist"]:
    t = get(guess)
    p("   ", re.sub(r"\s+", " ", t[:200]), "| job links:", len(set(re.findall(r"/jobs/(?:t|wd)-R\d+", t))))

p("\n==== PA MEDIA ====")
h = get("https://pamediagroup.com/careers/")
p("   vacancy links:", sorted(set(re.findall(r'href="(https?://[^"]*(?:vacanc|job|career|apply|workable|greenhouse|lever|teamtailor|pinpoint|hireful|eploy|recruitee|bamboo)[^"]*)"', h, re.I)))[:20])
h = get("https://pamediagroup.com/?p=769")
p("   vacancy links:", sorted(set(re.findall(r'href="(https?://[^"]*(?:vacanc|job|apply|workable|greenhouse|lever|teamtailor|pinpoint|hireful|eploy|recruitee|bamboo)[^"]*)"', h, re.I)))[:30])
p("   titles:", re.findall(r"<h[23][^>]*>\s*(?:<a[^>]*>)?([^<]{4,90})", h)[:20])
p(get("https://pamediagroup.com/robots.txt")[:400])

p("\n==== GOV.UK new job service (jobs.service.gov.uk) ====")
p(get("https://www.jobs.service.gov.uk/robots.txt")[:800])
for u in ["https://www.jobs.service.gov.uk/jobs?keywords=data+journalist", "https://www.jobs.service.gov.uk/jobs?q=data+journalist",
          "https://www.jobs.service.gov.uk/jobs/search?keywords=journalist", "https://www.jobs.service.gov.uk/jobs/6a4e3c2febb1b4a7bb2e9460"]:
    t = get(u)
    p("   job links:", len(set(re.findall(r"/jobs/[0-9a-f]{24}", t))), "| title:", re.findall(r"<title>([^<]{0,90})", t)[:1],
      "| forms:", re.findall(r'<input[^>]+name="([a-z_]+)"', t)[:10])

p("\n==== HUNT UK VISA SPONSORS ====")
p(get("https://huntukvisasponsors.com/robots.txt")[:1200])
sm = get("https://huntukvisasponsors.com/sitemap.xml")
p("   sitemap head:", re.sub(r"\s+", " ", sm[:400]))
h = get("https://huntukvisasponsors.com/job/data-journalist-at-sky-fws-yb84vxz")
p("   apply links:", sorted(set(re.findall(r'href="(https?://(?!huntukvisasponsors)[^"]+)"', h)))[:15])
p("   still live:", re.findall(r"[^<>]{0,40}still live[^<>]{0,40}", h, re.I)[:3], "| posted:", re.findall(r"Posted At\s*</?[^>]*>?\s*([0-9/]+)", h)[:2])
t = get("https://huntukvisasponsors.com/terms")
p("   terms scraping words:", re.findall(r"[^.]{0,120}(?:scrap|automat|crawl|robot)[^.]{0,120}", t, re.I)[:4])

p("\n==== WHY THE GATE DROPS SOME NEWSROOM DATA ROLES ====")
sys.path.insert(0, "pipeline")
import fetch_opportunities as F
registers = {"GB": F.cached_register("uk_register", "UK licensed sponsor register", F.load_uk)}
srcs = {s["name"]: s for s in F.build_sources()}


def diagnose(name, pattern, **override):
    src = dict(srcs[name], **override)
    try:
        _, items = F.FETCHERS[src["kind"]](src)
    except Exception as e:
        p(f"{name}: fetch failed {e}")
        return
    p(f"{name}: {len(items)} fetched")
    for it in items:
        if re.search(pattern, it["title"], re.I):
            keep, why = F.normalise(dict(it), src, registers)
            p(f"   {'KEEP' if keep else 'DROP'} | {it['title'][:70]} | {it.get('location','')[:30]} | {why}")


diagnose("Bloomberg careers (Avature)", r"data|visual|graphic|intern", searches=["data visualisation", "graphics", "internship"], max_per_search=48, detail_limit=25)
diagnose("Reuters / Thomson Reuters careers (Workday)", r"intern|graphic|data", searches=["internship", "graphics"], max_jobs=40, detail_limit=20)
bbc = [n for n in srcs if n == "BBC Careers: data"]
if bbc:
    diagnose(bbc[0], r".")
