# Jobwatch

A self-updating job dashboard for metallurgy, materials, testing, quality and PhD/research roles in
Germany, Austria, Switzerland, Sweden, Belgium, the Netherlands, Luxembourg and France.

Every morning (05:00 UTC, which is 06:00 or 07:00 in Germany) a GitHub Action:

1. Searches the free Bundesagentur für Arbeit and Arbetsförmedlingen APIs, EURAXESS, a few company career portals,
   and (with an Apify token) Indeed, LinkedIn, StepStone and company career pages.
2. Drops off-target roles (sales, IT, internships, Werkstudent, senior/head roles, other countries).
3. Scores each role 0-100 against `profile.json` and flags German C1+, 5+ years, other language requirements,
   visa/relocation support, and companies already in the application tracker.
4. Writes CV tailoring hints per role (headline, profile summary, bullets to lead with, matched skills, keyword gaps)
   and, if an Anthropic API key is set, an AI-written tailored summary, bullets and cover-letter opening for the top 10 new roles.
5. Commits `jobs.json`; the dashboard (`index.html`) is served by GitHub Pages.

## One-time setup

1. **Pages:** Settings → Pages → Build and deployment → Deploy from a branch → `main` / `(root)` → Save.
2. **Workflow permission:** Settings → Actions → General → Workflow permissions → *Read and write permissions* → Save.
3. **Apify token:** console.apify.com → Settings → API & Integrations → copy the personal token.
   Then Settings → Secrets and variables → Actions → New repository secret → name `APIFY_TOKEN`.
4. *(Optional)* secret `ANTHROPIC_API_KEY` for AI tailoring (about $0.02-0.03 per role, max 10 roles a day).
5. **First run:** Actions → *Jobwatch daily update* → Run workflow.

## Cost control

- Apify spend is checked before every run; paid sources pause automatically once the month passes
  `apify_monthly_budget_usd` in `config.json` (default $4.50, inside Apify's free $5 credit).
- The career-page feed runs only on Mondays, SuccessFactors on Mondays and Thursdays (`run_weekdays`, 0 = Monday).

## Updating the application tracker

The tracker is stored only as salted hashes (`data/applied.json`) so this public repo does not reveal where you applied.
To refresh it: `python tools/import_tracker.py path/to/Tracker.txt`, then commit `data/applied.json`.

## Tuning

- Search terms, sources and caps: `config.json`.
- Your CV facts, skill keywords, bullets and headlines per track: `profile.json`.
- Scoring weights and filters: top of `scraper.py` (`CONCEPTS`, `EXCLUDE_ROLE`).

Statuses you set on the dashboard (Applied, Interview, Rejected, Not interested) are saved in your browser.
**Export CSV** downloads them in the tracker's column order.
