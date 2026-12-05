"""One-off probe, round 2: field layouts of the new sources."""
import json, re
import requests
S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 (compatible; GlobalOppRadar/1.0; +https://github.com/wannabecoder45/globalopp-radar)", "Accept-Language": "en-GB,en;q=0.8"})

def p(*a):
    print(*a, flush=True)

p("==== MEDIA CONTACTS wp-json ====")
r = S.get("https://www.media-contacts.co.uk/wp-json/wp/v2/job-listings", params={"per_page": 100, "search": "data journalist"}, timeout=30)
p(r.status_code, r.headers.get("X-WP-Total"), r.headers.get("X-WP-TotalPages"))
for j in r.json()[:3]:
    p(json.dumps({k: j.get(k) for k in ("id", "date_gmt", "modified_gmt", "link", "title", "meta", "job-types", "job-categories", "class_list")})[:1500])
    p("   content:", re.sub(r"<[^>]+>", " ", j["content"]["rendered"])[:300])
r = S.get("https://www.media-contacts.co.uk/wp-json/wp/v2/job-listings", params={"per_page": 100, "page": 1, "_fields": "id,date_gmt,modified_gmt,title,meta"}, timeout=30)
p("all:", r.headers.get("X-WP-Total"), [(j["date_gmt"][:10], j["modified_gmt"][:10], j["title"]["rendered"][:40]) for j in r.json()][:100])

p("==== NHS search_xml ====")
x = S.get("https://www.jobs.nhs.uk/api/v1/search_xml", params={"keyword": "data analyst"}, timeout=30).text
p(x[:2600])
p("totals:", re.findall(r"<(totalPages|totalResults|pageNo|page)>(.*?)</", x)[:5])

p("==== GOOGLE results data ====")
h = S.get("https://www.google.com/about/careers/applications/jobs/results/", params={"q": '"intelligence"', "location": "London, UK"}, timeout=30).text
for m in re.finditer(r"AF_initDataCallback\(\{key: '(ds:\d+)'.*?data:(.*?), sideChannel: \{\}\}\);", h, re.S):
    p("block", m.group(1), len(m.group(2)))
    if m.group(1) == "ds:1":
        try:
            d = json.loads(m.group(2))
            p("top len", len(d), "jobs", len(d[0]) if d and isinstance(d[0], list) else "?", "| d[1:4]", str(d[1:4])[:200])
            job = d[0][0]
            for i, v in enumerate(job):
                p(f"   [{i}]", json.dumps(v)[:220])
        except Exception as e:
            p("parse error", e, m.group(2)[:300])

p("==== TIKTOK ====")
H = {"website-path": "tiktok", "Origin": "https://lifeattiktok.com", "Referer": "https://lifeattiktok.com/"}
def tt(body):
    r = S.post("https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts", json=body, headers=H, timeout=30)
    return r.json().get("data") or {}
d = tt({"recruitment_id_list": [], "job_category_id_list": [], "subject_id_list": [], "location_code_list": [], "keyword": "data analyst", "limit": 30, "offset": 0})
p("count", d.get("count"))
cities = {}
for j in d.get("job_post_list", []):
    ci = j.get("city_info") or {}
    cities[ci.get("code")] = ci.get("en_name")
p("cities:", cities)
j0 = (d.get("job_post_list") or [{}])[0]
p(json.dumps({k: j0.get(k) for k in ("id", "code", "title", "city_info", "recruit_type", "job_category", "job_post_info", "job_subject")})[:1500])
for code in ("CT_163", "CT_94"):
    d = tt({"recruitment_id_list": [], "job_category_id_list": [], "subject_id_list": [], "location_code_list": [code], "keyword": "analyst", "limit": 10, "offset": 0})
    p(code, d.get("count"), [((j.get("city_info") or {}).get("en_name"), j["title"][:40]) for j in d.get("job_post_list", [])[:5]])
r = S.get("https://api.lifeattiktok.com/api/v1/public/supplier/search/location/list", headers=H, timeout=30)
p("locations endpoint:", r.status_code, r.text[:200])
r = S.post("https://api.lifeattiktok.com/api/v1/config/job/filters/2", json={}, headers=H, timeout=30)
p("filters endpoint:", r.status_code, re.findall(r'"code":"(CT_\d+)","name":"[^"]*","en_name":"(London|United Kingdom|Dublin)"', r.text)[:5], r.text[:150])

p("==== UN ====")
r = S.post("https://careers.un.org/api/public/opening/jo/list/filteredV2/en", json={"filterConfig": {"keyword": "information management"},
           "pagination": {"page": 0, "itemPerPage": 5, "sortBy": "startDate", "sortDirection": -1}}, timeout=30).json()
p("keys", list(r), "data keys", list(r.get("data", {})))
j = r["data"]["list"][0]
p(json.dumps({k: j.get(k) for k in ("jobId", "postingTitle", "jobLevel", "dutyStation", "startDate", "endDate", "jobFamilyCode", "dept", "recruitmentType", "totalCount")})[:900])

p("==== AMAZON ====")
r = S.get("https://www.amazon.jobs/en/search.json", params={"base_query": "data analyst", "loc_query": "United Kingdom", "country": "GBR", "result_limit": 5, "sort": "recent"}, timeout=30).json()
p("hits", r.get("hits"))
j = r["jobs"][0]
p(json.dumps({k: j.get(k) for k in ("id_icims", "title", "job_path", "normalized_location", "location", "city", "posted_date", "company_name", "is_intern", "job_schedule_type", "url_next_step")})[:900])

p("==== EY / SF RSS London filter ====")
for q in ("keywords=forensic&location=London", "keywords=forensic+London", "q=forensic&locationsearch=London"):
    t = S.get(f"https://careers.ey.com/services/rss/job/?locale=en_GB&{q}", timeout=30).text
    p(q, len(re.findall("<item>", t)), re.findall(r"<item>\s*<title>(.*?)</title>", t, re.S)[:4])

p("==== HIRINGCAFE robots ====")
p(S.get("https://hiringcafe.com/robots.txt", timeout=30).text)

p("==== THE / Nature item ====")
t = S.get("https://www.timeshighereducation.com/unijobs/jobsrss/?keywords=data+journalist", timeout=30).text
p(re.findall(r"<item>.*?</item>", t, re.S)[:1])
t = S.get("https://www.nature.com/naturecareers/jobsrss/?keywords=data+analyst&location=united+kingdom", timeout=30).text
p("nature UK", len(re.findall("<item>", t)), re.findall(r"<item>\s*<title>(.*?)</title>", t, re.S)[:5])
t = S.get("https://www.timeshighereducation.com/unijobs/jobsrss/?keywords=research+assistant&countrycode=GB", timeout=30).text
p("THE UK", len(re.findall("<item>", t)), re.findall(r"<item>\s*<title>(.*?)</title>", t, re.S)[:5])

p("==== WORKDAY tenants with cookies ====")
for host, tenant, site in [("mastercard.wd1.myworkdayjobs.com", "mastercard", "CorporateCareers"), ("citi.wd5.myworkdayjobs.com", "citi", "2"),
                           ("mmc.wd1.myworkdayjobs.com", "mmc", "MMC"), ("factset.wd108.myworkdayjobs.com", "factset", "FactSetCareers")]:
    s2 = requests.Session(); s2.headers.update(S.headers)
    try:
        s2.get(f"https://{host}/{site}", timeout=30)
        r = s2.post(f"https://{host}/wday/cxs/{tenant}/{site}/jobs", json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "intelligence"},
                    headers={"Accept": "application/json", "Content-Type": "application/json"}, timeout=30)
        js = r.json()
        p(host, r.status_code, js.get("total"), [(x["title"][:40], x.get("locationsText", "")[:25]) for x in js.get("jobPostings", [])[:6]])
    except Exception as e:
        p(host, "ERR", e)
