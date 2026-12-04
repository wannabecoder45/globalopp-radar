# GlobalOpp Radar

[Open the international radar](https://wannabecoder45.github.io/globalopp-radar/?who=intl#radar). The feed is built for data and computational journalism, OSINT and digital investigations, funded PhDs in the specified subjects, and paid fellowships or grants. It covers the UK, continental Europe, the United States and global or remote opportunities.

## What appears on the radar

- Jobs and internships need explicit visa sponsorship in the advert. The UK and Dutch sponsor registers can add context to a listing that already qualifies.
- PhDs need a matching subject and salaried doctoral employment or full tuition plus living costs for international students. The filter checks UK studentships for international tuition coverage.
- Fellowships and grants need both a funding commitment and eligibility for international applicants. Project-based grants can still require collaborators in specific countries.
- The pipeline drops closed adverts, citizenship-only and existing-work-authorisation requirements that rule out sponsorship, unpaid work, volunteer roles, PR, marketing, SEO, social media management and generic roles outside the four subjects.

The four subject tabs, paid-work and funding evidence, source health, RSS feeds, filters, saved-role tracker and CSV, outreach playbooks and Coming up view use the same published feed. Listings with no fixed closing date in the advert use `Rolling` in the JSON. A blank posted date means the source did not provide one. The drawer shows the wording the radar used to make the eligibility decision.

## Sources and refreshes

The public catalogue is `pipeline/sources.json`. Each API or feed format has an adapter in `pipeline/scrapers/`. Sources include public Greenhouse, Lever, Ashby, Workable, Recruitee and Workday boards, newsrooms' vacancy feeds, AcademicTransfer topic searches, Nordic and Swiss university boards and feeds, and grant calls on funders' own sites.

GitHub Actions has fixed triggers at **06:00 and 18:00 UTC**. The existing **Hourly timer** still dispatches refreshes between them. Set GitHub Pages to publish from **GitHub Actions**. The `Hourly sync` workflow can also be run manually. It updates `public/data` and deploys `public` to Pages.

The runner fetches sources concurrently and spaces requests to the same host. It retries temporary network errors and reports failures and missing API keys in **Source health**. Source results from a failed or deferred refresh can be reused for up to 36 hours. The pipeline checks those listings against the current rules and their deadlines again. A successful source refresh takes precedence over its previous snapshot.

### Optional API keys

No keys are required for the public boards, feeds and university sources. For optional searches, add the relevant secret under **Settings → Secrets and variables → Actions**.

| Secret | Coverage |
| --- | --- |
| `REED_API_KEY` | Targeted UK job and internship searches. [Reed developer access](https://www.reed.co.uk/developers/jobseeker) |
| `JOOBLE_API_KEY` | Jooble's UK job search. [Jooble API access](https://uk.jooble.org/api/about) |
| `RAPIDAPI_KEY` | JSearch for Google Jobs results. [JSearch](https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch) |
| `SERPAPI_KEY` | Three daily Google Jobs searches. [SerpApi Google Jobs](https://serpapi.com/google-jobs-api) |

## Files and local checks

- `pipeline/radar_rules.py` contains the publication requirements, subject phrases and scoring.
- `pipeline/sources.json` contains endpoints, search terms and fetch intervals. Set `enabled: false` to pause a source.
- `pipeline/profile.json` supplies the work-hours and employer display settings.
- `public/data/opportunities.json` is served at `data/opportunities.json`. Each entry in `items` follows the public schema and uses a SHA-256 ID. The accompanying `metadata` map holds fields used by the existing site.
- `public/data/details/` contains advert excerpts, and `public/data/stats.json` contains the source health and filtering counts.

To run the pipeline locally, use a separate output directory if you want to keep the checked-in feed for comparison.

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
GOR_ROOT=/tmp/globalopp-check python pipeline/fetch_opportunities.py
python -m playwright install chromium
python -m pytest -q
```

For a browser preview running on fixture data, use `python tests/build_site.py /tmp/globalopp-test` and `python -m http.server -d /tmp/globalopp-test/public`.
