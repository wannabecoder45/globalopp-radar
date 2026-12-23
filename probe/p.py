import sys,json,os,collections; sys.path.insert(0,'pipeline')
import fetch_opportunities as f, requests
from concurrent.futures import ThreadPoolExecutor
names=set(json.load(open('probe/new.json'))); reg={"GB":f.load_uk(),"NL":f.load_nl()}
src=[s for s in f.build_sources() if s.get('name') in names]
print('PROBE sources',len(src))
with ThreadPoolExecutor(12) as ex: res=list(ex.map(f.timed_fetch,src))
for s,(u,items,ms,err) in zip(src,res):
    kept,why=[],collections.Counter()
    for it in items:
        try: ok,w=f.normalise(it,s,reg)
        except Exception as e: ok,w=False,'EXC '+repr(e)[:100]
        (kept.append(it) if ok else why.update([w]))
    print('PROBE',s['name'][:60],'|',ms//1000,'s | got',len(items),'kept',len(kept),'|',repr(err)[:160] if err else '',s.get('_diag','')[:200],'|',why.most_common(4))
    for k in kept[:6]: print('PROBE    +',k['fit'],k['category'],k['badge'],k['country'],'|',k['title'][:60],'|',k['org'][:30],'|',k['location'][:30],'|',k.get('deadline'),k['salary'][:25],'|',(k.get('apply_url') or k['url'])[:90],'|',(k['hours'] or {}).get('status'))
    if not kept and items: print('PROBE    raw',[ (i['title'][:40],i['org'][:20],i['location'][:20]) for i in items[:4]])
for o,h,site in json.load(open('probe/wd.json')):
    t=h.split('.')[0]
    try:
        r=requests.post(f'https://{h}.myworkdayjobs.com/wday/cxs/{t}/{site}/jobs',json={"appliedFacets":{},"limit":5,"offset":0,"searchText":"research analyst London"},headers={'Accept':'application/json'},timeout=20)
        print('PROBE WD',o,h,site,r.status_code,(r.json().get('total'),[p.get('title') for p in r.json().get('jobPostings',[])][:3]) if r.ok else '')
    except Exception as e: print('PROBE WD',o,h,site,type(e).__name__)
r=requests.get('https://4dayweek.io/api/v2/jobs?q=intern&country=United%20Kingdom&limit=3',timeout=30).json()
for j in r['data']:
    print('PROBE 4DJ',{k:(str(v)[:90]) for k,v in j.items()})
    d=requests.get('https://4dayweek.io/api/v2/jobs/'+j['slug'],timeout=30).json(); print('PROBE 4DD',[k for k in (d.get('data') or d)], [v for v in re.findall(r'https?://[^"\\ )]+',json.dumps(d)) if '4dayweek' not in v][:8]) if (re:=__import__('re')) else 0
    h=requests.get(j['url'],timeout=30).text; print('PROBE 4DH',sorted({x for x in re.findall(r'https?://[^"\\ <)]+',h) if not re.search('4dayweek|google|w3.org|schema|sentry|cloudfront|facebook|twitter|linkedin',x)})[:14])
