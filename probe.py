import re, requests, json, time
from bs4 import BeautifulSoup
UA = "GlobalOppRadar/1.0 (+https://wannabecoder45.github.io/globalopp-radar/; personal job radar)"
S = requests.Session(); S.headers.update({"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.5"})
OPEN = re.compile(r"applications? (are |is )?(now )?open|apply now|now accepting applications|accepting applications|application (window|period) (is )?open|deadline( for applications)?( is)?:? \d{1,2}", re.I)
CLOSED = re.compile(r"applications? (are |is |have )?(now )?(closed|close[sd]? for)|not (currently )?(open|recruiting|accepting)|(will|is expected to) (re)?open|opens? (in|on|again)|next (round|intake|call)|no (current )?vacancies", re.I)
DL = re.compile(r"(deadline|closing date|applications? (close|closes|are due|must be (received|submitted))|apply by|due by|submit[^.]{0,30} by)[^.\n]{0,50}?((\d{1,2}(st|nd|rd|th)? (of )?)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?( \d{1,2}(st|nd|rd|th)?)?,? \d{4})", re.I)
OPENS = re.compile(r"(applications?|the call|call for applications|nominations?)[^.\n]{0,20}(will )?(re-?open|open)s?( on| in| from)? ((\d{1,2} )?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*( \d{1,2})?,?( \d{4})?)", re.I)
def txt(h):
    s = BeautifulSoup(h, "html.parser")
    for t in s(["script", "style", "noscript", "svg"]): t.decompose()
    return " ".join(s.get_text(" ").split()), (s.title.get_text(" ", strip=True) if s.title else "")
pages = """
https://reutersinstitute.politics.ox.ac.uk/journalist-fellowships
https://wallacehouse.umich.edu/knight-wallace/
https://jsk.stanford.edu/
https://jsk.stanford.edu/apply
https://nieman.harvard.edu/fellowships/
https://ksj.mit.edu/fellowship/
https://ksj.mit.edu/fellowships/
https://www.tarbellfellowship.org/
https://www.tarbellcenter.org/
https://www.tarbellcenter.org/fellowship
https://pulitzercenter.org/ai-accountability-fellowships
https://pulitzercenter.org/grants-fellowships/opportunities-journalists/ai-accountability-fellowships
https://pulitzercenter.org/grants-and-fellowships
https://www.wolfson.cam.ac.uk/press-fellowship
https://www.wolfson.cam.ac.uk/press-fellowships
https://www.pressfellowships.org/
https://www.ajf.sg/
https://www.humphreyfellowship.org/
https://www.usief.org.in/fellowships/
https://www.bellingcat.com/about/jobs/
https://www.bellingcat.com/about/vacancies/
https://www.nytco.com/careers/newsroom/fellowship/
https://oneworldmedia.org.uk/fellowship/
https://cyber.harvard.edu/getinvolved/fellowships
https://www.governance.ai/opportunities
https://erafellowship.org/
https://www.pivotal-research.org/fellowship
https://www.iaps.ai/fellowship
https://www.talosnetwork.org/talos-fellowship
https://datasociety.net/fellowships/
https://www.mozillafoundation.org/en/what-we-fund/fellowships/
https://www.journalismai.info/programmes/fellowship
https://www.lse.ac.uk/media-and-communications/polis/JournalismAI/Fellowship-Programme
https://www.felixscholarship.org/
https://www.inlaksfoundation.org/scholarships/
https://www.wallace-trust.org/
https://www.wallace-trust.org/charles-wallace-india-trust/
https://www.charleswallaceindiatrust.org/
https://ijnet.org/en/opportunities
https://www.journoresources.org.uk/journalism-fellowships/
https://www.journoresources.org.uk/opportunities/
https://www.journoresources.org.uk/journalism-awards-grants-fellowships/
https://www.journoresources.org.uk/job/sir-samuel-brittan-fellowship/
https://www.bbc.co.uk/careers/earlycareers/
https://wgsss.ac.uk/
""".split()
feeds = """
https://opportunitydesk.org/category/fellowships/feed/
https://opportunitydesk.org/category/journalism/feed/
https://opportunitydesk.org/tag/journalism/feed/
https://opportunitydesk.org/category/media/feed/
https://ijnet.org/en/rss.xml
https://ijnet.org/en/opportunities/rss.xml
https://ijnet.org/en/feed
https://www.journoresources.org.uk/feed/
""".split()
for u in pages:
    try:
        r = S.get(u, timeout=25); t, title = txt(r.text)
        o = OPEN.search(t); c = CLOSED.search(t); d = [m.group(0)[:90] for m in DL.finditer(t)][:3]; op = [m.group(0)[:80] for m in OPENS.finditer(t)][:2]
        print(f"PAGE {r.status_code} {u} -> {r.url[:90]} | {len(t)}c | {title[:70]}")
        if r.ok:
            print("   open:", (t[max(0,o.start()-60):o.end()+60] if o else "-")[:170])
            print("   closed:", (t[max(0,c.start()-60):c.end()+60] if c else "-")[:170])
            print("   deadline:", d, "| opens:", op)
            if "ijnet" in u or "journoresources" in u:
                s = BeautifulSoup(r.text, "html.parser"); hrefs = sorted({a["href"] for a in s.find_all("a", href=True) if re.search(r"/opportunit|/job/|fellowship", a["href"])})
                print("   links:", len(hrefs), hrefs[:12])
    except Exception as e:
        print(f"PAGE ERR {u} {type(e).__name__} {str(e)[:120]}")
    time.sleep(0.4)
for u in feeds:
    try:
        r = S.get(u, timeout=25)
        items = re.findall(r"<item>.*?<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", r.text, re.S)
        print(f"FEED {r.status_code} {u} | {len(items)} items | ctype {r.headers.get('content-type','')[:30]}")
        for x in items[:8]: print("   -", x[:110])
    except Exception as e:
        print(f"FEED ERR {u} {type(e).__name__} {str(e)[:120]}")
