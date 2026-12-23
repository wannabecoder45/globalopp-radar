import requests,re,json
from bs4 import BeautifulSoup
UA=json.load(open('pipeline/sources.json'))['user_agent']; H={'User-Agent':UA,'Accept':'*/*'}
def P(*a): print('PROBE',*[re.sub(r'\s+',' ',str(x)) for x in a],flush=True)
def safe(f):
    try: f()
    except Exception as e: P('FAIL',f.__name__,type(e).__name__,str(e)[:200])
def J(u,**k):
    r=requests.get(u,headers=H,timeout=40,**k); r.raise_for_status(); return r.json()
def dev():
    d=J('https://devitjobs.uk/api/jobsLight'); P('DEV',len(d),json.dumps(d[0])[:3000])
    import collections; P('DEVVISA',{k:collections.Counter(str(x.get(k)) for x in d).most_common(6) for k in d[0] if re.search('visa|type|exp|lang|work|cat',k,re.I)})
    P('DEVT',[x.get('name') for x in d if re.search('data|analyst|content|research',x.get('name') or '',re.I)][:40])
def eures():
    for kw,cc in [('journalist',['nl']),('data analyst',['nl','ie']),('communications officer',['nl','de','ie','be'])]:
        b={"resultsPerPage":5,"page":1,"sortSearch":"MOST_RECENT","keywords":[{"keyword":kw,"specificSearchCode":"EVERYWHERE"}],"publicationPeriod":None,"occupationUris":[],"skillUris":[],"requiredExperienceCodes":[],"positionScheduleCodes":[],"sectorCodes":[],"educationAndQualificationLevelCodes":[],"positionOfferingCodes":[],"locationCodes":cc,"euresFlagCodes":[],"otherBenefitsCodes":[],"requiredLanguages":[],"minNumberPost":None,"sessionId":"abc"}
        r=requests.post('https://europa.eu/eures/api/jv-searchengine/public/jv-search/search',json=b,headers=H,timeout=40); d=r.json(); P('EURES',kw,cc,d['numberRecords'],[(x['title'],x.get('availableLanguages'),(x.get('employer') or {}).get('name')) for x in d['jvs']]); 
        x=dict(d['jvs'][0]); x['description']=(x.get('description') or '')[:200]; P('EURESREC',json.dumps(x)[:1800])
def fourday():
    for u in ['https://4dayweek.io/api','https://4dayweek.io/api?page=2','https://4dayweek.io/api/v2/jobs?limit=2','https://4dayweek.io/api?search=research&country=united-kingdom']:
        r=requests.get(u,headers=H,timeout=40); P('4D',u,r.status_code,r.text[:200])
    d=J('https://4dayweek.io/api'); x=d['jobs'][0]; P('4DREC',json.dumps({k:(v if len(str(v))<200 else str(v)[:120]) for k,v in x.items()})[:2500]); P('4DT',[(y['title'],y.get('location_continent') or y.get('location')) for y in d['jobs'][:25]])
    P('4DDOC',BeautifulSoup(requests.get('https://4dayweek.io/developers',headers=H,timeout=40).text,'html.parser').get_text(' ')[:3500])
def nav():
    d=J('https://arbeidsplassen.nav.no/stillinger/api/search?q=phd%20media'); x=d['hits']['hits'][0]; P('NAV',d['hits']['total'],json.dumps(x)[:2500])
def cards():
    for u,rx in [('https://www.internwise.co.uk/internship-search',r'/job/\d+'),('https://www.eurobrussels.com/jobs',r'job_display/\d+'),('https://relocate.me/international-jobs',r'/international-jobs/|/[a-z-]+/[a-z-]+/[a-z0-9-]+-\d+'),('https://visasponsor.jobs/api/jobs?country=United%20Kingdom',r'/(api/)?jobs/[0-9a-f]{10}'),('https://undutchables.nl/vacancies',r'/vacancies/\d+|/vacancies/[a-z0-9-]{10}'),('https://goodmoves.org/search',r'/vacancy/'),('https://www.jobsgopublic.com/jobs',r'/job[s]?/'),('https://www.wcva.cymru/jobs/',r'job|swydd'),('https://www.ratemyplacement.co.uk/search-jobs',r'/jobs?/|/placement'),('https://unjobnet.org/jobs',r'/jobs/detail'),('https://networks.h-net.org/jobs',r'/jobs/\d+'),('https://marie-sklodowska-curie-actions.ec.europa.eu/jobs',r'jobs?/'),('https://www.academics.com/jobs?q=phd+media',r'/jobs/|jobid'),('https://ijnet.org/en/opportunities',r'/en/opportunity|/en/story'),('https://weizenbaum-institut.de/en/jobs/',r'job|pdf'),('https://www.iamexpat.nl/career/jobs-netherlands',r'/jobs-netherlands/[a-z-]+/'),('https://www.e4s.co.uk/jobs',r'/job/'),('https://universityaffairs.ca/search-job/',r'job_id='),('https://jobs.cardiffmet.ac.uk/',r'vacanc'),('https://www.jobs.ac.uk/search/?keywords=internship',r'/job/')]:
        try:
            r=requests.get(u,headers=H,timeout=40); s=BeautifulSoup(r.text,'html.parser'); seen=[]
            for a in s.find_all('a',href=True):
                if re.search(rx,a['href']) and a['href'] not in [x[0] for x in seen]:
                    c=a.find_parent(['li','article','tr']) or a.parent.parent; seen.append((a['href'],a.get_text(' ',strip=True)[:90],c.get_text(' | ',strip=True)[:260] if c else ''))
            P('CARD',u,r.status_code,len(seen),seen[:4])
        except Exception as e: P('CARDFAIL',u,type(e).__name__)
def rss():
    for u in ['https://www.environmentjob.co.uk/jobs.rss','https://www.realworkfromanywhere.com/rss.xml','https://www.bond.org.uk/feed/?post_type=job','https://www.jobs.cam.ac.uk/job/?format=rss','https://www.nature.com/naturecareers/jobsrss/?keywords=phd+communication','https://www.timeshighereducation.com/unijobs/jobsrss/?keywords=phd+politics','https://jobs.economist.com/jobsrss/','https://www.remote1stjobs.com/rss','https://www.remote1stjobs.com/remote-jobs-api-rss-europe','https://jobicy.com/api/jobs?count=20&geo=uk','https://devitjobs.uk/job_feed.xml','https://www.meccsa.org.uk/feed/','https://iamcr.org/rss.xml','https://www.arbeitnow.nl/api/job-board-api','https://www.jobs.ac.uk/jobs/media-and-communications/?format=rss','https://ultimateasset.com/feed']:
        try:
            r=requests.get(u,headers=H,timeout=40); t=re.findall(r'<item.*?</item>',r.text,re.S); P('RSS',u,r.status_code,len(t),(t[0][:900] if t else r.text[:300]),[re.search(r'<title>(.*?)</title>',x,re.S).group(1)[:70] for x in t[:12]])
        except Exception as e: P('RSSFAIL',u,type(e).__name__)
for f in (dev,eures,fourday,nav,cards,rss): safe(f)
