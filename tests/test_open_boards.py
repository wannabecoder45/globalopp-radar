"""December 2026 fixes: jobs.ac.uk cards, stale adverts, spread-out scores, PhD noise and the new readers."""
import datetime as dt

import pytest
from bs4 import BeautifulSoup

import scoring
from conftest import REPO
import json


@pytest.fixture
def prof():
    return scoring.Profile(json.loads((REPO / "pipeline" / "profile.json").read_text()))


def test_jobs_ac_uk_card(pipeline):
    import re
    html = """<div id="list"><div class="r"><div><a href="/job/DUB132/officer">Public Affairs Officer</a></div><div>Department of Media</div>
      <div>University of Hertfordshire</div><div>Location: Hatfield</div><div>Salary: \u00a333,662 to \u00a339,560</div>
      <div>Date Placed: 22 Dec</div><div>Closes</div><div>11 Jan</div></div>
      <div class="r"><a href="/job/DUB133/other">Other job here</a></div></div>"""
    a = BeautifulSoup(html, "html.parser").find("a")
    _, f = pipeline.jobs_ac_card(a, re.compile(r"jobs\.ac\.uk/job/[A-Z0-9]+/"), "https://www.jobs.ac.uk/search/")
    assert f["org"] == "University of Hertfordshire" and f["location"] == "Hatfield" and f["salary"].startswith("\u00a333,662")
    assert f["deadline"].endswith("-01-11")


def test_short_deadline_rolls_over_the_year(pipeline):
    today = dt.date(2026, 12, 23)
    assert pipeline.short_deadline("Closes: 11 Jan Save", today) == "2027-01-11"
    assert pipeline.short_deadline("Closes: 20 Dec", today) == "2026-12-20"       # just closed, not next year
    assert pipeline.short_deadline("Closes 11 Jan 2027", today) == ""             # a full date is read elsewhere


def test_stale_adverts(pipeline):
    old = {"category": "internship", "posted_at": "2024-03-27T00:00:00Z", "title": "Research Intern"}
    assert pipeline.stale_advert(old, "2026-12-23")
    assert not pipeline.stale_advert({**old, "title": "Research Intern, Summer 2027"}, "2026-12-23")
    assert not pipeline.stale_advert({**old, "deadline": "2027-01-10"}, "2026-12-23")
    assert not pipeline.stale_advert({**old, "posted_at": "2026-11-20T00:00:00Z"}, "2026-12-23")


def test_scores_are_spread_out(prof):
    good = {"title": "Reporter", "category": "job", "country": "GB", "text": "news"}
    best = {"title": "Data journalist, investigations", "category": "job", "country": "GB", "badge": "Verified",
            "text": "data journalism OSINT misinformation Python SQL newsroom journalist politics"}
    a, b = prof.match(good)[0], prof.match(best)[0]
    assert a < b < 100


def test_phd_noise_is_dropped(prof):
    def keep(title, text=""):
        it = {"title": title, "category": "phd", "country": "GB", "text": text}
        s, _, th = prof.match(it)
        return prof.relevant(it, s, th)[0]
    assert keep("PhD in Media and Communication")
    assert keep("AHRC Doctoral Landscape Award studentships")
    assert not keep("PhD Studentship: Suppressing Incoherent Scatter in THz Communications")
    assert not keep("PhD position at the Department of Biomedicine", "Apply online.")
    assert not keep("[2027] Data Scientist - PhD Early Career", "social media platform")
    assert not keep("Lecturer with Ph.D. in Political Education")


def test_found_employers_join_the_board_search(pipeline):
    n = pipeline.remember_employers(["Example Research Trust", "Example Research Trust", "Acme Recruitment", "Abc"], "GB")
    assert n == 1
    assert "Example Research Trust" in pipeline.FOUND_FILE.read_text()


def test_internwise_title_from_address(pipeline, monkeypatch):
    page = '<div><a href="https://www.internwise.co.uk/job/1/research-intern-part-time">View Details</a></div>'
    monkeypatch.setattr(pipeline, "robots_ok", lambda u: True)
    monkeypatch.setattr(pipeline, "polite_get", lambda u, **k: type("R", (), {"text": page})())
    src = {"url": "https://www.internwise.co.uk/", "link_regex": r"internwise\.co\.uk/job/\d+", "name": "x", "key": "x", "detail_limit": 0}
    _, items = pipeline.FETCHERS["open_cards"](src)
    assert items[0]["title"] == "Research intern part time"


def test_licensed_sponsor_boards_join_the_rotation(pipeline, tmp_path):
    from targeted_sources import rotation
    d = tmp_path / "boards.csv"
    d.write_text("platform,slug,employer,priority\nlever,plainco,Plain Co,0\n")
    (tmp_path / "boards_sponsors.csv").write_text("platform,slug,employer\nteamtailor,goodpress,Good Press Ltd\n"
                                                  "workable,nolicence,No Licence Here\npinpoint,barnard,Barnard Trust\nlever,plainco,Plain Co\n")
    licensed = rotation.sponsor_index({"GB": {"good press", "barnard trust services", "plain"}}, pipeline.norm_org)
    q = rotation.Rotation(d, tmp_path, [], pipeline.NOW, 5, licensed, 10)
    assert {b["slug"] for b in q.sponsors} == {"goodpress", "barnard"}
    batch = q.select({})
    assert {b["slug"] for b in batch} == {"plainco", "goodpress", "barnard"} and len({b["key"] for b in batch}) == 3
    q.record(q.sponsors[0], True, 1)
    assert q.save()["licensed_sponsors"] == 2


def test_licensed_uk_job_in_a_relevant_field_is_kept():
    from targeted_sources import rotation
    job = {"title": "Communications Manager", "category": "job", "country": "GB", "on_register": True}
    assert rotation.sponsored_field(job)
    assert not rotation.sponsored_field({**job, "country": "US"}) and not rotation.sponsored_field({**job, "title": "Dentist"})
