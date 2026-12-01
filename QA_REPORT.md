# QA report — packaged build, 1 December 2026

## Passed

- Python unit suite: 18/18 (classification, negative/conditional evidence, funding, category, canonicalisation, deduplication, cache retention, pruning, dates, HTML cleanup, geographic rules, salary false positives, ATS response shapes and source registry).
- Python compilation of pipeline and test modules.
- JavaScript syntax check (`node --check public/assets/app.js`).
- JSON data validation: zero initial production listings, seven outreach guides.
- Both GitHub Actions workflow files parsed as YAML. This is a syntax check, not an executed GitHub Actions deployment.
- Three-provider live probe completed with exit code 2 and captured connection failures in its diagnostic output; no fabricated records were generated.

## Not yet verified

- Live HTTP requests to Greenhouse (New York Times), Lever (Spotify) and Ashby (Perplexity) failed with DNS-resolution errors inside the sandbox. This does not establish that the endpoints are unavailable on public GitHub runners.
- Academic RSS/Atom and HTML source contracts, permissions, individual board slugs and completeness of coverage require live checks. The academic parser was not live tested; feedparser is installed by the declared requirements on the user's computer or CI.
- Playwright launched Chromium but navigation to the local test server failed with `net::ERR_BLOCKED_BY_ADMINISTRATOR`. Browser screenshot capture was also restricted. The browser tests are included, but their assertions have not been verified here.
- GitHub Actions publishing, GitHub Pages and Cloudflare deployment have not been executed. The first hosted run must be inspected before relying on the data.
- No automated WCAG certification, load test or external security audit was performed.

## Scope / limitations

54 ATS board candidates for 53 distinct organisations, four academic source configurations and seven explicitly manual career/fellowship links. A candidate employer or board is not a verified sponsor. Sponsorship and funding badges are deterministic evidence signals and do not establish individual eligibility. Source permissions and data reuse terms must be reviewed before publication. No account, paid service or external deployment was created.

The shipped data directory intentionally contains no example vacancies. Test fixtures exist only in test code. All initial statistics represent the uninitialised state, not measured live counts. The real first sync populates them.