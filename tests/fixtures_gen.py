"""Writes the simulated source responses with dates relative to now, so tests never go stale."""
import datetime as dt
import json
import datetime as _dt
NOW = _dt.datetime.now(_dt.timezone.utc)
from pathlib import Path


def write(dest: Path):
    dest.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    d = lambda days, mins=0: (now - dt.timedelta(days=days, minutes=mins)).isoformat(timespec="seconds").replace("+00:00", "Z")
    ms = lambda days: int((now - dt.timedelta(days=days)).timestamp() * 1000)
    rfc = lambda days: (now - dt.timedelta(days=days)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    future = (now + dt.timedelta(days=40)).strftime("%d %b %Y")
    past = (now - dt.timedelta(days=3)).strftime("%d %b %Y")
    gh_stripe = {"jobs": [
        {"title": "Software Engineer, Payments", "absolute_url": "https://stripe.com/jobs/listing/se-payments/1?gh_src=abc", "location": {"name": "London, UK"},
         "first_published": d(1), "updated_at": d(0), "departments": [{"name": "Payments"}],
         "content": "&lt;p&gt;Build payment systems.&lt;/p&gt;&lt;p&gt;We offer visa sponsorship and relocation assistance for this role.&lt;/p&gt;"},
        {"title": "Data Scientist, Risk", "absolute_url": "https://stripe.com/jobs/listing/ds-risk/2", "location": {"name": "New York, NY"},
         "first_published": d(2), "content": "&lt;p&gt;Model fraud risk. Pay range $180,000 - $250,000 per year.&lt;/p&gt;"},
        {"title": "Account Executive", "absolute_url": "https://stripe.com/jobs/listing/ae/3", "location": {"name": "Chicago, IL"},
         "first_published": d(1), "content": "&lt;p&gt;Applicants must be authorized to work in the US without sponsorship.&lt;/p&gt;"},
        {"title": "Software Engineering Intern, Summer 2027", "absolute_url": "https://stripe.com/jobs/listing/intern/4", "location": {"name": "Dublin"},
         "first_published": d(3), "content": "&lt;p&gt;Internship on the infrastructure team.&lt;/p&gt;"},
        {"title": "Staff Engineer, Old Posting", "absolute_url": "https://stripe.com/jobs/listing/old/5", "location": {"name": "Seattle, WA"},
         "first_published": d(60), "content": "old"}]}
    gh_stripe["jobs"].append(
        {"title": "Data Reporter, Payments", "absolute_url": "https://stripe.com/jobs/listing/data-payments/6?gh_src=abc",
         "location": {"name": "London, UK"}, "first_published": d(15),
         "content": "<p>Report on payments data. Visa sponsorship is available.</p>"}
    )
    gh_ft = {"jobs": [{"title": "Data Journalist", "absolute_url": "https://job-boards.eu.greenhouse.io/financialtimes33/jobs/77", "location": {"name": "London"},
                       "first_published": d(0, 20), "content": "&lt;p&gt;Join the FT data team. Skilled Worker sponsorship is available. Salary £45,000 - £55,000 per annum. Python and D3.&lt;/p&gt;"}]}
    lever_spotify = [
        {"text": "Newsroom Developer", "hostedUrl": "https://jobs.lever.co/spotify/abc", "createdAt": ms(1),
         "categories": {"location": "Stockholm, Sweden", "team": "Platform", "allLocations": ["Stockholm, Sweden"]},
         "descriptionPlain": "Build tools for the newsroom. Visa sponsorship is available.", "lists": [{"text": "What you bring", "content": "<li>Java</li><li>Go</li>"}],
         "additionalPlain": "Relocation support available.", "salaryRange": {"min": 60000, "max": 80000, "currency": "EUR", "interval": "per-year-salary"}},
        {"text": "Senior UX Designer", "hostedUrl": "https://jobs.lever.co/spotify/def", "createdAt": ms(2),
         "categories": {"location": "Remote - US", "team": "Design"}, "descriptionPlain": "Design listening experiences.", "workplaceType": "remote"}]
    ashby_openai = {"jobs": [
        {"title": "Research Engineer", "jobUrl": "https://jobs.ashbyhq.com/openai/r1", "location": "San Francisco", "publishedAt": d(1), "isListed": True,
         "descriptionPlain": "Train large models for a generic product.", "compensation": {"compensationTierSummary": "$300K – $450K • Offers Equity"}, "department": "Research"},
        {"title": "Policy Analyst, Elections", "jobUrl": "https://jobs.ashbyhq.com/openai/p2", "location": "Washington, DC", "publishedAt": d(0, 10), "isListed": True,
         "descriptionPlain": "You will investigate disinformation and coordinated inauthentic behaviour. We sponsor visas for this role."},
        {"title": "Hidden role", "jobUrl": "https://jobs.ashbyhq.com/openai/h3", "location": "London", "publishedAt": d(0), "isListed": False, "descriptionPlain": "x"}]}
    ashby_openai["jobs"].append(
        {"title": "AI Audit Investigator", "jobUrl": "https://jobs.ashbyhq.com/openai/audit", "location": "San Francisco",
         "publishedAt": d(1), "isListed": True, "descriptionPlain": "We offer H-1B sponsorship. Audit AI for public accountability."}
    )
    rss = f"""<!-- Do not remove -->
<?xml version="1.0" encoding="UTF-8" ?><rss version="2.0"><channel><title>Studentships</title>
<item><title><![CDATA[PhD Studentship: Misinformation & AI in news]]></title><link>https://jobs.nottingham.ac.uk/rss/click.aspx?ref=A1</link>
<description><![CDATA[<p>A fully funded studentship with a tax-free stipend of £21,805 per annum. Full international tuition fees are waived. Open to international applicants.</p><p>Closing Date: {future}</p>]]></description><pubDate>{rfc(2)}</pubDate></item>
<item><title><![CDATA[PhD Studentship: Rural economics]]></title><link>https://jobs.nottingham.ac.uk/rss/click.aspx?ref=A2</link>
<description><![CDATA[Fully funded. UK students only.]]></description><pubDate>{rfc(2)}</pubDate></item>
<item><title><![CDATA[EPSRC Doctoral Landscape Award studentship in robotics]]></title><link>https://jobs.nottingham.ac.uk/rss/click.aspx?ref=A3</link>
<description><![CDATA[EPSRC studentship in robotics.]]></description><pubDate>{rfc(1)}</pubDate></item>
<item><title><![CDATA[PhD Studentship: closed project]]></title><link>https://jobs.nottingham.ac.uk/rss/click.aspx?ref=A4</link>
<description><![CDATA[Stipend available. Closing Date: {past}]]></description><pubDate>{rfc(5)}</pubDate></item>
</channel></rss>"""
    page = """<html><body><div class="results">
<article><a href="/en/jobs/354999/phd-candidate-media-and-democracy">PhD candidate in Media and Democracy</a><p>University of Amsterdam</p><p>Employment contract for four years with salary scale P.</p></article>
<article><a href="/en/jobs/355000/postdoc-computational-social-science">Postdoc in Computational Social Science</a><p>Utrecht University</p></article>
<a href="/en/about">About AcademicTransfer and our services</a></div></body></html>"""
    register = "Organisation Name,Town/City,County,Type & Rating,Route\nThe Financial Times Limited,London,,Worker (A rating),Skilled Worker\nStripe Payments UK Ltd,London,,Worker (A rating),Skilled Worker\nBritish Broadcasting Corporation,London,,Worker (A rating),Skilled Worker\n"
    secs = lambda days: int((now - dt.timedelta(days=days)).timestamp())
    dmy = lambda days: (now - dt.timedelta(days=days)).strftime("%d/%m/%Y")
    arbeitnow = {"data": [
        {"slug": "data-analyst-adyen", "company_name": "Adyen N.V.", "title": "Data Analyst, Payments Insights", "location": "Amsterdam",
         "remote": False, "tags": ["data", "analytics"], "job_types": ["full time"], "url": "https://www.arbeitnow.com/jobs/companies/adyen/data-analyst-1",
         "description": "<p>Analyse payments data with Python and SQL and present findings to product teams.</p>", "created_at": secs(1)},
        {"slug": "investigative-reporter", "company_name": "Correctiv Media", "title": "Investigative Reporter (English)", "location": "Berlin",
         "remote": False, "tags": ["journalism"], "job_types": ["full time"], "url": "https://www.arbeitnow.com/jobs/companies/correctiv/investigative-reporter-2",
         "description": "<p>Join our investigations desk. You will use data analysis and OSINT to find stories. We provide visa sponsorship for this role.</p>", "created_at": secs(2)},
        {"slug": "warehouse", "company_name": "Lager GmbH", "title": "Warehouse Operative", "location": "Hamburg", "remote": False, "tags": [],
         "job_types": [], "url": "https://www.arbeitnow.com/jobs/companies/lager/warehouse-3",
         "description": "<p>Unfortunately we cannot offer visa sponsorship for this role.</p>", "created_at": secs(1)}],
        "links": {"next": None}}
    adzuna_gb = {"results": [
        {"title": "Data Journalist", "company": {"display_name": "The Financial Times Limited"}, "location": {"display_name": "London"},
         "redirect_url": "https://www.adzuna.co.uk/jobs/land/ad/1000", "created": d(1), "description": "Duplicate of the FT advert.", "salary_is_predicted": "0"},
        {"title": "Graduate Data Reporter", "company": {"display_name": "Stripe Payments UK Ltd"}, "location": {"display_name": "London, UK"},
         "salary_min": 42000, "salary_max": 48000, "salary_is_predicted": "0", "redirect_url": "https://www.adzuna.co.uk/jobs/land/ad/1001?utm_source=api",
         "created": d(2), "description": "Write data-driven stories about markets using Python. We offer Skilled Worker sponsorship.", "category": {"label": "PR, Advertising & Marketing Jobs"}},
        {"title": "Junior Research Analyst", "company": {"display_name": "Tiny Agency Ltd"}, "location": {"display_name": "Manchester"},
         "salary_min": 26000, "salary_max": 28000, "salary_is_predicted": "0", "redirect_url": "https://www.adzuna.co.uk/jobs/land/ad/1002",
         "created": d(2), "description": "Desk research and reports."},
        {"title": "Policy Researcher", "company": {"display_name": "Think Tank Ltd"}, "location": {"display_name": "London"},
         "salary_min": 38000, "salary_max": 38000, "salary_is_predicted": "1", "redirect_url": "https://www.adzuna.co.uk/jobs/land/ad/1003",
         "created": d(3), "description": "Research public policy and elections."}]}
    adzuna_nl = {"results": [
        {"title": "OSINT Investigator", "company": {"display_name": "Adyen N.V."}, "location": {"display_name": "Amsterdam, Noord-Holland"},
         "salary_min": 60000, "salary_max": 72000, "salary_is_predicted": "0", "redirect_url": "https://www.adzuna.nl/land/ad/2001",
         "created": d(1), "description": "You will investigate disinformation. EU Blue Card support is available.", "category": {"label": "Investigations"}}]}
    reed = {"results": [
        {"jobId": 1, "employerName": "Reach PLC", "jobTitle": "Graduate Data Journalist", "locationName": "London", "minimumSalary": 33500.0,
         "maximumSalary": 36000.0, "currency": "GBP", "expirationDate": dmy(-20), "date": dmy(2),
         "jobDescription": "Join our data desk and find stories in public data using Python and data visualisation. Visa sponsorship is available.", "jobUrl": "https://www.reed.co.uk/jobs/graduate-data-journalist/1"},
        {"jobId": 2, "employerName": "Old Co", "jobTitle": "Editorial Assistant", "locationName": "Leeds", "minimumSalary": 24000.0,
         "maximumSalary": 25000.0, "currency": "GBP", "expirationDate": dmy(3), "date": dmy(10),
         "jobDescription": "Closed advert.", "jobUrl": "https://www.reed.co.uk/jobs/editorial-assistant/2"},
        {"jobId": 3, "employerName": "Northern Post", "jobTitle": "Editorial Intern", "locationName": "Manchester", "minimumSalary": 24000.0,
         "maximumSalary": 24000.0, "currency": "GBP", "expirationDate": dmy(-30), "date": dmy(1),
         "jobDescription": "Paid internship on the data reporting team, 37.5 hours per week. You will work on data journalism. Skilled Worker sponsorship is available.",
         "jobUrl": "https://www.reed.co.uk/jobs/editorial-intern/3"},
        {"jobId": 4, "employerName": "Open Data Lab", "jobTitle": "Remote Research Intern", "locationName": "Remote", "minimumSalary": None,
         "maximumSalary": None, "currency": "GBP", "expirationDate": dmy(-30), "date": dmy(1),
         "jobDescription": "This is a remote internship, 16 hours a week. You will investigate misinformation. Visa sponsorship is available.",
         "jobUrl": "https://www.reed.co.uk/jobs/remote-research-intern/4"},
        {"jobId": 5, "employerName": "Court News UK", "jobTitle": "Court Reporter", "locationName": "Leeds", "minimumSalary": 28000.0,
         "maximumSalary": 30000.0, "currency": "GBP", "expirationDate": dmy(-30), "date": dmy(2),
         "jobDescription": "You will report on crown courts and analyse datasets to find trends. Visa sponsorship is available.", "jobUrl": "https://www.reed.co.uk/jobs/court-reporter/5"},
        {"jobId": 6, "employerName": "Court News UK", "jobTitle": "Court Reporter", "locationName": "Birmingham", "minimumSalary": 28000.0,
         "maximumSalary": 30000.0, "currency": "GBP", "expirationDate": dmy(-30), "date": dmy(2),
         "jobDescription": "You will report on crown courts and analyse datasets to find trends. Visa sponsorship is available.", "jobUrl": "https://www.reed.co.uk/jobs/court-reporter/6"}]}
    arbeitnow_uk = {"data": [
        {"slug": "graduate-data-analyst", "company_name": "Monzo", "title": "Data Reporter, Banking", "location": "Cardiff",
         "remote": False, "tags": ["data"], "job_types": ["full time"], "url": "https://www.arbeitnow.co.uk/jobs/companies/monzo/graduate-data-analyst-7",
         "description": "<p>Write data-led stories using SQL and Python. Visa sponsorship is available.</p>", "created_at": secs(1)},
        {"slug": "research-engineer", "company_name": "Wayve", "title": "Research Engineer, Simulation", "location": "London, United Kingdom",
         "remote": False, "tags": ["ml"], "job_types": ["full time"], "url": "https://www.arbeitnow.co.uk/jobs/companies/wayve/research-engineer-8",
         "description": "<p>Build simulation tools.</p>", "created_at": secs(2)}],
        "links": {"next": None}}
    fr7 = lambda days: (now - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.0000000")
    jooble_uk = {"totalCount": 2, "jobs": [
        {"title": "Data Journalist &amp; Analyst", "location": "Manchester", "snippet": "&nbsp;...<b>Data</b> journalist for our regional newsroom, finding stories in council data. Visa sponsorship is available.",
         "salary": "£34,000 - £38,000 per year", "source": "jobs.example", "type": "Full-time", "link": "https://uk.jooble.org/desc/9001",
         "company": "Northern News Ltd", "updated": fr7(1), "id": 9001},
        {"title": "Policy Analyst", "location": "London", "snippet": "Research and analysis on elections and public policy.",
         "salary": "", "source": "jobs.example", "type": "Full-time", "link": "https://uk.jooble.org/desc/9002",
         "company": "Civic Futures", "updated": fr7(2), "id": 9002}]}
    jsearch = {"status": "OK", "data": [
        {"job_id": "js-1", "employer_name": "Bellwether Media", "job_publisher": "LinkedIn", "job_title": "Data Reporter",
         "job_apply_link": "https://www.linkedin.com/jobs/view/4000001", "job_description": "We sponsor Skilled Worker visas for this role. Find and tell data stories.",
         "job_city": "London", "job_state": "England", "job_country": "GB", "job_is_remote": False, "job_posted_at_datetime_utc": d(1),
         "job_min_salary": 42000, "job_max_salary": 50000, "job_salary_period": "YEAR"}]}
    sr_list = {"content": [{"id": "744000101", "name": "Reporter ", "company": {"identifier": "ReachPLC", "name": "Reach PLC"}, "releasedDate": d(1),
                            "location": {"city": "London", "region": "England", "country": "gb", "remote": False, "fullLocation": "London, England, United Kingdom"},
                            "department": {"label": "Editorial"}, "ref": "https://api.smartrecruiters.com/v1/companies/ReachPLC/postings/744000101"}]}
    sr_detail = {"postingUrl": "https://jobs.smartrecruiters.com/ReachPLC/744000101-reporter",
                 "jobAd": {"sections": {"jobDescription": {"text": "<p>You will report on politics and analyse datasets to find stories for MyLondon. Skilled Worker sponsorship is available.</p>"}}}}
    rfc = lambda days: (now - dt.timedelta(days=days)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    bbc = ('<?xml version="1.0"?><rss version="2.0"><channel><title>BBC Jobs</title>'
           f'<item><title>Junior Journalist Apprenticeship - BBC Radio Orkney (Kirkwall, GB, KW15 1DT)</title><link>https://careers.bbc.co.uk/job/Kirkwall-Junior-Journalist-Apprenticeship/1201/?feedId=1&amp;utm_source=rss</link><description>Train as a journalist in local radio. This role cannot offer visa sponsorship.</description><pubDate>{rfc(1)}</pubDate></item>'
           f'<item><title>Snr Journalist Team Manager, BBC Verify (London, GB, W1A 1AA)</title><link>https://careers.bbc.co.uk/job/London-Snr-Journalist-Team-Manager-BBC-Verify/1202/?feedId=1</link><description>You will lead verification and OSINT journalism. Skilled Worker sponsorship is available.</description><pubDate>{rfc(2)}</pubDate></item>'
           '</channel></rss>')
    journo = ("<html><body><main>"
              "<div class='job'><a href='https://www.journoresources.org.uk/job/reporter-the-pharmacist/'>Reporter, The Pharmacist, Cogora</a><p>London</p></div>"
              "<div class='job'><a href='https://www.totaljobs.com/job/editorial-assistant/acme-job108302798?WT.mc_id=A_RE_JOUPPC'>Editorial Assistant, Acme Media</a></div>"
              "<div class='job'><a href='https://uk.indeed.com/viewjob?jk=20b3fb63b28835bf&amp;tk=abc123&amp;from=serp'>Journalism Intern, Northern Voices</a></div>"
              "<a href='https://www.journoresources.org.uk/journalism-jobs-internships/'>Jobs</a></main></body></html>")
    dlong = lambda days: (now - dt.timedelta(days=days)).strftime("%d %B %Y").lstrip("0")
    w4mp = ("<html><body><div class='leftcolumn'><div class='jobadvertdetailbox' id='jobid'><strong><a href='JobDetails.aspx?jobid=100881'>100881</a></strong>/"
            "<span itemprop='title'>Parliamentary Researcher</span>, for <span itemprop='hiringOrganization'>Office of an MP</span></div>"
            f"<div class='jobadvertdetailbox'>Location: London Salary: £30,000 - £34,000 Posted on {dlong(1)}, closes on {dlong(-20)}</div></div></body></html>")
    govuk = {"title": "Skilled Worker visa", "public_updated_at": d(3),
             "details": {"change_history": [{"public_timestamp": d(3), "note": "Updated salary thresholds."}]}}
    prog_open = ("<html><body><h1>Example Fellowship</h1><p>Applications are now open. Apply now.</p>"
                 f"<p>The deadline for applications is 15 January {NOW.year + 1}.</p>"
                 "<p>Fellows receive a stipend of £2,000 a month. The fellowship is supported by the Example Foundation and is open to "
                 "journalists from around the world. The fellowship supports investigative journalism.</p></body></html>")
    watchlist = {"every_hours": 24,
                 "visa": [{"name": "Skilled Worker visa", "country": "GB", "govuk": "/skilled-worker-visa", "why": "Salary rules."}],
                 "programmes": [{"name": "Example Fellowship", "title": "Example Fellowship", "org": "Example Institute", "type": "fellowship",
                                 "category": "fellowship", "group": "Fellowships", "listing": True, "country": "GB", "location": "London, UK",
                                 "url": "https://fellowship.example.org/apply", "why": "A test programme for journalists."}]}
    remotive = {"jobs": [
        {"id": 1, "url": "https://remotive.com/remote-jobs/writing/content-writing-intern-1", "title": "Data Journalism Intern", "company_name": "Newsroom Co",
         "category": "Writing", "job_type": "internship", "publication_date": d(1)[:19], "candidate_required_location": "Worldwide",
         "salary": "", "description": "<p>You will write data-driven reporting for our newsroom. 15 hours a week. Work visa sponsorship is available.</p>"},
        {"id": 2, "url": "https://remotive.com/remote-jobs/writing/editorial-intern-2", "title": "Editorial Intern", "company_name": "US Daily",
         "category": "Writing", "job_type": "internship", "publication_date": d(1)[:19], "candidate_required_location": "USA Only",
         "salary": "", "description": "<p>US residents only.</p>"},
        {"id": 3, "url": "https://remotive.com/remote-jobs/writing/senior-editor-3", "title": "Senior Editor", "company_name": "Newsroom Co",
         "category": "Writing", "job_type": "full_time", "publication_date": d(1)[:19], "candidate_required_location": "Worldwide",
         "salary": "", "description": "<p>Lead the desk.</p>"}]}
    remoteok = [{"legal": "API terms"},
                {"id": "9", "slug": "research-intern-9", "position": "Research Intern", "company": "Data Desk", "tags": ["research", "intern"],
                 "location": "Europe", "date": d(2), "url": "https://remoteok.com/remote-jobs/research-intern-9", "description": "<p>You will examine disinformation and conduct digital investigations. We provide visa sponsorship.</p>"}]
    wd_list = {"total": 3, "jobPostings": [
        {"title": "Reuters News Internship Program 2027 - Finance & Markets, London", "externalPath": "/job/United-Kingdom-London/Reuters-News-Internship_JREQ1",
         "postedOn": "Posted Yesterday"},
        {"title": "Desk Editor, AI News Production", "externalPath": "/job/India-Bengaluru-Karnataka/Desk-Editor_JREQ2", "postedOn": "Posted 3 Days Ago"},
        {"title": "Principal Software Engineer", "externalPath": "/job/United-States-of-America-Frisco-Texas/Principal-Software-Engineer_JREQ3", "postedOn": "Posted Today"}]}
    wd_detail = {"jobPostingInfo": {"title": "Reuters News Internship Program 2027 - Finance & Markets, London", "location": "United Kingdom, London",
                                    "jobDescription": "<p>A 12-week paid internship on the Reuters markets desk, 37.5 hours a week, starting June 2027. You will report on markets and analyse public datasets. Visa sponsorship is available.</p>",
                                    "timeType": "Full time", "remoteType": ""}}
    avature = ("<html><body><div class='results'>"
               "<article><h3><a href='https://bloomberg.avature.net/careers/JobDetail/2027-Summer-News-Internship-London/46001'>2027 Summer News Internship</a></h3>"
               "<div>London, United Kingdom</div><a href='https://bloomberg.avature.net/careers/JobDetail/2027-Summer-News-Internship-London/46001'>Apply</a></article>"
               "<article><h3><a href='https://bloomberg.avature.net/careers/JobDetail/2027-Summer-News-Internship-NY/46002'>2027 Summer News Internship</a></h3>"
               "<div>New York, New York, United States of America</div></article>"
               "</div></body></html>")
    avature_detail = "<html><body><h1>2027 Summer News Internship</h1><p>You will report on markets and analyse datasets. Visa sponsorship is available.</p></body></html>"
    filler = "".join(f"<tr><td>Filler Company {i} B.V.</td><td>{10000000 + i}</td></tr>" for i in range(60))
    ind = f"<html><body><h1>Public register Work</h1><table><tr><th>Organisation</th><th>KVK number</th></tr><tr><td>Adyen N.V.</td><td>34259528</td></tr>{filler}</table></body></html>"
    files = {"gh_stripe.json": json.dumps(gh_stripe), "gh_ft.json": json.dumps(gh_ft), "lever_spotify.json": json.dumps(lever_spotify),
             "ashby_openai.json": json.dumps(ashby_openai), "feed.xml": rss, "page.html": page, "register.csv": register,
             "arbeitnow.json": json.dumps(arbeitnow), "adzuna_gb.json": json.dumps(adzuna_gb), "adzuna_nl.json": json.dumps(adzuna_nl),
             "reed.json": json.dumps(reed), "ind_register.html": ind, "arbeitnow_uk.json": json.dumps(arbeitnow_uk),
             "jooble_uk.json": json.dumps(jooble_uk), "jsearch.json": json.dumps(jsearch), "sr_list.json": json.dumps(sr_list),
             "sr_detail.json": json.dumps(sr_detail), "bbc.xml": bbc, "journo.html": journo, "w4mp.html": w4mp,
             "govuk_skilled.json": json.dumps(govuk), "prog_open.html": prog_open, "watchlist.json": json.dumps(watchlist),
             "remotive.json": json.dumps(remotive), "remoteok.json": json.dumps(remoteok), "wd_list.json": json.dumps(wd_list),
             "wd_detail.json": json.dumps(wd_detail), "avature.html": avature, "avature_detail.html": avature_detail}
    for k, v in files.items():
        (dest / k).write_text(v)
    sources = {"user_agent": "test", "settings": {"max_per_board": 150, "max_total": 6000, "prune_days": 30, "request_delay_s": 0,
                                                  "max_detail_chars": 5000, "drop_negative": True, "uk_register": True, "register_nl": True,
                                                  "visa_rules": json.loads((Path(__file__).resolve().parent.parent / "pipeline" / "sources.json").read_text())["settings"]["visa_rules"]},
               "apis": [{"name": "Arbeitnow (visa-sponsored jobs, Europe)", "type": "arbeitnow", "pages": 2},
                        {"name": "Adzuna (UK)", "type": "adzuna", "country": "gb", "terms": ["data journalist", "reporter"]},
                        {"name": "Adzuna (Netherlands)", "type": "adzuna", "country": "nl", "terms": ["data"]},
                        {"name": "Reed (UK)", "type": "reed", "terms": ["data journalist"]},
                        {"name": "Arbeitnow UK (visa-sponsored jobs)", "type": "arbeitnow", "base": "https://www.arbeitnow.co.uk/api/job-board-api", "country": "gb", "pages": 2},
                        {"name": "Jooble (UK)", "type": "jooble", "host": "uk.jooble.org", "country": "gb", "terms": ["data journalist", "policy analyst"]},
                        {"name": "JSearch (Google for Jobs)", "type": "jsearch", "country": "gb", "queries": ["data journalist visa sponsorship in United Kingdom"]},
                        {"name": "Remotive (remote internships)", "type": "remote", "provider": "remotive", "searches": ["intern"]},
                        {"name": "Remote OK (remote internships)", "type": "remote", "provider": "remoteok"}],
               "ats": [{"org": "Stripe", "ats": "greenhouse", "slug": "stripe", "field": "Software & AI", "domain": "stripe.com", "sponsor_history": True},
                       {"org": "Reach plc", "ats": "smartrecruiters", "slug": "ReachPLC", "field": "Data & Journalism", "domain": "reachplc.com", "sponsor_history": False},
                       {"org": "Financial Times", "ats": "greenhouse", "slug": "financialtimes33", "eu": True, "field": "Data & Journalism", "domain": "ft.com", "sponsor_history": False},
                       {"org": "Spotify", "ats": "lever", "slug": "spotify", "field": "Software & AI", "domain": "spotify.com", "sponsor_history": True},
                       {"org": "OpenAI", "ats": "ashby", "slug": "openai", "field": "Software & AI", "domain": "openai.com", "sponsor_history": True},
                       {"org": "Ghost Co", "ats": "greenhouse", "slug": "ghostco", "field": "Software & AI", "domain": "ghost.example", "sponsor_history": False}],
               "sites": [{"name": "Reuters careers (Workday)", "type": "workday", "org": "Reuters (Thomson Reuters)", "host": "thomsonreuters.wd5.myworkdayjobs.com",
                          "tenant": "thomsonreuters", "site": "External_Career_Site"},
                         {"name": "Bloomberg careers (Avature)", "type": "avature", "org": "Bloomberg", "base": "https://bloomberg.avature.net/careers",
                          "searches": ["intern"], "max_per_search": 12}],
               "feeds": [{"name": "BBC Careers: journalist", "url": "https://careers.bbc.co.uk/services/rss/job/?locale=en_GB&keywords=journalist", "org": "BBC",
                          "register_name": "British Broadcasting Corporation", "title_location": True, "category": "job", "field": "Data & Journalism", "country": ""},
                         {"name": "University of Nottingham studentships", "url": "https://jobs.nottingham.ac.uk/RSS/rss.aspx?cat=213", "category": "phd",
                          "field": "Academia & PhDs", "country": "GB", "org": "University of Nottingham"}],
               "pages": [{"name": "Journo Resources: jobs and internships", "parser": "journoresources", "url": "https://www.journoresources.org.uk/journalism-jobs-internships/",
                          "field": "Data & Journalism", "country": "GB", "category": "job",
                          "link_regex": "journoresources\\.org\\.uk/job/|totaljobs\\.com/job/|indeed\\.com/(viewjob|rc/clk)"},
                         {"name": "W4MP: parliament, politics and policy jobs", "parser": "w4mp", "url": "https://www.w4mpjobs.org/SearchJobs.aspx?search=alljobs",
                          "field": "Policy & Think Tanks", "country": "GB", "category": "job"},
                         {"name": "Fellowships and funding (official pages)", "parser": "programmes", "category": "fellowship",
                          "url": "https://example.org/watchlist"},
                         {"name": "AcademicTransfer (Netherlands)", "url": "https://www.academictransfer.com/en/jobs/", "link_regex": "academictransfer\\.com/(en|nl)/jobs/\\d+/",
                          "category": "phd", "field": "Academia & PhDs", "country": "NL", "salaried": True}]}
    (dest / "sources.json").write_text(json.dumps(sources, indent=1))
    return dest
