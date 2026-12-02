from bs4 import BeautifulSoup
import expansion

def test_discover_only_real_official_urls():
    r = {"id":"https://ror.org/0123", "names":[{"types":["ror_display"],"value":"Test University"}],
         "links":[{"type":"website","value":"https://test.example.edu/"}],
         "locations":[{"geonames_details":{"country_code":"GB"}}]}
    assert expansion.official_home(r)["status"] == "discovered"
    assert not expansion.related("https://test.example.edu.evil.com","https://test.example.edu")

def test_structured_relevant_only():
    soup = BeautifulSoup('<script type="application/ld+json">{"@graph":[{"@type":"JobPosting","title":"Research assistant in computational journalism","url":"https://test.example.edu/jobs/one","employmentType":"PART_TIME","description":"16 hours per week"},{"@type":"JobPosting","title":"Clinical nurse","url":"https://test.example.edu/jobs/two"}]}</script>',"html.parser")
    rows = expansion.parse_structured(soup,"https://test.example.edu/jobs","https://test.example.edu","GB","Test University")
    assert len(rows) == 1 and rows[0]["job_types"] == "Part-time"
    assert rows[0]["title"].startswith("Research assistant")

def test_career_link_discovery():
    soup = BeautifulSoup('<a href="/vacancies">Current vacancies</a><a href="https://external.example.com/jobs">Jobs</a><a href="/students">Student careers</a>',"html.parser")
    assert expansion.career_links(soup,"https://test.example.edu/","https://test.example.edu/") == ["https://test.example.edu/vacancies"]


def test_discovery_budget_is_large_but_bounded():
    assert expansion.TARGET >= 1000
    assert expansion.PAGE_BUDGET >= 50
    assert 100 <= expansion.PROBE_BUDGET <= 200
    assert 1 <= expansion.PROBE_WORKERS <= 12

def test_generic_doctoral_title_is_discovered_for_further_screening():
    soup = BeautifulSoup('<script type="application/ld+json">{"@type":"JobPosting","title":"Doctoral researcher","url":"https://test.example.edu/jobs/doctoral","description":"Computational journalism"}</script>',"html.parser")
    assert len(expansion.parse_structured(soup,"https://test.example.edu/jobs","https://test.example.edu","GB","Test University")) == 1
