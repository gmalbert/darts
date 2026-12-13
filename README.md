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

Production hosting: the site is a **pure static React bundle on Cloudflare Pages** — no backend exists in the request path. GitHub Actions performs all heavy processing and nightly odds ingestion:

- **Cloudflare Pages (the whole site).** The Pages project is Git-connected: connect `gmalbert/darts` in the Cloudflare dashboard and name the project (e.g. `darts-951`). The repository's `wrangler.toml` pins the output directory to `frontend/dist` and declares `VITE_STATIC_DATA_ONLY=true`; the dashboard supplies the root directory (`frontend`), the build command (`npm ci && npm run build`), and the `VITE_STATIC_DATA_ONLY=true` environment variable for production and preview. The bundle serves every payload from the committed snapshots in `frontend/public/data/snapshots`, with browser-side filtering and the parity-tested calculators running in-page. No environment secrets are needed anywhere. `frontend/public/_redirects` provides the SPA fallback so deep links such as `/players/17` resolve.
- **Nightly data pipeline.** `nightly.yml` (07:00 UTC) is the only odds-provider caller: it saves odds snapshots into SQLite, exports best bets, freezes the static bundle via `scripts/export_static_site.py`, validates it with `scripts/verify_static_site.py`, and pushes the DB + snapshots to `main`. That push is exactly what the Git-connected Pages project builds from. `seed_db.yml` (03:00 UTC) re-seeds the database and ships refreshed snapshots the same way.
- **Local development.** `npm run dev` in `frontend/` talks to the FastAPI service (`python -m uvicorn backend.app:app --port 8001`) using the live query layer; `npm run build:static && npm run preview` serves the exact production bundle. The FastAPI service and the Streamlit app remain development/reference tooling only — nothing in production ever calls them.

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
