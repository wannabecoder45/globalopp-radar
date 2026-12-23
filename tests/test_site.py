"""End-to-end browser tests. The site is built with data from the real pipeline (run against
simulated sources), served locally, and driven with Playwright."""
import csv
import functools
import http.server
import io
import os
import re
import shutil
import threading
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")
CHROME = os.environ.get("GOR_CHROMIUM_PATH")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    import build_site
    public = build_site.build(tmp_path_factory.mktemp("site"))
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(public))
    handler.log_message = lambda *a: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/"
    httpd.shutdown()


def launch(p, **ctx):
    kw = {"executable_path": CHROME} if CHROME else {}
    b = p.chromium.launch(**kw)
    c = b.new_context(accept_downloads=True, **ctx)
    c.route("https://fonts.googleapis.com/**", lambda r: r.fulfill(body="", content_type="text/css"))
    c.route("https://fonts.gstatic.com/**", lambda r: r.fulfill(body=""))
    return b, c


@pytest.fixture
def page(site):
    with pw.sync_playwright() as p:
        try:
            b, c = launch(p, viewport={"width": 1360, "height": 900})
        except Exception as e:  # no browser installed
            pytest.skip(f"browser unavailable: {e}")
        pg = c.new_page()
        pg.errors = []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.on("console", lambda m: pg.errors.append(m.text) if m.type == "error" else None)
        pg.add_init_script("if (!sessionStorage.getItem('seeded')) { localStorage.setItem('gor.filters', JSON.stringify({intl: false})); sessionStorage.setItem('seeded', '1'); }")
        pg.goto(site)
        pg.wait_for_selector(".row")
        yield pg
        assert pg.errors == [], pg.errors
        b.close()


rows = lambda pg: pg.locator(".row")
row = lambda pg, title: pg.locator(".row").filter(has=pg.locator("h3", has_text=re.compile(f"^{re.escape(title)}$")))
texts = lambda pg: [r.text_content() for r in rows(pg).all()]
N = 42      # listings the pipeline keeps from the simulated sources (two Court Reporter adverts become one row)


def test_feed_and_live_indicator(page):
    assert rows(page).count() == N
    assert "Updated" in page.inner_text("#liveText") and f"{N} live" in page.inner_text("#liveText")
    pills = page.inner_text("#pills")
    assert "Jobs" in pills and "Internships" in pills and "PhDs" in pills
    assert "sources working" in page.inner_text("#footStats")


def test_category_pills_and_facets(page):
    page.click('[data-cat="internship"]')
    assert rows(page).count() == 9 and all(re.search("Intern|Apprentice", t) for t in rows(page).all_inner_texts())
    page.click('[data-cat="all"]')
    page.check('input[name="loc"][value="UK"]')
    assert rows(page).count() >= 2
    data = page.request.get(page.url.split("#")[0].split("?")[0] + "data/opportunities.json").json()
    country = {i["id"]: i["country"] for i in data["items"]}
    assert all(country[r.get_attribute("data-id")] == "GB" for r in rows(page).all())
    page.click('#who [data-who="confirmed"]')
    assert rows(page).count() > 0 and "Multiple signals" in page.inner_text("#who")
    page.click("#clearFilters")
    page.click('#who [data-who="all"]')
    assert rows(page).count() == N


def test_search_salary_and_posted(page):
    page.fill("#q", "stripe")
    page.wait_for_timeout(250)
    assert rows(page).count() == 5 and all("Stripe" in r for r in rows(page).all_inner_texts())   # the 60-day-old one is still on Stripe's board
    page.fill("#q", "")
    page.wait_for_timeout(250)
    page.check("#fSalary")
    assert all(any(c in r for c in "$£€") for r in rows(page).all_inner_texts())
    page.uncheck("#fSalary")
    page.check('input[name="posted"][value="1h"]')
    titles = rows(page).all_inner_texts()
    assert any("Data Journalist" in t for t in titles) and not any("Backend Engineer" in t for t in titles)


def test_keyboard_navigation_and_save(page):
    page.keyboard.press("j")
    assert page.locator(".row.sel").count() == 1
    first = page.locator(".row.sel").get_attribute("data-id")
    page.keyboard.press("j")
    page.keyboard.press("k")
    assert page.locator(".row.sel").get_attribute("data-id") == first
    page.keyboard.press("s")
    assert page.inner_text("#trackCount") == "1"
    page.keyboard.press("Enter")
    assert page.locator("#drawer").is_visible()
    page.keyboard.press("Escape")
    assert page.locator("#drawer").is_hidden()


def test_drawer_playbook(page):
    row(page, "Data Journalist").click()
    d = page.locator("#drawer")
    assert "On the UK licensed sponsor register" in d.inner_text()
    page.wait_for_function("!document.querySelector('#dDesc').textContent.includes('Loading')")
    assert "Python" in page.inner_text("#dDesc")
    hrefs = [a.get_attribute("href") for a in d.locator(".finder a").all()]
    assert any("linkedin.com" in h and "Financial%20Times" in h for h in hrefs)
    assert "firstname.lastname@ft.com" in d.inner_text()
    body = page.inner_text("#dSubj") + "\n" + page.inner_text("#dTplBody")
    assert "Data Journalist" in body and "Financial Times" in body
    assert page.get_attribute("#dMail", "href").startswith("mailto:?subject=")
    page.select_option("#dStage", "Applied")
    page.keyboard.press("Escape")
    page.goto(page.url.split("#")[0] + "#tracker")
    page.wait_for_selector('.col[data-stage="Applied"] .tcard')
    assert page.locator('.col[data-stage="Applied"] .tcard').count() == 1


def test_phd_finder_and_highlights(page):
    page.locator(".row", has_text="Misinformation").click()
    d = page.locator("#drawer")
    assert any("scholar.google.com" in (a.get_attribute("href") or "") for a in d.locator(".finder a").all())
    page.wait_for_function("!document.querySelector('#dDesc').textContent.includes('Loading')")
    assert page.locator("#dDesc mark").count() >= 1


def test_tracker_csv_export(page):
    for t in ("Backend Engineer", "Research Engineer"):
        row(page, t).locator(".save").click()
    page.click('.tabs a[data-view="tracker"]')
    page.select_option('.tcard:has-text("Backend Engineer") select', "Outreached")
    page.fill('.tcard:has-text("Backend Engineer") textarea', "Emailed the platform lead")
    with page.expect_download() as dl:
        page.click("#exportCsv")
    text = Path(dl.value.path()).read_text(encoding="utf-8-sig")
    data = list(csv.reader(io.StringIO(text)))
    assert data[0][:3] == ["Stage", "Title", "Organization"]
    line = [r for r in data if r[1] == "Backend Engineer"][0]
    assert line[0] == "Outreached" and "platform lead" in line[10]


def test_command_palette(page):
    page.keyboard.press("Control+k")
    assert page.locator("#palette").is_visible()
    page.fill("#palInput", "policy analyst")
    page.keyboard.press("Enter")
    assert "Policy Analyst" in page.inner_text("#dTitle")
    page.keyboard.press("Escape")
    page.keyboard.press("Control+k")
    page.fill("#palInput", "show phds")
    page.keyboard.press("Enter")
    assert all("PhD" in r for r in rows(page).all_inner_texts())


def test_who_to_approach(page):
    page.click('.tabs a[data-view="approach"]')
    page.wait_for_selector("#fieldNav button")              # the view renders on the hashchange event, after the click returns
    assert page.locator("#fieldNav button").count() == 7
    page.fill("#meName", "Sayan Ghosh")
    page.click('#fieldNav [data-field="Academia & PhDs"]')
    page.fill('[data-var="Role"]', "PhD in Computational Journalism")
    page.fill('[data-var="Organization"]', "Cardiff University")
    t = page.inner_text("#tpls")
    assert "PhD in Computational Journalism" in t and "Cardiff University" in t and "Sayan Ghosh" in t
    assert "Principal Investigator" in page.inner_text("#fieldBody")


def test_theme_persists(page):
    page.click("#themeBtn")
    theme = page.evaluate("document.documentElement.dataset.theme")
    page.reload()
    page.wait_for_selector(".row")
    assert page.evaluate("document.documentElement.dataset.theme") == theme


def test_phone_layout(site):
    with pw.sync_playwright() as p:
        try:
            b, c = launch(p, viewport={"width": 375, "height": 812})
        except Exception as e:
            pytest.skip(f"browser unavailable: {e}")
        pg = c.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(site)
        pg.wait_for_selector(".row")
        brand = pg.locator(".row.brand").first          # the header's logo rule used to hide everything but the title on these cards
        assert brand.locator(".org").is_visible() and brand.locator(".b.brand").is_visible() and brand.locator(".b.cat").is_visible()
        assert pg.locator("#focusTopics .fb.key").first.is_visible()
        for v in ("radar", "approach", "tracker"):
            pg.evaluate(f"location.hash='{v}'")
            pg.wait_for_timeout(150)
            assert pg.evaluate("document.documentElement.scrollWidth") <= 376, v
        pg.evaluate("location.hash='radar'")
        pg.click("#openFilters")
        assert pg.locator("#filters.open").is_visible()
        pg.click("#applyFilters")
        assert not pg.locator("#filters.open").count()
        assert errors == []
        b.close()


def test_best_match_sort_and_strong_filter(page):
    assert page.input_value("#sort") == "best"
    ranks = [int(r) for r in rows(page).evaluate_all("els => els.map((e) => e.dataset.rank)")]
    assert len(ranks) == N and ranks == sorted(ranks, reverse=True)
    order = rows(page).locator("h3").all_inner_texts()
    # UK roles in data journalism, OSINT and data analysis lead; roles abroad that say nothing about sponsorship sink
    assert all(rows(page).nth(i).locator(".topic-tag").count() for i in range(6))
    assert order.index("Graduate Data Journalist") < order.index("Investigative Reporter (English)") < order.index("Policy Analyst, Elections")
    assert order.index("Graduate Data Analyst") < order.index("Data Analyst, Payments Insights") < order.index("Senior UX Designer")
    page.check("#fStrong")
    strong = [int(x.split()[-1]) for x in page.locator(".row .fitn").all_text_contents()]
    assert strong and all(f >= 60 for f in strong) and len(strong) < N
    page.uncheck("#fStrong")
    assert rows(page).count() == N


def test_visa_pay_filter_and_drawer(page):
    page.check('input[name="visa"][value="below"]')
    below = texts(page)
    assert below and all("Below visa pay" in t for t in below)
    page.click("#clearFilters")
    row(page, "Graduate Data Journalist").click()
    d = page.locator("#drawer").text_content()
    assert "Visa pay check: UK Skilled Worker visa" in d and page.locator("#drawer .why.likely").count() >= 1
    assert "new-entrant rate (£33,400)" in d and "£41,700" in d
    assert "Match for you" in d and "data journalist" in d
    page.keyboard.press("Escape")
    row(page, "Payments Data Scientist").click()
    d = page.locator("#drawer").text_content()
    assert "Dutch highly skilled migrant scheme" in d and "On the Dutch IND recognised sponsor register" in d


def test_source_health_dialog(page):
    page.click("#footStats")
    dlg = page.locator("#health")
    assert dlg.is_visible()
    t = dlg.text_content()
    assert "Ghost Co" in t and "Failed" in t and "Dutch IND recognised sponsor register" in t and "Arbeitnow" in t
    assert "failed" in dlg.locator(".hrow").first.get_attribute("class")          # problems listed first
    page.keyboard.press("Escape")
    assert not dlg.is_visible()


def test_rss_feeds_served(page, site):
    for sel in ("#rssAll", "#rssBest"):
        r = page.request.get(site + page.get_attribute(sel, "href"))
        assert r.ok and "<rss" in r.text()


def test_honest_labels(page):
    assert "Sponsored job" not in page.locator("#list").text_content()
    assert "Jobs" in page.inner_text("#pills") and "Sponsored" not in page.inner_text("#pills")
    row(page, "Snr Journalist Team Manager, BBC Verify").click()
    d = page.locator("#drawer").text_content()
    # the only check is the sponsor register: the label says so instead of implying the advert offers sponsorship
    assert "Licensed sponsor · ask about this role" in d and "On the UK licensed sponsor register" in d
    assert "Advert offers sponsorship" not in d
    page.keyboard.press("Escape")
    row(page, "Software Engineer, Payments").click()
    assert "Advert offers sponsorship" in page.locator("#drawer").text_content()
    page.keyboard.press("Escape")
    row(page, "Staff Engineer, Old Posting").click()
    assert "Employer has sponsored before" in page.locator("#drawer").text_content()


def test_restore_saved_listing_id(page, site):
    target = row(page, "Data Journalist")
    previous_id = target.get_attribute("data-id")
    page.evaluate("""() => {
      const id = "a".repeat(64);
      localStorage.setItem("gor.tracker", JSON.stringify({[id]: {
        stage: "Applied", notes: "Existing application note",
        snap: {url: "https://job-boards.eu.greenhouse.io/financialtimes33/jobs/77?utm_source=radar"}
      }}));
    }""")
    page.goto(site)
    page.wait_for_selector(".row")
    assert row(page, "Data Journalist").locator(".save").get_attribute("aria-pressed") == "true"
    assert page.evaluate("(id) => JSON.parse(localStorage.getItem('gor.tracker'))[id].notes", previous_id) == "Existing application note"


def test_who_can_apply(page):
    assert rows(page).count() == N and page.get_attribute('#who [data-who="all"]', "aria-checked") == "true"
    page.click('#who [data-who="intl"]')
    shown = texts(page)
    assert 0 < len(shown) < N and all("Sponsorship not stated" not in t or "Intern" in t or "Apprentice" in t for t in shown)
    assert "Show everything" in page.inner_text("#whoHint")
    page.click("#clearFilters")
    assert page.get_attribute('#who [data-who="intl"]', "aria-checked") == "true"      # "Clear all" keeps the mode
    page.click('#whoHint [data-who="all"]')
    assert rows(page).count() == N


def test_chips_and_bookmarkable_url(page, site):
    page.check('input[name="loc"][value="UK"]')
    page.click('[data-cat="job"]')
    assert "loc=UK" in page.url and "cat=job" in page.url
    chips = page.locator("#chips .chip")
    assert chips.count() == 2 and "UK" in page.inner_text("#chips")
    page.locator("#chips .chip", has_text="UK").click()
    assert "loc=UK" not in page.url and not page.is_checked('input[name="loc"][value="UK"]')
    page.goto(site + "?cat=internship&who=all")
    page.wait_for_selector(".row")
    assert all(re.search("Intern|Apprentice", t) for t in rows(page).all_inner_texts()) and page.get_attribute('[data-cat="internship"]', "aria-selected") == "true"


def test_empty_state_offers_ways_out(page):
    page.fill("#q", "court")
    page.wait_for_timeout(250)
    page.check('input[name="loc"][value="Netherlands"]') if page.locator('input[name="loc"][value="Netherlands"]').count() else page.click('[data-cat="phd"]')
    assert rows(page).count() == 0 and "Nothing matches" in page.inner_text("#list")
    page.locator("#list .fixes button").first.click()
    assert rows(page).count() >= 1


def test_remote_internships_and_work_hours(page):
    page.click('[data-cat="remote-intern"]')
    assert texts(page) and all("Intern" in t for t in texts(page))
    assert "≤20h stated" in row(page, "Remote Research Intern").inner_text()
    assert "wfh=1" in page.url
    page.click('[data-cat="internship"]')
    assert not page.locator('#chips .chip', has_text="Remote").count() and "wfh" not in page.url
    r = row(page, "Editorial Intern")
    assert "Full-time" in r.inner_text() and "Existing work rights required" in r.inner_text()
    page.check('input[name="hours"][value="fits"]')
    assert texts(page) and all("≤20h stated" in t or "Check weekly hours" in t for t in texts(page))
    page.click("#clearFilters")
    # Part-time internships: UK internships whose hours fit the Student visa's 20 a week (or are part-time, hours to confirm)
    page.click('[data-cat="pt-intern"]')
    assert "pt=1" in page.url and page.get_attribute('[data-cat="pt-intern"]', "aria-selected") == "true"
    assert page.get_attribute('[data-cat="part-time"]', "aria-selected") != "true"
    assert texts(page) and all("Intern" in t and ("≤20h stated" in t or "Check weekly hours" in t or "Ask about hours" in t) for t in texts(page))
    assert row(page, "Editorial Intern").count() == 0                     # full-time
    page.click('[data-cat="all"]')
    row(page, "Editorial Intern").click()
    d = page.locator("#drawer").text_content()
    assert "over the 20-hour term-time limit" in d and "existing work authorisation" in d


def test_subject_and_eligibility_filters_and_shareable_urls(page):
    page.click('[data-topic="osint"]')
    assert row(page, "Snr Journalist Team Manager, BBC Verify").count() == 1
    assert row(page, "Data Journalist").count() == 0
    assert "topic=osint" in page.url
    page.click('[data-topic="data-journalism"]')
    assert "Licensed sponsor" in row(page, "Data Journalist").inner_text()
    page.click('[data-topic="any"]')
    page.select_option("#evidence", "offered")
    assert "evidence=offered" in page.url
    page.reload()
    page.wait_for_selector(".row")
    assert row(page, "Data Journalist").count() == 0
    assert all("Advert offers sponsorship" in t for t in texts(page))
    row(page, "Software Engineer, Payments").click()
    assert "We offer visa sponsorship and relocation assistance for this role." in page.locator("#drawer").inner_text()
    page.click("#drawer [data-close]")
    page.select_option("#evidence", "uk-hours")
    assert "≤20h stated" in row(page, "Remote Research Intern").inner_text()
    assert all("≤20h stated" in t for t in texts(page))
    page.click("#clearFilters")
    assert rows(page).count() == N


def test_fellowships_tab_and_collapsed_places(page):
    page.click('[data-cat="fellowship"]')
    t = page.inner_text("#list")
    assert "Example Fellowship" in t and "Pay or costs covered" in t
    page.click('[data-cat="all"]')
    r = row(page, "Court Reporter")
    assert r.count() == 1 and "+1 more place" in r.inner_text()
    r.click()
    assert "Posted in 2 places" in page.locator("#drawer").text_content()


def test_coming_up_tab(page):
    page.click('.tabs a[data-view="upcoming"]')
    page.wait_for_selector("#upcoming .uplist")
    t = page.locator("#upcoming").text_content()
    assert "Visa rules to watch" in t and "Skilled Worker visa" in t and "Updated salary thresholds." in t
    assert "Fellowships" in t and "Example Fellowship" in t and "Open now" in t and "fellowship is open now" in t


def test_visa_sponsorship_and_part_time_tabs(page):
    # the two tabs a Student visa holder needs most: employers that can sponsor, and work within 20 hours a week
    page.click('[data-cat="sponsored"]')
    page.wait_for_timeout(150)
    assert page.get_attribute('[data-cat="sponsored"]', "aria-selected") == "true"
    shown = rows(page).all_inner_texts()
    assert shown and not any("Check description" in t for t in shown)
    assert "Sponsorship leads" in page.inner_text("#chips")
    page.click('[data-cat="part-time"]')
    page.wait_for_timeout(150)
    assert page.get_attribute('[data-cat="part-time"]', "aria-selected") == "true"
    assert page.get_attribute('[data-cat="sponsored"]', "aria-selected") == "false"
    page.click('[data-cat="all"]')
    page.wait_for_timeout(150)
    assert page.get_attribute('[data-cat="all"]', "aria-selected") == "true" and "Sponsorship leads" not in page.inner_text("#chips")
    assert not page.errors


def test_location_filter_lists_only_places_with_listings(page):
    labels = page.locator("#fLoc label.opt")
    assert labels.count() >= 2
    for i in range(labels.count()):
        txt = labels.nth(i).inner_text()
        assert not txt.strip().endswith("0") or txt.strip().endswith(("10", "20", "30", "40", "50", "60", "70", "80", "90", "00")), txt
    assert page.locator("#fLoc label.opt.zero").count() == 0
    assert "UK" in labels.first.inner_text()



def test_big_brands_tab_and_highlight(page):
    data = page.request.get(page.url.split("#")[0].split("?")[0] + "data/opportunities.json").json()
    brands = [i for i in data["items"] if i.get("brand")]
    assert brands, "the fixtures should include at least one big name"
    page.click('[data-cat="brands"]')
    assert rows(page).count() == len(brands)
    assert page.locator(".row.brand").count() == len(brands) and "Big name" in page.inner_text(".row.brand >> nth=0")
    page.click('[data-cat="all"]')
    assert rows(page).count() == N


def test_focus_bar_for_data_journalism_osint_and_data_analyst(page):
    bar = page.inner_text("#focusTopics")
    for label in ("All subjects", "Data journalism", "OSINT & investigations", "Data analyst"):
        assert label in bar
    assert page.locator("#focusTopics .fb.key").count() == 3 and "in the UK" in bar
    page.click('[data-topic="data-analyst"]')
    assert "topic=data-analyst" in page.url
    assert rows(page).locator("h3").all_inner_texts() == ["Graduate Data Analyst", "Data Analyst, Payments Insights"]   # the UK role first
    assert all("Data analyst" in t for t in texts(page))
    page.click('[data-topic="osint"]')
    assert row(page, "Snr Journalist Team Manager, BBC Verify").count() == 1 and "OSINT & investigations" in texts(page)[0]
    page.click('[data-topic="any"]')
    assert rows(page).count() == N


def test_priority_searches_clear_stale_filters_and_keep_their_counts(page, site):
    page.fill("#q", "stripe")
    page.wait_for_timeout(250)
    page.goto(site + "?track=remote-pt#radar")
    page.wait_for_selector(".row")
    assert page.input_value("#q") == ""
    assert row(page, "Remote Research Intern").count() == 1
    assert row(page, "Editorial Intern").count() == 0
    assert page.locator('[data-track="remote-pt"]').get_attribute("aria-pressed") == "true"
    for key in ["funded", "summer", "graduate", "remote-pt"]:
        button = page.locator(f'[data-track="{key}"]')
        expected = int(button.locator("b").inner_text())
        button.click()
        assert rows(page).count() == expected and "track=" + key in page.url
    page.click('[data-cat="internship"]')
    assert "track=" not in page.url and rows(page).count() == 9
    page.click('[data-track="funded"]')
    assert row(page, "PhD Studentship: Misinformation & AI in news").count() == 1
    page.reload()
    page.wait_for_selector(".row")
    assert all("Funding stated" in text for text in texts(page))
