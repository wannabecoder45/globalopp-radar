"""Journo Resources: every listing on its jobs board reaches the site, whatever site the listing links to and whatever
its match score ('keep_all' in sources.json)."""
import json
from pathlib import Path

import scoring

REPO = Path(__file__).resolve().parent.parent
BOARD = "https://www.journoresources.org.uk/journalism-jobs-internships/"


def card(href, label, tags, *meta, wrap_heading=False):
    head = f"<a href='{href}'><h3>{label}</h3></a>" if wrap_heading else f"<h3><a href='{href}'>{label}</a></h3>"
    return (f"<div class='jr-job'><div class='jr-job__head'>{head}<ul>{''.join(f'<li>{t}</li>' for t in tags)}</ul></div>"
            f"<div class='jr-job__meta'>{''.join(f'<p>{m}</p>' for m in meta)}</div></div>")


# Each listing in its own box: heading link and tags, then location, pay, closing date and sometimes 'via' a job site.
BOARD_HTML = ("<html><body><nav><a href='https://www.journoresources.org.uk/freelancing/'>Freelancing, Rates</a></nav><main>"
              "<h1>Journalism Jobs And Internships</h1><p>Show me jobs outside of London</p><h2>Current Jobs</h2><div class='jr-jobs'>"
              + card("https://www.journoresources.org.uk/job/communications-and-engagement-officer-rapid-response/",
                     "Communications and Engagement Officer (Rapid Response), Energy &amp; Climate Intelligent Unit",
                     ["Full-Time", "Senior Jobs"], "London", "£40,000–50,000pa", "Closes 10/01/2099")
              + card("https://www.journoresources.org.uk/job/junior-reporter-finextra-research/", "Junior Reporter, Finextra Research Ltd",
                     ["Full-Time", "Next Step Jobs"], "London", "£30,000–35,000pa", "Closes 01/01/2099", wrap_heading=True)
              + card("https://careers.wbd.com/global/en/job/WAMEGLOBALR000110066EXTERNALENGLOBAL/CNN-London-News-Desk-Reporting-Intern",
                     "CNN London News Desk Reporting Intern, Warner Bros Discovery", ["Internship"], "London", "£29,000pa", "Closes 06/12/2099",
                     "via <a href='https://careers.wbd.com/'>Warner Bros Discovery Careers</a>")
              + card("https://careers.itv.com/jobs/production-journalist-in-cardiff.3810", "Production Journalist, ITV",
                     ["Full-Time", "Next Step Jobs"], "Cardiff (Office-Based Only)", "£30,195–41,285pa", "Closes 06/12/2099")
              + card("https://www.artsjobs.org.uk/jobs/search/87460", "Marketing Assistant, Royal Philharmonic Orchestra",
                     ["Part-Time", "Starting Out"], "London", "£26,000pa pro rata", "Closes 15/12/2099",
                     "via <a href='https://www.artsjobs.org.uk/'>Arts Jobs</a>")
              + card("https://www.cv-library.co.uk/job/225880377/seo-copywriter?s=104029", "SEO Copywriter, You Platforms",
                     ["Full-Time", "Remote Working"], "Anywhere in the UK", "£28,000pa", "Closes 31/12/2099")
              + card("https://www.totaljobs.com/job/content-creator/salt-job108313317?WT.mc_id=A_RE_JOUPPC_MP2_C23_15_TJ",
                     "Content Creator, Entertainment, Salt", ["Full-Time"], "Manchester", "£45,000pa", "Closes 20/12/2099")
              + card("https://www.totaljobs.com/job/content-creator/salt-job108313317?WT.mc_id=A_RE_JOUPPC_MP2_C23_15_TJ",
                     "Content Creator, Entertainment, Salt", ["Full-Time"], "Manchester", "£45,000pa", "Closes 20/12/2099")
              + card("https://www.example-charity.org.uk/careers/", "Press Officer, Example Charity",
                     ["Full-Time"], "Leeds", "£31,000pa", "Closes 12/12/2099")
              + card("https://www.example-news.co.uk/vacancies/court-reporter", "Court Reporter, Old News Ltd",
                     ["Full-Time"], "Leeds", "£25,000pa", "Closes 01/01/2020")
              + "</div><h2>More From Journo Resources</h2>"
              "<h3><a href='https://www.journoresources.org.uk/journalism-cv-advice/'>How To Write A CV, According To Editors</a></h3>"
              "<h3><a href='https://twitter.com/intent/tweet?text=x'>Share this, on Twitter</a></h3>"
              "</main><footer><a href='https://www.journoresources.org.uk/job/footer-thing/'>Footer, Link</a></footer></body></html>")

DETAIL_HTML = ("<html><body><main><h1>Communications and Engagement Officer (Rapid Response), Energy &amp; Climate Intelligent Unit</h1>"
               "<p>Posted December 2, 2026</p><p>Location: London</p><p>Salary details: £40,000-50,000pa</p><p>Closes: 10/01/2099</p>"
               "<p>The ECIU is hiring a rapid-response communications officer to work with journalists.</p>"
               "<a href='https://eciu.pinpointhq.com/postings/1234-abcd'>Apply for this job</a>"
               "<a href='https://twitter.com/share?url=x'>Share</a></main></body></html>")

# The same board laid out as loose siblings: heading, tags and details one after another, with no box per listing.
FLAT_HTML = ("<html><body><main><h2>Current Jobs</h2><div class='entry-content'>"
             "<h3><a href='https://careers.itv.com/jobs/production-journalist-in-cardiff.3810'>Production Journalist, ITV</a></h3>"
             "<ul><li>Full-Time</li></ul><p>Cardiff</p><p>Salary details: £30,195–41,285pa</p><p>Closes: 06/12/2099</p>"
             "<h3><a href='https://jobs.rca.ac.uk/Vacancy.aspx?ref=141-26'>Content Editor (0.6FTE) FTC, Royal College of Art</a></h3>"
             "<ul><li>Part-Time</li></ul><p>London</p><p>£38,000pa pro rata</p><p>Closes 14/12/2099</p>"
             "<p>via <a href='https://jobs.rca.ac.uk/'>RCA Jobs</a></p>"
             "<h3><a href='https://uk.indeed.com/viewjob?jk=84f16ff73abc64ea&amp;from=jr'>Content Executive, Club Doncaster</a></h3>"
             "<p>Doncaster</p><p>£24,000pa</p><p>Closes 11/12/2099</p>"
             "</div></main></body></html>")

SRC = {"key": "page-journo-resources-jobs-and-internships", "name": "Journo Resources: jobs and internships", "kind": "page",
       "parser": "journoresources", "url": BOARD, "country": "GB", "category": "job", "field": "Data & Journalism", "keep_all": True,
       "official_links": True, "detail_limit": 10,
       "link_regex": "journoresources\\.org\\.uk/job/|totaljobs\\.com/job/|indeed\\.com/(viewjob|rc/clk)"}


def board(pipeline, monkeypatch, html):
    fake = pipeline.make_fake({"journoresources.org.uk/journalism-jobs-internships": html,
                               "journoresources.org.uk/job/communications-and-engagement-officer": DETAIL_HTML,
                               "journoresources.org.uk/job/junior-reporter-finextra-research": None})
    monkeypatch.setattr(pipeline.S, "get", fake)
    _, items = pipeline.fetch_journoresources(dict(SRC))
    return {i["title"]: i for i in items}, items


def test_every_listing_is_read_whatever_site_it_links_to(pipeline, monkeypatch):
    t, items = board(pipeline, monkeypatch, BOARD_HTML)
    assert len(items) == 9                     # ten boxes, one listed twice; articles, share links and the footer are not listings
    assert set(t) == {"Communications and Engagement Officer (Rapid Response)", "Junior Reporter", "CNN London News Desk Reporting Intern",
                      "Production Journalist", "Marketing Assistant", "SEO Copywriter", "Content Creator, Entertainment", "Press Officer",
                      "Court Reporter"}
    cnn = t["CNN London News Desk Reporting Intern"]          # links that the old list of job sites left out
    assert cnn["org"] == "Warner Bros Discovery" and cnn["url"].startswith("https://careers.wbd.com/global/en/job/WAMEGLOBALR000110066")
    assert (cnn["location"], cnn["salary"], cnn["deadline"]) == ("London", "£29,000pa", "2099-12-06")
    itv = t["Production Journalist"]
    assert (itv["org"], itv["location"], itv["deadline"]) == ("ITV", "Cardiff (Office-Based Only)", "2099-12-06")
    assert t["Marketing Assistant"]["url"] == "https://www.artsjobs.org.uk/jobs/search/87460"
    assert "Part-Time" in t["Marketing Assistant"]["text"] and t["Marketing Assistant"]["part_time_hint"]
    seo = t["SEO Copywriter"]
    assert seo["url"] == "https://www.cv-library.co.uk/job/225880377/seo-copywriter?s=104029" and seo["location"] == "Anywhere in the UK (Remote)"
    assert t["Content Creator, Entertainment"]["org"] == "Salt"
    assert t["Content Creator, Entertainment"]["url"] == "https://www.totaljobs.com/job/content-creator/salt-job108313317"
    eciu = t["Communications and Engagement Officer (Rapid Response)"]        # hosted by Journo Resources: its page is read
    assert eciu["org"] == "Energy & Climate Intelligent Unit" and eciu["apply_url"] == "https://eciu.pinpointhq.com/postings/1234-abcd"
    assert eciu["posted_at"].startswith("2026-12-02") and eciu["deadline"] == "2099-01-10" and "rapid-response" in eciu["text"]
    assert t["Junior Reporter"]["org"] == "Finextra Research Ltd" and t["Junior Reporter"]["deadline"] == "2099-01-01"


def test_listings_laid_out_as_loose_siblings(pipeline, monkeypatch):
    t, items = board(pipeline, monkeypatch, FLAT_HTML)
    assert len(items) == 3
    itv = t["Production Journalist"]
    assert (itv["location"], itv["salary"], itv["deadline"]) == ("Cardiff", "£30,195–41,285pa", "2099-12-06")
    rca = t["Content Editor (0.6FTE) FTC"]
    assert (rca["org"], rca["location"], rca["salary"], rca["deadline"]) == ("Royal College of Art", "London", "£38,000pa pro rata", "2099-12-14")
    don = t["Content Executive"]
    assert (don["location"], don["deadline"], don["url"]) == ("Doncaster", "2099-12-11", "https://uk.indeed.com/viewjob?jk=84f16ff73abc64ea")


def test_keep_all_shows_listings_outside_the_profile(pipeline, monkeypatch):
    monkeypatch.setattr(pipeline, "PROFILE", scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text())))
    fake = pipeline.make_fake({"journoresources.org.uk/journalism-jobs-internships": BOARD_HTML,
                               "journoresources.org.uk/job/communications-and-engagement-officer": DETAIL_HTML})
    monkeypatch.setattr(pipeline.S, "get", fake)

    def run(keep_all):
        cfg = json.loads(json.dumps(pipeline.CFG))
        for p in cfg["pages"]:
            if p["name"].startswith("Journo Resources"):
                p["keep_all"] = keep_all
        monkeypatch.setattr(pipeline, "CFG", cfg)
        pipeline.HEALTH.clear()
        for f in pipeline.DATA.glob("*.json"):
            f.unlink()
        assert pipeline.run() == 0
        opp = json.loads((pipeline.DATA / "opportunities.json").read_text())
        return {i["title"] for i in opp["items"] if i["source_key"].startswith("page-journo")}

    gated = run(False)
    kept = run(True)
    assert "Marketing Assistant" not in gated                # the profile gate alone drops this one
    assert "Press Officer" not in gated                      # and a link to a careers page rather than the advert
    assert {"Marketing Assistant", "SEO Copywriter", "Content Creator, Entertainment", "Production Journalist",
            "CNN London News Desk Reporting Intern", "Junior Reporter", "Communications and Engagement Officer (Rapid Response)",
            "Press Officer"} <= kept
    assert "Court Reporter" not in kept                     # closed in 2020: a passed deadline still takes a listing off


# Details written as labelled spans inside one box, with no location for one listing and a 'via' link right after the pay.
SPANS_HTML = ("<html><body><main><h2>Current Jobs</h2><section>"
              "<article><h3><a href='https://jobs.example-trust.org.uk/vacancies/1234/data-reporter'><strong>Data Reporter</strong>, Example Trust</a></h3>"
              "<div class='meta'><span><strong>Location:</strong> Bristol</span> <span class='pay'>£32,000pa</span> "
              "<span>Closes</span> <span>09/01/2099</span></div></article>"
              "<article><h3><a href='https://careers.example-media.com/job/987/audience-editor'>Audience Editor, Example Media</a></h3>"
              "<ul><li>Full-Time</li></ul><div class='meta'><span>£36,000pa</span> <span>via</span> <a href='https://careers.example-media.com/'>Example Careers</a>"
              " <span>Closing date: 2 February 2099</span></div></article>"
              "</section></main></body></html>")


def test_labelled_spans_and_dates_split_across_tags(pipeline, monkeypatch):
    t, items = board(pipeline, monkeypatch, SPANS_HTML)
    assert len(items) == 2
    d = t["Data Reporter"]
    assert (d["org"], d["location"], d["salary"], d["deadline"]) == ("Example Trust", "Bristol", "£32,000pa", "2099-01-09")
    e = t["Audience Editor"]
    assert (e["location"], e["salary"], e["deadline"]) == ("", "£36,000pa", "2099-02-02")    # the 'via' site is not a location


def jr_li(href, label, labels, locsal, closes, via="", desc="", jr_class=""):
    return (f"<li class='job{jr_class} tag-124'><div><div class='titleEmployer'><h3><a href='{href}'>{label}</a>"
            f"<ul class='jr-job-labels'>{''.join(f'<li>{t}</li>' for t in labels)}</ul></h3></div>"
            f"<div class='locationSalary'>{locsal}</div>"
            + (f"<div class='citation'><a href='https://careers.example.com/'>via {via}</a></div>" if via else "")
            + f"</div><div><div class='expiryDate'>Closes {closes}</div></div>"
            + (f"<div class='journoDetails'><div class='logo'><img src='/logo.png'></div><div class='description'><p>{desc}</p></div></div>" if desc else "")
            + "</li>")


# The board as it is built (December 2026): li.job boxes with the tags inside the heading, 'Place - Pay' in one field.
REAL_HTML = ("<html><body><header><a href='https://www.journoresources.org.uk/jobs/'>Jobs</a></header><main>"
             "<p>Show me jobs outside of London</p><h3>Current Jobs</h3><ul class='jobs'>"
             + jr_li("https://www.journoresources.org.uk/job/sir-samuel-brittan-fellowship/", "Sir Samuel Brittan Fellowship, The Financial Times",
                     ["Internship"], "London - £2,500 monthly bursary", "23/12/2099",
                     desc="This six-month fellowship, set up to honour the memory of Sir Samuel Brittan, places a graduate at the FT.", jr_class=" journo")
             + jr_li("https://www.journoresources.org.uk/job/junior-reporter-finextra-research/", "Junior Reporter, Finextra Research Ltd",
                     ["Full-Time", "Next Step Jobs"], "London. Hybrid (minimum 2 days in the office) - £30,000-35,000pa", "01/01/2099", jr_class=" journo")
             + jr_li("https://careers.wbd.com/global/en/job/WAMEGLOBALR000110067EXTERNALENGLOBAL/CNN-London-Sports-Intern",
                     "CNN London Sports Intern, Warner Bros Discovery", ["Internship"], "London - £29,000pa", "06/12/2099", via="WBD")
             + jr_li("https://careers.itv.com/jobs/production-journalist-in-cardiff.3810", "Production Journalist, ITV", ["Full-Time", "Next Step Jobs"],
                     "Cardiff (this is an office-based role unsuitable for hybrid working). - £30,195-41,285pa", "06/12/2099")
             + jr_li("https://www.itvjobs.com/job/head-of-publicity", "Head of Publicity: Influencer and Streaming, ITV", ["Full-Time", "Senior Jobs"],
                     "White City, London - 3 days a week in the office - £60,000 - £70,000pa", "09/12/2099")
             + jr_li("https://www.totaljobs.com/job/content-creator/salt-job108313253", "Content Creator, Entertainment, Salt", ["Full-Time", "Senior Jobs"],
                     "Germany, Dusseldorf - €50,000-60,000pa", "11/12/2099")
             + jr_li("https://www.totaljobs.com/job/technical-trainee/itv-job1", "Technical Trainee, ITV", ["Apprenticeship", "Starting Out"],
                     "London - London Living Wage, paid monthly", "18/12/2099")
             + jr_li("https://www.example-agency.co.uk/jobs/freelance-pr", "Freelance PR Specialist / Journalist – Press & Media, H2O Recruitment Services",
                     ["Freelance Gig", "Remote Working"], "Remote - Freelance Rate", "21/12/2099")
             + "</ul></main><footer><a href='https://www.journoresources.org.uk/about/'>About, Us</a></footer></body></html>")


def test_the_board_as_it_is_built(pipeline, monkeypatch):
    t, items = board(pipeline, monkeypatch, REAL_HTML)
    assert len(items) == 8
    want = {"Sir Samuel Brittan Fellowship": ("London", "£2,500 monthly bursary", "2099-12-23"),
            "Junior Reporter": ("London. Hybrid (minimum 2 days in the office)", "£30,000-35,000pa", "2099-01-01"),
            "CNN London Sports Intern": ("London", "£29,000pa", "2099-12-06"),
            "Production Journalist": ("Cardiff (this is an office-based role unsuitable for hybrid working)", "£30,195-41,285pa", "2099-12-06"),
            "Head of Publicity: Influencer and Streaming": ("White City, London - 3 days a week in the office", "£60,000 - £70,000pa", "2099-12-09"),
            "Content Creator, Entertainment": ("Germany, Dusseldorf", "€50,000-60,000pa", "2099-12-11"),
            "Technical Trainee": ("London", "London Living Wage, paid monthly", "2099-12-18"),
            "Freelance PR Specialist / Journalist – Press & Media": ("Remote", "Freelance Rate", "2099-12-21")}
    for title, (place, pay, closes) in want.items():
        assert (t[title]["location"], t[title]["salary"], t[title]["deadline"]) == (place, pay, closes), title
    assert "Internship" in t["CNN London Sports Intern"]["text"] and "via" not in t["CNN London Sports Intern"]["location"]
    assert "six-month fellowship" in t["Sir Samuel Brittan Fellowship"]["text"]
    assert t["Freelance PR Specialist / Journalist – Press & Media"]["org"] == "H2O Recruitment Services"
