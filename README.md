# GlobalOpp Radar

A radar for data journalism, digital investigations, internships, funded PhDs and reporting grants. GitHub Actions refreshes the listings every hour. The radar scores roles against the profile and shows the advert wording behind its eligibility labels. Subject and eligibility filters make it possible to narrow the broader feed or share a bookmark.

## Priority searches

The searches above the category tabs have shareable URLs. A shared search restores its own filters, even in a browser with a different saved search. Select an active search again to return to the wider feed.

- [Fits me now](https://wannabecoder45.github.io/globalopp-radar/?track=now#radar): UK or worldwide remote work that could fit a Student visa's 20 hours a week, plus short work experience. Year-long placements and summer schemes are left out.
- [Sponsored UK jobs](https://wannabecoder45.github.io/globalopp-radar/?track=sponsored-uk#radar): the advert offers sponsorship, or the employer holds a sponsor licence and the pay reaches a visa rate.
- [Remote part-time internships](https://wannabecoder45.github.io/globalopp-radar/?track=remote-pt#radar) includes UK or worldwide remote placements with a possible part-time schedule. Check ad wording, location and pay. Use **UK roles stating 20h or less** for explicit hours. The feed excludes declared freelance or unpaid work from this search.
- [Summer internships](https://wannabecoder45.github.io/globalopp-radar/?track=summer#radar) uses summer wording from the vacancy. Check weekly hours and course dates even for remote summer roles.
- [Graduate schemes](https://wannabecoder45.github.io/globalopp-radar/?track=graduate#radar) looks for UK graduate programmes and graduate roles in relevant fields. The drawer flags degree and enrolment wording when available. Each employer decides whether an equivalent qualification is acceptable.
- [Funded PhDs](https://wannabecoder45.github.io/globalopp-radar/?track=funded#radar) looks for funding, stipend or employment wording. International fee cover and eligibility need a separate check. Some university departments shortlist before the final funding deadline.

## Employer coverage and scheduling

The directory in `pipeline/boards.csv` contains 12,094 additional public boards on Greenhouse, Lever, Ashby and Recruitee. Its employer names and slugs come from [Stapply](https://github.com/kalil0321/ats-scrapers/tree/3fd8d2dc2edf81255fd37c2cceac7d7899dbf8e6/ats-companies), intersected by platform and slug with [open-ats-feed](https://github.com/veresk06/open-ats-feed/blob/01b3908c8a8fe13bb4117cd2b2f7e2c7d489a108/actor/data/companies.json). See [the source licences](pipeline/boards.LICENSE). The snapshot excludes duplicates, existing boards, test names, selected off-topic employers and very large boards. Historical presence in two directories does not guarantee a response today.

The December 17 baseline was 405 explicit source entries and 74 established discovery boards before excluding disabled entries or duplicates. Health rows are a different measure. They include registers, hide some empty discovered boards and distinguish scheduled checks. Additional keyword searches within an existing API do not count as extra boards.

Each hourly update checks up to `settings.boards_per_run` additional boards, including on manual runs. At least half the slots go to never-checked or least recently checked boards. The rest favour employers with relevant openings and selected media, policy, research and UK employers. A first pass needs at least 51 successful runs at 240 boards per run. Board results in `public/data/board_state.json` persist across runs. Positive Unix timestamps denote responses and negative values record failed attempts. A successful read replaces the previous listings from that board. Missed checks and failures carry the last confirmed matches for at most ten days, subject to their deadline. The source panel reports configured boards, attempts, responses and pre-deduplication matches separately.

The core schedule also reads Remote Worker UK, Gradcracker, We Work Remotely, Jobspresso, Cambridge and Dutch university vacancy pages, and eight UK scholarship competitions. The pipeline reads contract patterns separately from remote location. Listing dates can differ from earlier department deadlines. Check the employer or funder before applying.

## Deploy on GitHub Pages

1. **Create the repository.** On GitHub choose **New repository**, name it `globalopp-radar`, make it **Public**, and upload the contents of this folder (keep the hidden `.github` folder). Public matters: GitHub Pages and Actions minutes are free for public repositories.
2. **Turn on Pages.** Settings → Pages → *Build and deployment* → Source: **GitHub Actions**.
3. **Let the workflow commit data.** Settings → Actions → General → *Workflow permissions* → **Read and write permissions** → Save.
4. **Run it once.** Actions → **Hourly sync** → **Run workflow**. The first run may take over 20 minutes when many sources are due.
5. **Open your site** at `https://<your-username>.github.io/globalopp-radar/`. From now on it updates itself every hour.

### Optional: add free API keys

Optional job-search APIs widen coverage well beyond employer boards. Each one is skipped, without breaking anything, until its key is added, and shows as "Needs a free key" in the site's source health panel. Add each key in GitHub under Settings → Secrets and variables → Actions → **New repository secret**, then run the workflow once by hand. Keys never appear in the code, the data or the site.

| Secret name | Where to get it | What it adds |
|---|---|---|
| `REED_API_KEY` | Register at [reed.co.uk/developers/jobseeker](https://www.reed.co.uk/developers/jobseeker) with your name and email; the key arrives by email. | One of the UK's largest job boards, searched every six hours. |
| `JOOBLE_API_KEY` | Fill in the form at [uk.jooble.org/api/about](https://uk.jooble.org/api/about) (name, position, email, website, phone); Jooble reviews it and emails a key. | An aggregator of listings from thousands of sites, searched once a day because its limits aren't published. A Netherlands search is included but switched off until you confirm the key works on nl.jooble.org. |
| `RAPIDAPI_KEY` | Create a free RapidAPI account, open the JSearch API and subscribe to its free (Basic) plan, then copy your key. | Google for Jobs results, which include LinkedIn, Indeed and company career pages. The free plan allows about 200 requests a month, so five targeted searches run once a day. |
| `FANTASTIC_JOBS_API_KEY` | Sign up at [fantastic.jobs/api](https://fantastic.jobs/api) and copy your API key. The free trial lasts 7 days (50 requests and 500 jobs a week); plans start at $95 a month. | Jobs read straight from employers' own career sites (Greenhouse, Workday, Lever and about 50 more), so every link is the employer's own advert. Five capped UK searches once a day: data journalism, OSINT and investigations, internships, part-time roles and data analyst. |
| `SERPAPI_KEY` | Copy your key from [SerpApi](https://serpapi.com/). | Four targeted Google Jobs searches a day within the free plan. |

Arbeitnow and Jobbnorge's public vacancy API need no key.

**Additional job boards.** JSearch can surface LinkedIn and Indeed listings indexed by Google for Jobs. Hold the Front Page and the FT's careers site decline automated requests. Adzuna is switched off because full access requires a paid plan. Careerjet's API requires a fixed IP address. The radar uses public listings directly where available.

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
  focus.py                 subject tags, advert-level sponsorship evidence and stated UK hours
  targeted_sources/        research API, careers, RSS and funding adapters
  sources.json             endpoint and schedule settings, including visa thresholds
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

**Sources.** Employer boards through their public APIs: Greenhouse (`boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true`), Lever (`api.lever.co/v0/postings/{slug}?mode=json`) and Ashby (`api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true`). Journalism employers and boards: Newsweek, DMG Media, Hearst, The Athletic, Business Insider, ProPublica, Semafor, Axios, Vox Media, Grist, the Financial Times and The Economist (public job-board APIs), Reach plc (SmartRecruiters), BBC Careers (RSS), Journo Resources (every listing on its UK journalism jobs and internships board, whatever site it links to) and W4MP (jobs in parliament, politics and policy). Job-search APIs: Arbeitnow for [Europe](https://www.arbeitnow.com/) and [the UK](https://www.arbeitnow.co.uk/) (free, no key, only roles the employer marks as visa-sponsored), Reed (UK), Jooble (UK, optionally the Netherlands) and JSearch (Google for Jobs), each with a free key. Adzuna is built in but switched off because it now needs a paid plan. Official APIs added in December 2026: Fantastic.jobs (employers' own career sites, with a weekly look back six months for data journalism, OSINT and internship roles), Workable's UK job search, NHS Jobs (XML search API), Amazon jobs, Google careers, TikTok careers (London), the UN Secretariat's careers API, Media Contacts (a media recruitment agency's WordPress job API), Times Higher Education unijobs (RSS) and employer boards for intelligence, investigations and data publishers (S-RM, Elliptic, TRM Labs, Kharon, ComplyAdvantage, Kpler, Windward, C4ADS, ION Analytics, Mintel, Oxford Economics, NatCen, Ember, Article 19, Quantexa and FactSet). University RSS feeds, the DAAD PhD feed, and listing pages on jobs.ac.uk, EURAXESS and AcademicTransfer. Pages are read politely: one request at a time per host, robots.txt respected, backoff on errors.

**Sponsor registers.** UK listings are checked against the Home Office register of licensed sponsors (Skilled Worker route). Dutch listings are checked against the IND public register of recognised sponsors for work and highly skilled migrants. Both are downloaded once a day and cached.

**Labels.** The *Advert offers sponsorship* filter requires a positive statement in the advert and shows the relevant wording in the details. Jobs from a licensed employer, a job-board sponsorship search or an employer with past sponsorship are labelled as leads. Conditional wording, refusals and existing work rights each have their own label. PhD and fellowship labels show what the advert says about funding or pay.

**Focused sources.** The radar also reads investigative employers such as the Centre for Information Resilience and the Institute for Strategic Dialogue, specialist GFMD feeds, and research vacancies from Jobbnorge, AcademicTransfer and university careers sites. The funding adapters check Journalismfund Europe, IJ4EU, the Fund for Investigative Journalism and other funders' own pages for open rounds.

UK newsroom and investigations coverage also includes ITV, PA Media, Independent Media, Full Fact, the GIJN and OSINT Jobs boards, and employers advertising through Human Rights Careers. Cardiff and Welsh roles come from the Senedd, Cardiff University, Cardiff Metropolitan University and Recruit3. Arts Jobs, Creative Access and Reed have targeted part-time, editorial and research searches.

**Fellowships.** A fourth category. Fellowship programmes from `pipeline/watchlist.json` (Reuters Institute, Nieman, Tarbell, Pulitzer Center AI Accountability, JournalismAI, GovAI and more) are read once a day: while the official page shows applications are open, the programme appears as a listing; otherwise the Coming up tab shows its status, deadline and opening date as read from the page. Fellowships from job boards (titles with "Fellowship" or "Fellow") are picked up too. Funding is confirmed only by two checks: the page says fellows are paid or costs are covered, an amount is given, or a funder is named.

**Filters.** Use the subject buttons to find data journalism, OSINT and verification, media and AI PhDs, or reporting fellowships and grants. Eligibility evidence can narrow any view to an explicit sponsorship offer, a UK role stating 20 hours or less, or a listing that welcomes international applicants. Filters appear as removable chips and are saved in the page address.

**Remote / WFH internships.** Remotive, Remote OK, Jobicy and Working Nomads (free public feeds, credited and linked back) are searched for internships, traineeships and fellowships, plus remote writing, editing, research and data roles (`roles_regex` in sources.json); roles limited to other countries ("USA only", "LATAM") are dropped, and Reed, JSearch and the employer boards add remote internships too. They have their own tab on the radar.

**Company career sites.** Employers that don't use the common job boards are read from their own careers sites: Reuters (Thomson Reuters, Workday) for the Reuters News Internship Programme and newsroom jobs, Dow Jones/WSJ (Workday) and Bloomberg (Avature) for its Summer News Internships. CNN (Warner Bros. Discovery, Workday) adds the CNN London internships. Add another Workday employer under `sites` with the host, tenant and site from its careers address. LinkedIn and Indeed aren't scraped (both forbid it); their listings arrive through Google for Jobs (JSearch).

**Salaried PhDs in Europe.** Swedish universities post doctoral positions on Varbi; the radar reads the RSS feed of 15 of them (Lund, Uppsala, Stockholm, Linköping, Umeå, KTH, Chalmers, Malmö, Linnaeus, Örebro, Karlstad, Mid Sweden, Södertörn, Jönköping, Karolinska). Swedish doctoral students are employees with a salary, so a post that describes the employment or pay scale counts as funding confirmed.

**PhDs worldwide.** PhDs are kept when the title or opening lines are in your fields (media and communication, journalism, politics, sociology, digital society, AI and society, linguistics and language technology, information science, law and regulation, and the dissertation topics, which rank first). Sources: jobs.ac.uk across ten subject areas and keyword searches; 15 Swedish universities (Varbi); Oslo, Bergen and NTNU (Norway), Copenhagen and DTU (Denmark), Helsinki and Aalto (Finland); AcademicTransfer (Netherlands); and scholarship rounds read daily from official pages in Australia (Melbourne, UNSW, ANU, Sydney, Monash, UQ), New Zealand (Auckland, Victoria, Otago, Canterbury) and Türkiye (Türkiye Scholarships, Koç, Sabancı), listed while a future deadline is shown.

**Work hours (Student visa).** The part-time internships tab includes UK adverts stating weekly hours and part-time adverts with hours to check. Select **UK roles stating 20h or less** for listings with a weekly figure. A schedule stated in days requires confirmation of daily hours. **UK internships with hours to confirm** also includes adverts that give no schedule. The configured limit lives under `student_visa` in `profile.json`.

**Cleaning.** Course sellers' "trainee" adverts are dropped (`blocked_orgs` plus wording such as "course fees"), roles that need a language you don't speak are dropped (`languages`), the same role posted in many towns is one row listing every place, and foreign bureaux are placed in the right country.

The broad view includes UK roles that ask for existing work rights, with the wording shown on the listing. The pipeline drops overseas roles that require existing work rights and PhDs restricted to self-funded or home students.

**Visa pay check.** For UK and Dutch jobs, the advertised pay is compared with the salary rules in `settings.visa_rules`:

| | Main threshold | Lower rates |
|---|---|---|
| UK Skilled Worker | £41,700 a year | £33,400 new-entrant rate (switching from a Student or Graduate visa, or under 26; other conditions apply) |
| Dutch highly skilled migrant | €5,942 a month (30 and over) | €4,357 (under 30), €3,122 (recent graduates) |

Each job gets one of: *meets main threshold*, *meets a lower rate*, *depends on offer* (the range straddles the lowest rate), *below threshold*, or *pay not stated*, and you can filter on it. Pay that a job site estimated rather than the employer stated is ignored. The UK also applies a "going rate" for each occupation, which can be higher than £41,700, so treat a pass here as a good sign rather than a guarantee. Thresholds usually change in spring: update the numbers in `sources.json` when they do.

**Who it's for.** `pipeline/profile.json` decides what is kept, and it is set to what you can realistically get. Jobs and internships must be in the UK or the Netherlands, remote work open to someone living in the UK, or a role that needs a language you speak (BBC Bengali, for example); PhDs must be in the UK, Europe, North America, Australia, New Zealand or Turkey; fellowships can be anywhere (all under `reach`). Management and academic-staff posts (head of, director, lead, professor, postdoc) are dropped, and so are other professions (law, sales, engineering, design, finance) and lab science jobs, unless the title is a newsroom one (reporter, journalist, producer, correspondent). "Senior" roles stay but rank lower; junior, assistant, trainee and graduate roles rank higher. A job or internship then stays only if its title contains one of your interests or roles and it scores at least `gate.min_score`. A PhD needs one of `phd_topics` (journalism, media, communication, politics, misinformation, AI and society, computational social science and similar) in its title or opening lines, or a general ESRC/AHRC/DTP round in its title; science and engineering titles are always out, and law, economics, film, history and similar fields are out unless the title also names one of your topics ("Media law" stays, "Commercial law" goes). Every kept listing gets a 0 to 100 match score; titles count double and UK and Dutch roles get a bonus. Edit the file, commit, and the next run re-scores and re-filters everything.

**Speed.** Sources are fetched in parallel (`settings.fetch_workers`), one request at a time per website, so slow career sites no longer push the PhD and journalism feeds out of the hourly run. `every_hours` with `hour_offset` spreads the slowest sources over the day.

**Alerts.** Subscribe to `data/feed.xml` (all new listings) or `data/feed-best-matches.xml` (new strong matches) in any RSS reader, or point an RSS-to-email service at the second one for daily alerts.

**Housekeeping.** Listings are de-duplicated by canonical URL and by title + organisation + location, so the same advert found on an employer board and on Reed, Jooble or JSearch appears once. Jobs that disappear from an employer's board or from an API search are removed at the next run. Listings older than 30 days, or past their deadline, are pruned. If a source fails, its previous listings are kept and the failure appears in the source health panel (click the sources line in the site footer).

**Changes on 23 December 2026.** Adverts left on employer boards for more than 120 days (internships) or 150 days (jobs) with no future deadline are dropped (`settings.stale_days`). jobs.ac.uk cards now give the deadline, employer, place and pay. Match scores above 60 are spread out instead of piling up at 100. US jobs without a visa offer are hidden until you choose United States or search. New sources: Internwise, Goodmoves, Environmentjob, Relocate.me, Real Work From Anywhere, all University of Cambridge vacancies, LSEG, S&P Global and Elsevier careers, Arbeitnow Netherlands, Workable searches for the Netherlands and Ireland, and more jobs.ac.uk and Times Higher Education searches. The free 4 Day Week API is read for employer names only: UK employers it shows hiring for relevant roles are saved in `public/data/found_employers.json` and the board search looks for their own careers boards.

**Licensed-sponsor sweep.** `pipeline/boards_sponsors.csv` lists about 52,000 more employer boards (same MIT-licensed directory; Greenhouse, Lever, Ashby, Recruitee, Teamtailor, Pinpoint, Personio, BambooHR, Breezy, SmartRecruiters and Workable). Each run keeps only the employers whose name is on the UK or Dutch sponsor register and checks up to `settings.sponsor_boards_per_run` of them, longest-waiting first, with a cap per system. The source panel shows how many qualify. A name match is a lead: two companies can share a name.

**Page.** "Start here" picks one advert of each kind. Quick views (closing this week, Cardiff & Wales, work from home and others) combine with every other filter. The cross on a listing hides it in that browser only.

**Tested and left out** because they refuse automated readers or gave nothing usable: WorkInStartups, Bright Network, Milkround, Erasmusintern, Welcome to the Jungle, Civil Service Jobs, The Drum, ScreenSkills, Landing.jobs, EURES (no English adverts offering visas in these fields), DevITjobs (its links mostly go to CV-Library), UN Job Net and Nature Careers.

## Customising

- **Add an employer.** Find the board slug in their careers URL (`job-boards.greenhouse.io/<slug>`, `jobs.lever.co/<slug>`, `jobs.ashbyhq.com/<slug>`) and add a line to `ats` in `pipeline/sources.json`. Set `sponsor_history` to `true` only if they have a public record of sponsoring visas.
- **Change the API searches.** Edit `terms` (Reed, Jooble) or `queries` (JSearch) under `apis`. Each one is an API call per run, so keep JSearch's free quota in mind.
- **Add a feed or page.** Add to `feeds` (any RSS/Atom URL) or `pages` (a listing page plus a `link_regex` that matches its job links).
- **Change who it's for.** Edit `pipeline/profile.json`.
- **Check source health.** Click the sources line in the site footer, or read `public/data/stats.json`. A slug that has changed shows as `HTTP 404`: fix or remove it.

Run locally: `pip install -r requirements.txt && python pipeline/fetch_opportunities.py` (add `GOR_RUN_ALL=1` to include the sources that normally run every few hours), then serve `public/` with `python -m http.server -d public`. Tests: `pip install -r requirements-dev.txt && python -m playwright install chromium && pytest`.

## Limits worth knowing

- Badges and pay checks are signals, not guarantees. Confirm sponsorship and salary with the employer before relying on them.
- Some employer systems rate-limit requests or change their pages. Check source health for gaps in coverage.
- GitHub can start scheduled runs late at busy times, and pauses scheduled workflows in repositories with no activity for 60 days. If the "Updated" indicator turns amber, open the Actions tab and re-enable or run the workflow.
- The tracker and your outreach details live in your browser's local storage. Use **Export CSV** to keep a copy.
