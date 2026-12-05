"""One-off probe: which job APIs and feeds answer from GitHub's runners, and what they hold."""
import json, re, sys, concurrent.futures as cf
import requests

UA = "Mozilla/5.0 (compatible; GlobalOppRadar/1.0; +https://github.com/wannabecoder45/globalopp-radar)"
S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Language": "en-GB,en;q=0.8"})
UK = re.compile(r"united kingdom|\buk\b|london|england|scotland|wales|manchester|edinburgh|glasgow|bristol|leeds|birmingham|cardiff|belfast|cambridge|oxford|\bgbr?\b", re.I)


def req(method, url, **kw):
    kw.setdefault("timeout", 25)
    try:
        return S.request(method, url, **kw)
    except Exception as e:
        return e


def show(label, r, n=600):
    if isinstance(r, Exception):
        print(f"## {label}: ERROR {type(r).__name__}: {str(r)[:160]}")
        return ""
    body = r.text or ""
    print(f"## {label}: HTTP {r.status_code} {r.headers.get('content-type','')[:40]} {len(body)}B -> {r.url[:120]}")
    return body


def items_of(body):
    return re.findall(r"<item>(.*?)</item>", body, re.S) or re.findall(r"<entry>(.*?)</entry>", body, re.S)


def rss(label, url, extra=()):
    body = show(label, req("GET", url))
    its = items_of(body)
    print(f"   items={len(its)}")
    for it in its[:5]:
        t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", it, re.S)
        l = re.search(r"<link>(.*?)</link>", it, re.S)
        d = re.search(r"<pubDate>(.*?)</pubDate>", it, re.S)
        tags = sorted(set(re.findall(r"<([a-z_]+:[a-z_]+)", it)))
        print(f"   - {(t.group(1) if t else '?')[:80]} | {(l.group(1) if l else '?')[:90]} | {(d.group(1) if d else '')[:25]} | {tags[:8]}")
    if not its:
        print("   head:", re.sub(r"\s+", " ", body[:300]))


def jshow(label, r, path=None, title=("title",), loc=("location",), n=6):
    body = show(label, r)
    if not body:
        return
    try:
        js = json.loads(body)
    except Exception:
        print("   not JSON; head:", re.sub(r"\s+", " ", body[:400]))
        return
    rows = js
    for p in (path or []):
        rows = rows.get(p, {}) if isinstance(rows, dict) else {}
    if isinstance(rows, dict):
        print("   keys:", list(rows)[:20])
        return
    print(f"   rows={len(rows)}; first keys={list(rows[0])[:25] if rows and isinstance(rows[0], dict) else ''}")
    for x in rows[:n]:
        if isinstance(x, dict):
            t = next((x.get(k) for k in title if x.get(k)), "?")
            l = next((x.get(k) for k in loc if x.get(k)), "")
            print(f"   - {str(t)[:80]} | {str(l)[:70]}")


def section_endpoints():
    print("\n==== MEDIA CONTACTS ====")
    print(show("robots", req("GET", "https://www.media-contacts.co.uk/robots.txt"))[:500])
    rss("job_feed", "https://www.media-contacts.co.uk/?feed=job_feed")
    rss("job_feed data", "https://www.media-contacts.co.uk/?feed=job_feed&search_keywords=data")
    jshow("wp-json job-listings", req("GET", "https://www.media-contacts.co.uk/wp-json/wp/v2/job-listings?per_page=100"), title=("title",), loc=("link",))
    b = show("jm-ajax", req("GET", "https://www.media-contacts.co.uk/jm-ajax/get_listings/?per_page=100&search_keywords=journalist"))
    print("   ", b[:300].replace("\n", " "))
    b = show("jobs page", req("GET", "https://www.media-contacts.co.uk/jobs/"))
    print("   job links:", sorted(set(re.findall(r'https://www\.media-contacts\.co\.uk/job/[^"\'#?]+', b)))[:12])

    print("\n==== NHS JOBS ====")
    print(show("robots", req("GET", "https://www.jobs.nhs.uk/robots.txt"))[:800])
    b = show("search_xml", req("GET", "https://www.jobs.nhs.uk/api/v1/search_xml?keyword=data%20analyst"))
    print("   ", re.sub(r"\s+", " ", b[:900]))
    b = show("search_xml page2", req("GET", "https://www.jobs.nhs.uk/api/v1/search_xml?keyword=data%20analyst&page=2"))
    print("   ", re.sub(r"\s+", " ", b[:200]))
    b = show("html search", req("GET", "https://www.jobs.nhs.uk/candidate/search/results?keyword=data%20analyst&language=en"))
    print("   adverts:", len(set(re.findall(r"/candidate/jobadvert/[A-Z0-9-]+", b))))

    print("\n==== AMAZON ====")
    print(show("robots", req("GET", "https://www.amazon.jobs/robots.txt"))[:500])
    jshow("search.json", req("GET", "https://www.amazon.jobs/en/search.json", params={"base_query": "intelligence analyst", "loc_query": "United Kingdom",
          "country": "GBR", "result_limit": 20, "offset": 0, "sort": "recent"}), path=["jobs"], loc=("normalized_location", "location"))

    print("\n==== GOOGLE ====")
    b = show("api v3", req("GET", "https://careers.google.com/api/v3/search/?q=data%20analyst&location=London%2C%20UK"))
    print("   ", b[:300].replace("\n", " "))
    b = show("results html", req("GET", "https://www.google.com/about/careers/applications/jobs/results/?q=%22analyst%22&location=London%2C%20UK"))
    print("   job ids:", len(set(re.findall(r"jobs/results/(\d{6,})", b))), "| AF_init:", b.count("AF_initDataCallback"))
    rb = show("google robots", req("GET", "https://www.google.com/robots.txt"))
    print("   ", [l for l in rb.splitlines() if "career" in l.lower()][:10])

    print("\n==== MICROSOFT ====")
    jshow("gcsservices", req("GET", "https://gcsservices.careers.microsoft.com/search/api/v1/search", params={"q": "threat intelligence", "lc": "United Kingdom",
          "l": "en_us", "pg": 1, "pgSz": 20, "o": "Recent", "flt": "true"}), path=["operationResult", "result", "jobs"])
    jshow("eightfold apply", req("GET", "https://apply.careers.microsoft.com/api/apply/v2/jobs", params={"domain": "microsoft.com", "query": "analyst",
          "location": "United Kingdom", "start": 0, "num": 10}), path=["positions"], title=("name",), loc=("location",))

    print("\n==== TIKTOK ====")
    jshow("lifeattiktok", req("POST", "https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts",
          json={"recruitment_id_list": [], "job_category_id_list": [], "subject_id_list": [], "location_code_list": [], "keyword": "analyst london", "limit": 12, "offset": 0},
          headers={"website-path": "tiktok", "Origin": "https://lifeattiktok.com", "Referer": "https://lifeattiktok.com/"}), path=["data", "job_post_list"])

    print("\n==== UN CAREERS ====")
    jshow("filteredV2", req("POST", "https://careers.un.org/api/public/opening/jo/list/filteredV2/en",
          json={"filterConfig": {"keyword": ""}, "pagination": {"page": 0, "itemPerPage": 10, "sortBy": "startDate", "sortDirection": -1}}),
          path=["data", "list"], title=("postingTitle", "jobTitle"), loc=("dutyStation", "location"))

    print("\n==== MADGEX RSS BOARDS ====")
    for lab, u in [("Guardian Jobs", "https://jobs.theguardian.com/jobsrss/?keywords=data+journalist"),
                   ("Guardian Jobs intern", "https://jobs.theguardian.com/jobsrss/?keywords=internship"),
                   ("THE unijobs", "https://www.timeshighereducation.com/unijobs/jobsrss/?keywords=data+analyst"),
                   ("New Scientist", "https://jobs.newscientist.com/jobsrss/?keywords=data"),
                   ("Third Sector", "https://jobs.thirdsector.co.uk/jobsrss/?keywords=research"),
                   ("Nature Careers", "https://www.nature.com/naturecareers/jobsrss/?keywords=data"),
                   ("Press Gazette", "https://jobs.pressgazette.co.uk/jobsrss/"),
                   ("Campaign", "https://jobs.campaignlive.co.uk/jobsrss/?keywords=data"),
                   ("Public Finance", "https://jobs.publicfinance.co.uk/jobsrss/?keywords=data"),
                   ("Charity Times", "https://jobs.charitytimes.com/jobsrss/?keywords=research"),
                   ("Museums Assoc", "https://jobs.museumsassociation.org/jobsrss/?keywords=research")]:
        rss(lab, u)

    print("\n==== SUCCESSFACTORS RSS ====")
    for lab, u in [("EY", "https://careers.ey.com/services/rss/job/?locale=en_GB&keywords=intelligence"),
                   ("EY forensic", "https://careers.ey.com/services/rss/job/?locale=en_GB&keywords=forensic"),
                   ("ITV", "https://careers.itv.com/services/rss/job/?locale=en_GB&keywords=data"),
                   ("Sky", "https://careers.sky.com/services/rss/job/?locale=en_GB&keywords=data"),
                   ("Bank of England", "https://www.bankofenglandjobs.co.uk/services/rss/job/?locale=en_GB&keywords=data"),
                   ("KPMG UK", "https://www.kpmgcareers.co.uk/services/rss/job/?locale=en_GB&keywords=data")]:
        rss(lab, u)

    print("\n==== OTHER CROSS-EMPLOYER ====")
    rb = show("hiring.cafe robots", req("GET", "https://hiring.cafe/robots.txt"))
    print("   ", rb[:400].replace("\n", " | "))
    b = show("my.greenhouse search", req("GET", "https://my.greenhouse.io/jobs?query=data%20journalist&location=United%20Kingdom"))
    print("   ", re.sub(r"\s+", " ", b[:200]))
    b = show("careerjet v4 (no key)", req("GET", "https://search.api.careerjet.net/v4/query?locale_code=en_GB&keywords=data%20journalist"))
    print("   ", b[:200])
    b = show("findajob", req("GET", "https://findajob.dwp.gov.uk/search?q=data+journalist"))
    b = show("w4mp", req("GET", "https://www.w4mpjobs.org/SearchJobs.aspx?search=alljobs"))

    print("\n==== NEWSROOM BOARDS: WHAT IS LIVE ====")
    b = show("News UK live-jobs.xml", req("GET", "https://www.newscareers.co.uk/live-jobs.xml"))
    for loc in re.findall(r"<loc>\s*([^<\s]+)", b):
        print("   ", loc.rstrip("/").split("/")[-1][:90])
    for lab, u in [("NYT", "https://boards-api.greenhouse.io/v1/boards/thenewyorktimes/jobs"),
                   ("FT", "https://boards-api.eu.greenhouse.io/v1/boards/financialtimes33/jobs"),
                   ("Nesta", "https://boards-api.greenhouse.io/v1/boards/nesta/jobs"),
                   ("Economist", "https://boards-api.greenhouse.io/v1/boards/theeconomistgroup/jobs")]:
        r = req("GET", u)
        body = show(lab, r)
        try:
            for j in json.loads(body)["jobs"]:
                loc = (j.get("location") or {}).get("name", "")
                if lab != "NYT" or UK.search(loc):
                    print(f"    - {j['title'][:70]} | {loc[:40]} | {j.get('updated_at','')[:10]}")
        except Exception:
            pass
    body = show("Telegraph workable", req("GET", "https://apply.workable.com/api/v1/widget/accounts/telegraph"))
    try:
        for j in json.loads(body)["jobs"]:
            print(f"    - {j['title'][:70]} | {j.get('city','')} | {j.get('published_on','')}")
    except Exception:
        pass
    r = req("GET", "https://fa-euxy-saasfaprod1.fa.ocs.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions",
            params={"onlyData": "true", "expand": "requisitionList.secondaryLocations",
                    "finder": "findReqs;siteNumber=CX_1,limit=100,sortBy=POSTING_DATES_DESC"})
    body = show("Guardian Oracle", r)
    try:
        for j in json.loads(body)["items"][0]["requisitionList"]:
            print(f"    - {j['Title'][:70]} | {j.get('PrimaryLocation','')[:40]} | {j.get('PostedDate','')}")
    except Exception as e:
        print("   ", e)


EMPLOYERS = {
    # OSINT, intelligence, risk and investigations
    "Graphika": ["graphika"], "Dataminr": ["dataminr"], "Recorded Future": ["recordedfuture"], "Flashpoint": ["flashpoint", "flashpointintel"],
    "Sayari": ["sayari", "sayarilabs"], "Kharon": ["kharon"], "Strider": ["striderintel", "strider"], "Babel Street": ["babelstreet"],
    "Primer": ["primer", "primerai"], "ZeroFox": ["zerofox"], "CCDH": ["counterhate", "ccdh"], "Blackbird.AI": ["blackbirdai"],
    "Fivecast": ["fivecast"], "Nardello": ["nardelloco", "nardello"], "Mintz Group": ["mintzgroup"], "K2 Integrity": ["k2integrity"],
    "Exiger": ["exiger"], "ComplyAdvantage": ["complyadvantage"], "Quantexa": ["quantexa"], "Chainalysis": ["chainalysis", "chainalysisinc"],
    "Elliptic": ["elliptic"], "TRM Labs": ["trmlabs", "trm-labs"], "Kpler": ["kpler"], "Windward": ["windward"], "Vortexa": ["vortexa"],
    "Signal AI": ["signalai", "signal-ai"], "Silobreaker": ["silobreaker"], "Sibylline": ["sibyllineltd", "sibylline"], "Moonshot": ["moonshot", "moonshotteam"],
    "Ripjar": ["ripjar"], "Logically": ["logically", "logicallyai"], "ISD": ["isdglobal", "isd"], "S-RM": ["s-rm", "srm", "srminform"],
    "Dragonfly": ["dragonflyintelligence", "dragonfly"], "Crisis24": ["crisis24"], "Global Witness": ["globalwitness", "global-witness"],
    "OCCRP": ["occrp"], "ACLED": ["acled", "acleddata"], "Lighthouse Reports": ["lighthousereports"], "Tech Against Terrorism": ["techagainstterrorism"],
    "GI-TOC": ["globalinitiative"], "RUSI": ["rusi"], "Crisis Group": ["crisisgroup"], "Amnesty": ["amnesty", "amnestyinternational"],
    "Privacy International": ["privacyinternational"], "Article 19": ["article19"], "C4ADS": ["c4ads"], "Atlantic Council": ["atlanticcouncil"],
    "Storyful": ["storyful"], "Full Fact": ["fullfact", "full-fact"], "Bellingcat": ["bellingcat"], "Forensic Architecture": ["forensicarchitecture"],
    "Pinkerton": ["pinkerton"], "Kroll": ["kroll"], "FTI Consulting": ["fticonsulting"], "Hakluyt": ["hakluyt"], "Alaco": ["alaco"],
    "Prescient": ["prescient"], "Healix": ["healix"], "Janes": ["janes"], "Valent Projects": ["valentprojects", "valent"],
    # data journalism, newsrooms, data publishers
    "ION Analytics": ["ion", "ionanalytics"], "Infopro Digital": ["infoprodigital", "InfoproDigital"], "Delinian": ["delinian", "euromoney"],
    "Law Business Research": ["lawbusinessresearch", "lbr"], "GlobalData": ["globaldata", "globaldataplc"], "Statista": ["statista"],
    "YouGov": ["yougov"], "Ipsos": ["ipsos", "Ipsos"], "Opinium": ["opinium"], "Savanta": ["savanta"], "More in Common": ["moreincommon"],
    "Ember": ["ember", "emberclimate", "ember-climate"], "Carbon Brief": ["carbonbrief"], "Tortoise": ["tortoisemedia", "tortoise"],
    "TBIJ": ["thebureauinvestigates", "tbij"], "The News Movement": ["thenewsmovement"], "PA Media": ["pamediagroup", "pamedia"],
    "National World": ["nationalworld"], "Future plc": ["futureplc"], "Immediate Media": ["immediatemedia"], "Axel Springer": ["axelspringer", "AxelSpringerSE"],
    "Politico": ["politico", "politicoeurope"], "Business Insider": ["businessinsider", "insider"], "The Information": ["theinformation"],
    "Vox Media": ["voxmedia"], "Conde Nast": ["condenast"], "BuzzFeed": ["buzzfeed"], "Datawrapper": ["datawrapper"], "Argus Media": ["argusmedia", "argus"],
    "Fastmarkets": ["fastmarkets"], "CRU Group": ["crugroup", "cru"], "Montel": ["montel"], "Energy Intelligence": ["energyintelligence"],
    "Oxford Economics": ["oxfordeconomics"], "Capital Economics": ["capitaleconomics"], "Euromonitor": ["euromonitor", "EuromonitorInternational"],
    "Mintel": ["mintel"], "Resolution Foundation": ["resolutionfoundation"], "Institute for Government": ["instituteforgovernment"],
    "Health Foundation": ["healthfoundation"], "Nuffield Trust": ["nuffieldtrust"], "King's Fund": ["kingsfund"], "Citizens Advice": ["citizensadvice"],
    "NatCen": ["natcen"], "Which?": ["which"], "Ofcom": ["ofcom"], "Newsquest": ["newsquest"], "Reach": ["reachplc"], "Bloomberg": ["bloomberg"],
    "Semafor": ["semafor"], "Puck": ["puck"], "Rest of World": ["restofworld"], "The Markup": ["themarkup"], "ProPublica": ["propublica"],
    "Our World in Data": ["ourworldindata", "owid"], "Flourish": ["flourish"], "Brunswick": ["brunswickgroup"], "Teneo": ["teneo"],
}


def ats_checks(slug):
    def gh(host):
        r = S.get(f"{host}/v1/boards/{slug}/jobs", timeout=20)
        if r.status_code != 200:
            return None
        return [((j.get("location") or {}).get("name", ""), j["title"]) for j in r.json().get("jobs", [])]

    def lever(host):
        r = S.get(f"{host}/v0/postings/{slug}?mode=json", timeout=20)
        if r.status_code != 200 or not isinstance(r.json(), list):
            return None
        return [((j.get("categories") or {}).get("location", ""), j["text"]) for j in r.json()]

    def ashby():
        r = S.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", timeout=20)
        if r.status_code != 200:
            return None
        return [(j.get("location", ""), j["title"]) for j in r.json().get("jobs", [])]

    def sr():
        r = S.get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100", timeout=20)
        if r.status_code != 200 or not r.json().get("totalFound"):
            return None
        return [(" ".join(str((j.get("location") or {}).get(k, "")) for k in ("city", "country")), j["name"]) for j in r.json().get("content", [])]

    def recruitee():
        r = S.get(f"https://{slug}.recruitee.com/api/offers/", timeout=20)
        if r.status_code != 200 or "offers" not in r.text[:50]:
            return None
        return [(j.get("location", ""), j["title"]) for j in r.json().get("offers", [])]

    def pinpoint():
        r = S.get(f"https://{slug}.pinpointhq.com/postings.json", timeout=20)
        if r.status_code != 200 or not r.text.startswith("{"):
            return None
        return [(str((j.get("location") or {}).get("name", "")), j["title"]) for j in r.json().get("data", [])]

    def teamtailor():
        r = S.get(f"https://{slug}.teamtailor.com/jobs.rss", timeout=20)
        if r.status_code != 200 or "<rss" not in r.text[:300]:
            return None
        return [("", t) for t in re.findall(r"<item>.*?<title>(.*?)</title>", r.text, re.S)]

    def personio():
        r = S.get(f"https://{slug}.jobs.personio.de/xml", timeout=20)
        if r.status_code != 200 or "<position>" not in r.text:
            return None
        return [(o, t) for o, t in re.findall(r"<office>(.*?)</office>.*?<name>(.*?)</name>", r.text, re.S)]

    return {"greenhouse": lambda: gh("https://boards-api.greenhouse.io"), "greenhouse-eu": lambda: gh("https://boards-api.eu.greenhouse.io"),
            "lever": lambda: lever("https://api.lever.co"), "lever-eu": lambda: lever("https://api.eu.lever.co"), "ashby": ashby,
            "smartrecruiters": sr, "recruitee": recruitee, "pinpoint": pinpoint, "teamtailor": teamtailor, "personio": personio}


def section_ats():
    print("\n==== ATS BOARDS (hits only) ====")
    jobs = []
    for org, slugs in EMPLOYERS.items():
        for slug in slugs:
            for ats, fn in ats_checks(slug).items():
                jobs.append((org, slug, ats, fn))

    def run(job):
        org, slug, ats, fn = job
        try:
            return org, slug, ats, fn()
        except Exception:
            return org, slug, ats, None

    hits = []
    with cf.ThreadPoolExecutor(48) as ex:
        for org, slug, ats, rows in ex.map(run, jobs):
            if rows is not None and len(rows):
                uk = [t for loc, t in rows if UK.search(loc or "")]
                hits.append((org, slug, ats, len(rows), uk))
    for org, slug, ats, n, uk in sorted(hits, key=lambda h: -len(h[4])):
        print(f"HIT {org} | {ats}:{slug} | {n} jobs, {len(uk)} UK | {'; '.join(t[:45] for t in uk[:5])}")


WORKDAY = [  # (tenant, [hosts], [sites])
    ("mastercard", ["mastercard.wd1"], ["CorporateCareers"]), ("mmc", ["mmc.wd1"], ["MMC"]), ("iqvia", ["iqvia.wd1"], ["IQVIA"]), ("citi", ["citi.wd5"], ["2"]),
    ("spgi", ["spgi.wd5"], ["SPGI_Careers"]), ("lseg", ["lseg.wd3"], ["Careers", "LSEG_Careers", "External"]),
    ("moodys", ["moodys.wd5", "moodys.wd1"], ["External", "Moodys", "Moodys_Careers", "Careers"]),
    ("morningstar", ["morningstar.wd5", "morningstar.wd1"], ["Americas", "EMEA", "External", "Careers", "Morningstar"]),
    ("informa", ["informa.wd3"], ["External", "Informa", "Careers", "informacareers"]),
    ("relx", ["relx.wd3"], ["relx", "RELX", "Careers", "External"]), ("fticonsulting", ["fticonsulting.wd1", "fticonsulting.wd5"], ["FTI_Careers", "External", "Careers"]),
    ("kroll", ["kroll.wd5", "kroll.wd1", "kroll.wd3"], ["Kroll", "External", "Careers", "kroll"]), ("pwc", ["pwc.wd3"], ["Global_Experienced_Careers", "Global_Campus_Careers"]),
    ("factset", ["factset.wd1", "factset.wd108"], ["FactSetCareers", "External"]), ("comcast", ["comcast.wd5"], ["Comcast_Careers"]),
    ("equifax", ["equifax.wd5"], ["External"]), ("transunion", ["transunion.wd5"], ["TransUnion"]), ("experian", ["experian.wd3", "experian.wd5"], ["Experian", "External", "Careers"]),
    ("kantar", ["kantar.wd3"], ["KANTAR", "Kantar", "External", "Careers"]), ("ipsos", ["ipsos.wd3"], ["Ipsos", "External", "Careers", "IpsosCareers"]),
    ("woodmackenzie", ["woodmackenzie.wd3", "woodmackenzie.wd1"], ["External", "WoodMackenzie", "Careers"]), ("gartner", ["gartner.wd5"], ["EXT"]),
    ("wpp", ["wpp.wd3"], ["wppcareers", "WPP", "External"]), ("dmgt", ["dmgt.wd3"], ["dmgt", "DMGT", "External", "Careers"]),
    ("argusmedia", ["argusmedia.wd3"], ["Argus", "External", "Careers"]), ("ihsmarkit", ["ihsmarkit.wd1"], ["ihsmarkitcareers"]),
    ("bbc", ["bbc.wd3"], ["BBC", "External", "Careers"]), ("ft", ["ft.wd3"], ["FT", "External"]), ("accenture", ["accenture.wd103"], ["AccentureCareers"]),
    ("deloitte", ["deloitte.wd1"], ["DeloitteUK", "External"]), ("ey", ["eyglobal.wd3"], ["EY"]), ("visa", ["visa.wd5"], ["Visa", "Jobs"]),
    ("paypal", ["paypal.wd1"], ["jobs"]), ("hsbc", ["hsbc.wd3"], ["external"]), ("barclays", ["barclays.wd3"], ["External_Career_Site_Barclays"]),
    ("lloyds", ["lbg.wd3"], ["LBG_Careers"]), ("natwest", ["rbs.wd3"], ["RBS"]), ("thomsonreuters", ["thomsonreuters.wd5"], ["External_Career_Site"]),
]


def section_workday():
    print("\n==== WORKDAY (hits only) ====")
    tries = [(t, h, s) for t, hosts, sites in WORKDAY for h in hosts for s in sites]

    def run(x):
        t, h, s = x
        try:
            r = S.post(f"https://{h}.myworkdayjobs.com/wday/cxs/{t}/{s}/jobs", json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "analyst"},
                       headers={"Accept": "application/json", "Content-Type": "application/json"}, timeout=20)
            if r.status_code == 200 and "jobPostings" in r.text:
                js = r.json()
                return t, h, s, js.get("total"), [p.get("title", "")[:40] + " @" + p.get("locationsText", "")[:20] for p in js.get("jobPostings", [])[:4]]
            return t, h, s, f"HTTP {r.status_code}", None
        except Exception as e:
            return t, h, s, type(e).__name__, None

    with cf.ThreadPoolExecutor(24) as ex:
        for t, h, s, total, sample in ex.map(run, tries):
            if sample is not None:
                print(f"HIT {t} | {h} | {s} | total(analyst)={total} | {'; '.join(sample)}")


if __name__ == "__main__":
    which = sys.argv[1:] or ["endpoints", "ats", "workday"]
    if "endpoints" in which:
        section_endpoints()
    if "ats" in which:
        section_ats()
    if "workday" in which:
        section_workday()
