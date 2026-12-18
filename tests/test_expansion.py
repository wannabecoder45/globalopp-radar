"""Regression tests for employer rotation, deadlines, schedules and application searches."""
import datetime as dt
import json
from pathlib import Path

import classifier
import focus
from targeted_sources import early_careers, rotation

ROOT = Path(__file__).resolve().parents[1]


def test_employer_directory_unique_and_bounded(tmp_path):
    data = ROOT / "pipeline" / "boards.csv"
    boards = list(rotation.read_boards(data, []))
    # Baseline from Dec 17 includes disabled and auto-discovered boards.
    assert len(boards) >= 479 * 20
    assert len(boards) == len(data.read_text().splitlines()) - 1 == len({s["key"] for s in boards})
    assert all(s["kind"] in rotation.PLATFORMS for s in boards)
    first = boards[0]
    queue = rotation.Rotation(data, tmp_path, [{"ats": first["kind"], "slug": first["slug"].upper()}],
                              dt.datetime.now(dt.timezone.utc), 240)
    assert first["key"] not in queue.keys
    assert len(queue.select({})) == 240


def test_rotation_survives_missed_hours_errors_and_closures(tmp_path):
    csv = tmp_path / "boards.csv"
    csv.write_text("platform,slug,employer,priority\nashby,one,First,1\nlever,two,Second,0\n"
                   "lever,TWO,Second again,0\nrecruitee,three,Third,0\nashby,../bad,Unsafe,1\n")
    now = dt.datetime(2026, 12, 17, tzinfo=dt.timezone.utc)
    q = rotation.Rotation(csv, tmp_path, [], now, 2)
    a, b = q.select({})
    assert a["slug"] == "one" and len(q.keys) == 3
    q.record(a, True, 1)
    q.record(b, False)
    out = q.save()
    assert out["visited"] == 2 and out["failed"] == 1 and out["responded"] == 1
    row = {"source_key": a["key"], "checked_open_at": now.isoformat().replace("+00:00", "Z")}
    assert not q.carry(row, now)  # the latest successful index replaces the old copy
    future = now + dt.timedelta(hours=3)
    q = rotation.Rotation(csv, tmp_path, [], future, 1)
    [c] = q.select({"id": row})
    assert c["key"] not in {a["key"], b["key"]}
    assert q.carry(row, future)
    q.record(a, False)
    assert q.carry(row, future)
    assert not q.carry(row, now + dt.timedelta(days=11))


def test_rotating_board_flows_through_the_pipeline(pipeline, monkeypatch, tmp_path):
    p = pipeline
    monkeypatch.setattr(p, "HERE", tmp_path)
    (tmp_path / "boards.csv").write_text("platform,slug,employer,priority\nashby,desk,The Desk,1\n")
    p.SET["boards_per_run"] = 1
    live = [{"title": "Data Journalism Intern", "location": "London, UK", "isRemote": True,
             "jobUrl": "https://jobs.ashbyhq.com/desk/123", "employmentType": "PartTime",
             "descriptionPlain": "16 hours per week."}]
    def run(payload):
        p.HEALTH.clear()
        monkeypatch.setattr(p.S, "get", p.make_fake({"job-board/desk": json.dumps(payload)}))
        p.run()
        feed = json.loads((p.DATA / "opportunities.json").read_text())["items"]
        return [it for it in feed if it["source_key"] == "board-ashby-desk"]
    [row] = run({"jobs": live})
    assert row["remote"] and row["student_hours_stated"] and row["hours"]["h"] == 16
    assert run({"error": "temporary outage"})[0]["id"] == row["id"]
    assert run({"jobs": []}) == []


def test_programme_and_funding_evidence(pipeline):
    def signals(title, text=""):
        row = {"title": title, "text": text, "country": "GB", "org": "Test", "remote": False}
        ok, _ = classifier.classify(row, {})
        assert ok
        focus.annotate(row, text)
        return row
    assert signals("Summer Placement - Data Analyst")["pathway"] == "summer"
    assert signals("Editorial intern", "Our summer internship runs from June.")["pathway"] == "summer"
    assert not signals("Research Intern", "This internship is unpaid. Summer internship.")["pathway"]
    assert not signals("Data Reporter", "Graduate degree required.")["pathway"]
    assert not signals("Postgraduate Research Assistant")["pathway"]
    grad = signals("Data Science Graduate Programme", "Degree required: 2:1 and above")
    assert grad["pathway"] == "graduate" and "2:1" in grad["application_checks"][0]
    assert not signals("PhD in journalism", "International students welcome.")["pathway"]
    assert not signals("PhD studentship", "Fees only. No stipend.")["pathway"]
    paid = signals("Media PhD studentship", "£1,000 per annum training allowance.\nAnnual stipend £23,805.\nThere is no funding to support immigration costs.")
    assert paid["pathway"] == "funded" and "23,805" in paid["salary"]
    assert pipeline.PROFILE.hours_check(dict(paid, hours_raw={"part_time": True})) is None
    assert not classifier.classify({"title": "PhD in digital politics", "text": "No funding available.", "country": "GB"}, {})[0]


def test_gradcracker_dates_and_role_metadata(pipeline, monkeypatch):
    p = pipeline
    html = """<article aria-hidden="true"><h2><a href="/graduate-job/1/fake">Graduate Analyst</a></h2></article>
    <article data-search-result="23"><h2><a href="/hub/42/media/work-placement-internship/23/data" aria-label="Apply for the Summer Placement opportunity with Media Lab">Summer Placement - Data Analyst</a></h2>
    <dl><dt>Deadline</dt><dd>January 3rd, 2099</dd><dt>Location</dt><dd>London</dd>
    <dt>Salary</dt><dd>£24,000 pro rata</dd><dt>Degree required</dt><dd>2:1</dd></dl></article>"""
    src = dict(key="page-placement", kind="gradcracker", name="Placements", url="https://www.gradcracker.com/search/test",
               country="GB", category="internship")
    monkeypatch.setattr(p.S, "get", p.make_fake({"gradcracker.com/search": html}))
    _, [row] = early_careers.gradcracker(p, src)
    assert row["deadline"] == "2099-01-03" and row["org"] == "Media Lab" and row["location"] == "London"
    assert p.normalise(row, src, {})[0] and row["pathway"] == "summer"
    assert row["hours"]["status"] == "unknown"


def test_remote_worker_prefers_employer_deadline_and_contract(pipeline, monkeypatch):
    p = pipeline
    index = """<li class="job"><p class="jt"><a href="/jobs/123">Information Operations Intern (UK)</a></p>
     <p class="m"><a>Watch</a></p><div class="pat">Fully remote UK</div></li>"""
    job = """<script type="application/ld+json">{"@type":"JobPosting","employmentType":["FULL_TIME","TEMPORARY"],
      "validThrough":"2099-01-16T00:00:00Z","description":"Applications should be submitted by 3rd January 2099."}</script>"""
    monkeypatch.setattr(p.S, "get", p.make_fake({"test.uk/entry": index, "test.uk/jobs/": job}))
    src = dict(key="page-remote", kind="remote_worker", name="Remote Worker", country="GB", url="https://test.uk/entry")
    _, [row] = early_careers.remote_worker(p, src)
    assert row["deadline"] == "2099-01-03"
    assert p.normalise(row, src, {})[0] and row["remote"] and row["hours"]["status"] == "full"
    assert not row["student_hours_stated"] and "osint" in row["topics"]


def test_remote_feed_uses_region_and_job_type(pipeline, monkeypatch):
    p = pipeline
    body = """<rss><channel><item><title>Lab: Research Intern</title><link>https://example.org/jobs/1</link>
      <region>United Kingdom</region><type>Part-Time</type><description>15 hours a week</description></item>
      <item><title>News: Reporter</title><link>https://example.org/jobs/2</link><region>US only</region></item></channel></rss>"""
    monkeypatch.setattr(p.S, "get", p.make_fake({"example.org/rss": body}))
    src = dict(key="feed-remote", name="Remote", kind="remote_feed", provider="wwr", url="https://example.org/rss")
    _, [row] = early_careers.remote_feed(p, src)
    assert row["org"] == "Lab" and p.normalise(row, src, {})[0] and row["student_hours_stated"]
