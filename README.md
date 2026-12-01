# GlobalOpp Radar

Visa-sponsored jobs, internships and fully funded PhDs from employer job boards, job-search APIs and university feeds, refreshed every hour. Every UK and Dutch listing is checked against the government sponsor registers and against the visa salary thresholds, every listing is scored against your own profile, and each one comes with a "Who to Approach" playbook. It costs nothing to run: a static site plus a scheduled GitHub Actions job. Three optional free keys (Reed, Jooble and JSearch) widen coverage.

## Deploy in about five minutes (GitHub Pages)

1. **Create the repository.** On GitHub choose **New repository**, name it `globalopp-radar`, make it **Public**, and upload the contents of this folder (keep the hidden `.github` folder). Public matters: GitHub Pages and Actions minutes are free for public repositories.
2. **Turn on Pages.** Settings → Pages → *Build and deployment* → Source: **GitHub Actions**.
3. **Let the workflow commit data.** Settings → Actions → General → *Workflow permissions* → **Read and write permissions** → Save.
4. **Run it once.** Actions → **Hourly sync** → **Run workflow**. The first run takes 3–6 minutes.
5. **Open your site** at `https://<your-username>.github.io/globalopp-radar/`. From now on it updates itself every hour.

### Optional: add free API keys

Three free job-search APIs widen coverage well beyond employer boards. Each one is skipped, without breaking anything, until its key is added, and shows as "Needs a free key" in the site's source health panel. Add each key in GitHub under Settings → Secrets and variables → Actions → **New repository secret**, then run the workflow once by hand. Keys never appear in the code, the data or the site.

| Secret name | Where to get it | What it adds |
|---|---|---|
| `REED_API_KEY` | Register at [reed.co.uk/developers/jobseeker](https://www.reed.co.uk/developers/jobseeker) with your name and email; the key arrives by email. | One of the UK's largest job boards, searched every six hours. |
| `JOOBLE_API_KEY` | Fill in the form at [uk.jooble.org/api/about](https://uk.jooble.org/api/about) (name, position, email, website, phone); Jooble reviews it and emails a key. | An aggregator of listings from thousands of sites, searched once a day because its limits aren't published. A Netherlands search is included but switched off until you confirm the key works on nl.jooble.org. |
| `RAPIDAPI_KEY` | Create a free RapidAPI account, open the JSearch API and subscribe to its free (Basic) plan, then copy your key. | Google for Jobs results, which include LinkedIn, Indeed and company career pages. The free plan allows about 200 requests a month, so five targeted searches run once a day. |

Also built in: Arbeitnow's free UK and European feeds of visa-sponsored roles, which need no key.

**Not included, and why.** Adzuna is built in but switched off: as of December 2026 new accounts get 25 test calls and full access needs a paid plan. Careerjet's free API requires a fixed, declared IP address, which GitHub's runners don't have. The government's Find a Job service has an official API, but DWP took it offline after a cyber incident in late 2026; it can be added when it returns.

### Cloudflare Pages instead

Cloudflare's free plan allows 500 builds a month, and an hourly data commit would use about 720. So keep the data on GitHub and let Cloudflare rebuild only when the site's code changes:

1. In Cloudflare: Workers & Pages → Create → Pages → Connect to Git → pick the repo. Build command: *(none)*. Build output directory: `public`.
2. Settings → Build → **Build watch paths**: include `*`, exclude `public/data/*`.
3. In `public/config.js` set `dataBase` to `https://raw.githubusercontent.com/<you>/globalopp-radar/main/public/data/`.
4. In GitHub: Settings → Secrets and variables → Actions → **Variables** → add `DEPLOY_TO_GITHUB_PAGES` = `false`.

## How it works

```
pipeline/
  fetch_opportunities.py   hourly engine: fetch → normalise → classify → check pay → score → de-duplicate → prune → write
  classifier.py            deterministic sponsorship / funding / category / field rules
  scoring.py               pay parsing, the visa salary check, and the personal match score
  geo.py                   location text → country, region, remote
  sources.json             sources (50 employer boards, 8 job APIs, 7 feeds, 8 listing pages) and settings, including visa thresholds
  profile.json             who "Best match" is for: interests, roles, subjects, skills, things to avoid
  outreach_directory.json  "Who to Approach" playbooks for seven fields
public/                    the static site (no build step)
  index.html  config.js  _headers
  assets/styles.css
  assets/js/  main.js radar.js filters.js drawer.js approach.js tracker.js palette.js store.js util.js
  data/       opportunities.json  stats.json  outreach_directory.json  details/<source>.json
              feed.xml  feed-best-matches.xml   (RSS)
tests/                     pytest (pipeline) + Playwright (site), run on every push and daily
.github/workflows/         hourly-sync.yml (data + deploy), tests.yml
```

**Sources.** Employer boards through their public APIs: Greenhouse (`boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true`), Lever (`api.lever.co/v0/postings/{slug}?mode=json`) and Ashby (`api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true`). Job-search APIs: Arbeitnow for [Europe](https://www.arbeitnow.com/) and [the UK](https://www.arbeitnow.co.uk/) (free, no key, only roles the employer marks as visa-sponsored), Reed (UK), Jooble (UK, optionally the Netherlands) and JSearch (Google for Jobs), each with a free key. Adzuna is built in but switched off because it now needs a paid plan. University RSS feeds, the DAAD PhD feed, and listing pages on jobs.ac.uk, EURAXESS and AcademicTransfer. Pages are read politely: one request at a time per host, robots.txt respected, backoff on errors.

**Sponsor registers.** UK listings are checked against the Home Office register of licensed sponsors (Skilled Worker route). Dutch listings are checked against the IND public register of recognised sponsors for work and highly skilled migrants. Both are downloaded once a day and cached.

**Badges.**
- *Verified*: the advert states sponsorship (visa sponsorship, Skilled Worker, H-1B, EU Blue Card, relocation, work permit), or the job board marks the role as visa-sponsored; for PhDs, the advert states funding (fully funded, stipend, tuition waiver, salary scale, Marie Skłodowska-Curie).
- *Likely*: the employer is on the UK or Dutch sponsor register, has a record of sponsoring visas (`sponsor_history` in `sources.json`), or is a university; for PhDs, a funder or studentship is named, or the country pays PhD candidates a salary.
- *Check Description*: no signal either way.

Adverts that rule sponsorship out ("no visa sponsorship", "must have existing right to work", "citizenship required") are removed, as are self-funded and home-students-only PhDs. Every badge shows the sentences that triggered it.

**Visa pay check.** For UK and Dutch jobs, the advertised pay is compared with the salary rules in `settings.visa_rules`:

| | Main threshold | Lower rates |
|---|---|---|
| UK Skilled Worker | £41,700 a year | £33,400 new-entrant rate (switching from a Student or Graduate visa, or under 26; other conditions apply) |
| Dutch highly skilled migrant | €5,942 a month (30 and over) | €4,357 (under 30), €3,122 (recent graduates) |

Each job gets one of: *meets main threshold*, *meets a lower rate*, *depends on offer* (the range straddles the lowest rate), *below threshold*, or *pay not stated*, and you can filter on it. Pay that a job site estimated rather than the employer stated is ignored. The UK also applies a "going rate" for each occupation, which can be higher than £41,700, so treat a pass here as a good sign rather than a guarantee. Thresholds usually change in spring: update the numbers in `sources.json` when they do.

**Best match.** Every listing gets a score from 0 to 100 against `pipeline/profile.json`. Terms in the title count double, terms in the `avoid` list pull the score down, and preferred countries and categories add a little. A score of 60 or more counts as a strong match, and that needs something relevant in the title itself, so generic overlaps in a long description can't produce one. Edit the profile, commit, and the next run re-scores every listing, including ones carried over from earlier runs.

**Alerts.** Subscribe to `data/feed.xml` (all new listings) or `data/feed-best-matches.xml` (new strong matches) in any RSS reader, or point an RSS-to-email service at the second one for daily alerts.

**Housekeeping.** Listings are de-duplicated by canonical URL and by title + organisation + location, so the same advert found on an employer board and on Reed, Jooble or JSearch appears once. Jobs that disappear from an employer's board or from an API search are removed at the next run. Listings older than 30 days, or past their deadline, are pruned. If a source fails, its previous listings are kept and the failure appears in the source health panel (click the sources line in the site footer).

## Customising

- **Add an employer.** Find the board slug in their careers URL (`job-boards.greenhouse.io/<slug>`, `jobs.lever.co/<slug>`, `jobs.ashbyhq.com/<slug>`) and add a line to `ats` in `pipeline/sources.json`. Set `sponsor_history` to `true` only if they have a public record of sponsoring visas.
- **Change the API searches.** Edit `terms` (Reed, Jooble) or `queries` (JSearch) under `apis`. Each one is an API call per run, so keep JSearch's free quota in mind.
- **Add a feed or page.** Add to `feeds` (any RSS/Atom URL) or `pages` (a listing page plus a `link_regex` that matches its job links).
- **Change who it's for.** Edit `pipeline/profile.json`.
- **Check source health.** Click the sources line in the site footer, or read `public/data/stats.json`. A slug that has changed shows as `HTTP 404`: fix or remove it.

Run locally: `pip install -r requirements.txt && python pipeline/fetch_opportunities.py` (add `GOR_RUN_ALL=1` to include the sources that normally run every few hours), then serve `public/` with `python -m http.server -d public`. Tests: `pip install -r requirements-dev.txt && python -m playwright install chromium && pytest`.

## Limits worth knowing

- Badges and pay checks are signals, not guarantees. Confirm sponsorship and salary with the employer before relying on them.
- Some well-known employers (Bloomberg, Reuters, most banks) use job systems with no public API, so they can't be included this way. Reed, Jooble and JSearch can pick up some of their UK adverts.
- GitHub can start scheduled runs late at busy times, and pauses scheduled workflows in repositories with no activity for 60 days. If the "Updated" indicator turns amber, open the Actions tab and re-enable or run the workflow.
- The tracker and your outreach details live in your browser's local storage. Use **Export CSV** to keep a copy.
