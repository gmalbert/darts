<p align="center">
	<img src="data_files/logo.png" alt="BullzIQ logo" width="220" />
</p>

# BullzIQ (PDC Darts Analytics)

BullzIQ is a React + FastAPI analytics app for PDC darts with:
- Elo-based player ratings
- Match and props modeling
- Upcoming fixture tracking
- DraftKings odds ingestion and movement views

The React frontend (`frontend/`) is the primary interface; the original
Streamlit app (`predictions.py`, `pages/`) remains as the visual-parity
reference while the migration is finalized.

The project is now **real-data-first** (no automatic demo fallback).

---

## Current Data/Platform Status

- Historical match data: scraped from dartsdatabase.co.uk
- Live odds provider: odds-api.io (`/v3`, sport=`darts`)
- Bookmakers on current plan: DraftKings + BetMGM BR
- Odds API rate limit: 100 requests/hour
- App theme: auto day/night based on browser local time
	- Day: Sky Glass
	- Night: Petrol

### Why you may see "Lines not open yet"

This is expected when upcoming fixtures are in the DB but sportsbooks have not posted moneylines yet.
Fixtures can appear before odds snapshots exist.

---

## Features

### Predictions (Home)
- Daily picks ranked by model edge
- Upcoming schedule
- Steam move panel
- Historical performance charts

### Players
- Elo rankings and history charts
- Player profile stats
- Recent matches
- Head-to-head comparison

### Matches
- Upcoming fixtures (with odds when available)
- Recent results
- Match-level odds movement + H2H details

### Odds
- Current lines
- Implied probability movement
- Steam move feed

### Tools
- Edge calculator
- 180s calculator
- Format variance explorer
- Parlay edge helper

---

## Odds Ingestion Notes

- Upcoming match stubs are created independently from odds availability.
- Odds snapshots are only written when ML markets exist.
- The overnight GitHub Actions job saves odds snapshots once per scheduled run (07:00 UTC).
- The website only reads those saved prices. Page loads, reloads, and API startup never refresh sportsbook odds.
- Continuous scheduling in `jobs/scheduler.py` is disabled. Do not deploy an odds worker on Render.
- Provider requests require both `GITHUB_ACTIONS=true` and `BULLZIQ_NIGHTLY_ODDS_REFRESH=true`; set the refresh permission only on the overnight workflow step.

Production hosting target: Cloudflare serves React, Render serves the read-only FastAPI data routes, and GitHub Actions performs all heavy processing and nightly odds ingestion. Deployment preparation is in place:

- **Cloudflare Pages (frontend).** The Pages project is Git-connected: connect `gmalbert/darts` in the Cloudflare dashboard, name the project `bullziq`, set the production branch to `main`, the root directory to `frontend`, the build command to `npm ci && npm run build`, and the output directory to `dist`. Set the Pages environment variable `VITE_API_BASE` (e.g. `https://bullziq-api.onrender.com/api/v1`) for production and preview builds — the static bundle bakes the API base at build time. No Cloudflare secrets or tokens live in the repository: every push to `main` is pulled and rebuilt by Cloudflare directly. `frontend/public/_redirects` provides the SPA fallback so deep links such as `/players/17` resolve, and `verify.yml` builds the frontend in GitHub Actions first so a broken build never reaches `main`.
- **Render (API).** `render.yaml` defines the read-only `bullziq-api` service (`uvicorn backend.app:app`, health check `/api/v1/health`). After the first Pages deployment, set `BULLZIQ_ALLOWED_ORIGINS` to the Pages hostname. The nightly workflow's SQLite commit auto-deploys Render, which is how the hosted database receives the GitHub snapshot — no manual publication step.
- **Data freshness.** A frontend redeploy is only needed for source changes: picks and odds are read live from the API's SQLite, so the nightly data refresh never touches the static bundle. The data workflows' commits carry `[skip ci]`, which Cloudflare Pages honors — overnight database commits do not trigger pointless frontend rebuilds.

If fixtures are visible but odds are missing, the most common reason is simply that lines are not open yet.

---

## Documentation

- Seeding guide: [docs/11_data_seeding.md](docs/11_data_seeding.md)
- Data sources: [docs/01_data_sources.md](docs/01_data_sources.md)
- Models: [docs/02_models.md](docs/02_models.md)
- Legal/compliance: [docs/09_legal_and_compliance.md](docs/09_legal_and_compliance.md)

---

## Disclaimer

Model output is informational and not financial advice.
