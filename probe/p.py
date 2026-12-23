import requests,re,sys,json,concurrent.futures as cf,urllib.robotparser as rp
from urllib.parse import urlparse
UA=json.load(open('pipeline/sources.json'))['user_agent']
def rob(u):
    p=urlparse(u)
    try:
        r=requests.get(f'{p.scheme}://{p.netloc}/robots.txt',headers={'User-Agent':UA},timeout=15)
        if r.status_code>=400: return f'none{r.status_code}'
        q=rp.RobotFileParser(); q.parse(r.text.splitlines()); return 'yes' if q.can_fetch(UA,u) else 'NO'
    except Exception as e: return 'err'
def go(l):
    u,_,body=l.partition(' POST ')
    try:
        h={'User-Agent':UA,'Accept':'application/json, application/rss+xml, text/html, */*'}
        r=requests.post(u,json=json.loads(body),headers=h,timeout=30) if body else requests.get(u,headers=h,timeout=30)
        t=r.text; ct=r.headers.get('content-type','')
        n=t.count('<item')+t.count('<entry')
        s=re.sub(r'\s+',' ',t[:500]) if 'json' in ct or n else (re.search(r'<title[^>]*>([^<]*)',t) or [0,''])[1].strip()[:80]
        links=''
        if 'html' in ct:
            c={}
            for h in re.findall(r'href="([^"#]+)"',t):
                k=re.sub(r'[0-9a-f-]{8,}|\d+','N',h)[:60]; k='/'.join(k.split('/')[:5]); c.setdefault(k,[0,h]); c[k][0]+=1
            links=' LINKS '+str([(v[0],v[1][:100]) for k,v in sorted(c.items(),key=lambda x:-x[1][0])[:6]])
        return f'{r.status_code} rob={rob(u)} len={len(t)} items={n} {ct[:25]} | {u[:130]} | {s}{links}'
    except Exception as e: return f'ERR {u} {type(e).__name__} {str(e)[:80]}'
with cf.ThreadPoolExecutor(12) as ex:
    for x in ex.map(go,[l.strip() for l in open('probe/urls.txt') if l.strip()]): print('PROBE',x[:1500],flush=True)
