# BullzIQ Migration — Handoff

**Repo:** `C:\Users\Greg\web_apps\darts`
**Last commit:** `c617eba fix: install pytest in verification workflow`
**Migration commit:** `4c989da feat: React frontend, FastAPI backend, and parity harness for BullzIQ`
**Working tree:** clean except `.gitignore` (modified, unstaged)

> **2026-12-11/12 updates — the site is now FULLY STATIC on Cloudflare Pages.** The
> Render/FastAPI backend is retired from production: `scripts/export_static_site.py`
> freezes every query-layer payload into `frontend/public/data/snapshots` (837 files,
> ~5.2 MB, both H2H orientations, per-player/per-match/per-tournament snapshots),
> `frontend/src/api/static.ts` implements the entire API surface over those snapshots
> with browser-side filtering and the parity-tested calculators, and `client.ts` gates
> on `VITE_STATIC_DATA_ONLY` (static in production, FastAPI for local dev only).
> `render.yaml` is deleted; `nightly.yml`/`seed_db.yml` export + verify + push the
> bundle (those pushes trigger the Git-connected Pages build; `verify.yml` ignores
> data-only paths). Detail routes `/players/:playerId`, `/matches/:matchId`,
> `/tournaments/:tournamentId` are implemented with URL-driven selection, plus a 404
> route; `parity/smoke_react.ts` exists (honors `REACT_URL`); the Plotly bundle moved
> behind a lazy import (entry JS 5.25 MB → 355 KB). The visual-parity height hypothesis
> below is **disproven** — see Gap 1.

---

## 1. Executive summary — read this first

The migration is **functionally complete and committed**. Both apps build, run, and serve
real data. All the heavy lifting described in the Goal is done:

| Goal requirement | Status | Evidence |
|---|---|---|
| React + TS + Vite frontend talking to FastAPI over JSON | ✅ Done | `frontend/` builds, typecheck exit 0 |
| FastAPI service over versioned `/api/v1` | ✅ Done | 27 endpoints live on :8001 |
| Both apps run side-by-side with Streamlit | ✅ Done | :8501 and :8001 both serving |
| Keep existing SQLite (no D1, no Workers) | ✅ Done | `db/schema.py` unchanged, imported directly |
| Every `.py` passes `python -m py_compile` | ✅ Done | verified exit 0 across 18 files |
| Ported calculators with numerical parity | ✅ Done | `npm run test:calc` → "Calculator parity fixtures passed" |
| `docs/STREAMLIT_VISUAL_REFERENCE.md` | ✅ Done | 27,398 bytes |
| Streamlit baseline screenshots (6 viewports × 2 themes) | ✅ Done | 72 PNGs in `parity/streamlit/` |
| React screenshots (same matrix) | ✅ Done | 72 PNGs in `parity/react/` |
| Visual diffs generated + reviewable | ✅ Done | 72 diffs + `parity/DIFF_REPORT.md` |
| `parity/METRICS_REPORT.md` + CSV | ✅ Done | both exist |
| **Visual diffs "show no major mismatches"** | ❌ **FAILS** | **72/72 cells exceed the 5% gate** |

### The one open failure

**`parity/DIFF_REPORT.md` reports all 72 cells above the 5% acceptance threshold.** Best cell is
9.29% (`day/desktop_wide/matches`), worst is 55.68% (`day/mobile_narrow/matches`). The
comparison gate exits non-zero. This is the primary remaining work.

Important context on *why* it fails — read before assuming the UI is wrong:

- The diff harness compares **full-page screenshots**, and Streamlit's full-page height is
  substantially taller than React's on the same route (e.g. `tools`: 127,800 B Streamlit vs
  103,138 B React at desktop_wide). Even a visually correct page will diff badly if the two
  full-page documents have different total heights, because every pixel below the shorter
  page's fold counts as a diff.
- Mobile cells are worst (37–56%), desktop cells are best (9–33%). This is consistent with a
  **responsive stacking height mismatch**, not a token/color mismatch — colors and typography
  would show up as low mean-delta, but mean delta is 11–40.
- The `players` route has the highest mean delta (26–35) despite a moderate diff %, which
  points at the rankings bar chart and the 813-row table rendering at different heights.

**Recommended first diagnostic** before changing any CSS: open the three worst pairs
side-by-side and check whether they are *aligned but different height* or *misaligned*:
- `parity/diff/day/mobile_narrow/matches.png` (55.68%)
- `parity/diff/day/mobile_narrow/odds.png` (55.64%)
- `parity/diff/night/desktop_standard/players.png` (32.71%)

There are probe images already captured for exactly this purpose:
`parity/react-probe.png`, `parity/source-date-probe.png`, `parity/source-day-session-probe.png`,
`parity/theme-probe.png`.

---

## 2. Environment

- **Python** 3.13.15 — fastapi 0.141.1, uvicorn 0.52.3, pydantic 2.13.5, sqlalchemy 2.0.54,
  scikit-learn 1.9.0, streamlit 1.61.1
- **Node** v24.19.0, npm 12.0.2
- **Root deps** (parity harness): playwright 1.63.0, pngjs 7.0.0, tsx 4.23.15,
  @types/node, @types/pngjs
- **Frontend deps**: react 19.2, react-dom 19.2, react-router-dom 7.9.4, plotly.js 3.1.2,
  react-plotly.js 2.6.0, vite 7.1.10, typescript 5.9.3

### Database
`data_files/bullziq.db` — real data, `db_is_real.flag` marker present.

```
players: 813   tournaments: 9   matches: 6548
```

`db/schema.py` is **untouched**. FastAPI imports the SQLAlchemy models directly rather than
re-declaring them. Do not migrate the schema.

### Ports — read before starting anything

| Service | Port | State |
|---|---|---|
| Streamlit (original) | 8501 | was running; verify before use |
| FastAPI (new) | **8001** | was running; verify before use |
| ~~Tailgate Edge API~~ | ~~8000~~ | **STALE from a previous project. Do not bind 8000.** |

FastAPI was started with:

```bash
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8001
```

Streamlit:

```bash
python -m streamlit run predictions.py --server.headless true --server.port 8501 --server.address 127.0.0.1
```

Logs from the previous session are at the repo root (`uvicorn.log`, `uvicorn.err.log`,
`streamlit.log`, `streamlit.err.log`) and in `parity/*.log`.

---

## 3. What was built

### 3.1 Backend — `backend/` (complete)

```
backend/
  app.py                     13,470 B  FastAPI app, 27 routes, CORS, lifespan
  api/queries.py             24,353 B  port of db/queries.py, no st.cache_data
  calculators/client_math.py  6,159 B  pure-Python mirror of models/elo.py + props_model.py
  __init__.py, api/__init__.py, calculators/__init__.py
```

**`backend/app.py` routes** (all under `/api/v1`):

```
GET  /health                       status + player/tournament/match counts
GET  /meta                         theme names, auto-theme window, odds provider config
GET  /players                      all, Elo desc
GET  /players/{id}
GET  /players/{id}/elo-history
GET  /players/{id}/matches?limit=
GET  /players/{id}/stats
GET  /players/h2h?p1=&p2=
GET  /matches?upcoming=&days=&limit=
GET  /matches/{id}
GET  /matches/{id}/odds-history
GET  /tournaments
GET  /tournaments/{id}
GET  /tournaments/{id}/results?limit=
GET  /odds                         current DraftKings lines
GET  /picks?min_edge=              active picks, edge desc
GET  /steam?hours=
GET  /model/record?days=
GET  /model/elo-history            bulk, for trajectory chart
GET  /analytics/yearly             match counts per year
GET  /analytics/era                win rates per player per era
POST /calc/edge
POST /calc/elo-prob
POST /calc/format-adjust
POST /calc/180s
POST /calc/parlay
GET  /legal/footer                 Betting Oracle copy + RG/affiliate/model disclaimers
```

Note: there is **no `GET /` route**. Hitting `http://127.0.0.1:8001/` returns
`{"detail":"Not Found"}` — that is correct behaviour, not a bug.

CORS allows `http://localhost:5173` and `http://127.0.0.1:5173`.

### 3.2 Frontend — `frontend/` (complete, 21 source files)

```
frontend/src/
  api/client.ts                          3,877 B  typed fetch wrapper → :8001/api/v1
  App.tsx                                   990 B  router (see gap #3.1 below)
  main.tsx                                   230 B
  index.css                              14,685 B  theme variables + all component CSS
  theme/tokens.ts                         1,374 B  Light - Sky Glass + Dark - Petrol
  theme/ThemeProvider.tsx                1,958 B  auto day/night from browser-local hour
  types/index.ts                          3,773 B
  hooks/useApi.tsx                          712 B
  utils/calculators.ts                    3,585 B  TS port of client_math.py
  utils/calculators.parity.test.ts        1,078 B  assert-based fixtures
  utils/formatters.ts                     1,774 B
  components/layout/Shell.tsx             1,323 B
  components/legal/Footer.tsx             1,663 B
  components/charts/PoissonDistChart.tsx  2,510 B
  components/controls/PlayerPicker.tsx    5,437 B
  components/controls/Tabs.tsx            1,544 B
  pages/HomePage.tsx                     29,729 B  5 tabs
  pages/PlayersPage.tsx                  25,007 B  3 tabs
  pages/MatchesPage.tsx                  19,828 B  3 tabs
  pages/OddsPage.tsx                     15,803 B  3 tabs
  pages/ToolsPage.tsx                    29,993 B  4 tabs
  pages/TournamentsPage.tsx               9,731 B  2 tabs
```

**Calculator parity is verified** — `frontend/src/utils/calculators.ts` is a 1:1 port of
`backend/calculators/client_math.py`, and `calculators.parity.test.ts` pins nine fixtures:

```
npm run test:calc   # → "Calculator parity fixtures passed."
```

The fixtures cover `toAmericanOdds`, `impliedProbFromAmerican`, `eloWinProbability`,
`calculateEdge` (full deepEqual), `expected180sInMatch`, `prob180sOver` (vs `1 - e^-1`),
`formatAdjustedProbability`, and `parlay` (full deepEqual).

### 3.3 Parity harness — `parity/`

| Script | Purpose |
|---|---|
| `capture_streamlit.ts` | 6 viewports × 2 themes × 6 routes → `parity/streamlit/` |
| `capture_react.ts` | same matrix → `parity/react/` (patches `Date.now()` to lock theme) |
| `compare.ts` | pngjs pixel diff → `parity/diff/` + `parity/DIFF_REPORT.md` |
| `metrics.ts` | Playwright perf capture → `parity/METRICS_REPORT.md` + `metrics.csv` |
| `e2e_react.ts` | console-error / failed-request assertion run |

npm scripts at the repo root:

```bash
npm run parity:streamlit    # tsx parity/capture_streamlit.ts
npm run parity:react        # tsx parity/capture_react.ts
npm run parity:compare      # tsx parity/compare.ts
npm run parity:smoke        # tsx parity/smoke_react.ts   ⚠ SCRIPT MISSING — see gap #3.2
```

`parity/` also contains ~100 log files and 4 probe PNGs from iterative debugging. These are
noise; consider gitignoring them.

### 3.4 Reference doc — `docs/STREAMLIT_VISUAL_REFERENCE.md` (27,398 B, complete)

Documents the global shell, the auto-theme window, the full `--biq-*` token table for both
themes, and per-page specs. **Note:** the file has mojibake — em-dashes and other non-ASCII
characters render as `�?`. The underlying content is intact but the encoding is damaged.
Worth fixing before treating it as a reference.

---

## 4. Open gaps

### Gap 1 — visual parity gate fails (72/72) ← **primary blocker**

See §1. `parity/DIFF_REPORT.md` is the source of truth. Suggested order of attack:

0. **The height hypothesis is disproven (2026-12-11).** Both captures are already
   dimension-identical — e.g. `day/desktop_wide/tools` is 1440×1000 in *both*
   `parity/streamlit/` and `parity/react/`; same for every checked cell. Streamlit's
   `fullPage: true` and React's fixed viewport clip produce the same image size
   because Streamlit scrolls inside its own `main` container, so the document never
   grows. The 9–56% diff percentages are **real pixel differences above the fold**,
   not a harness artifact — do not spend time on capture alignment. The likely
   drivers are hand-rolled SVG charts vs Streamlit's Plotly rendering, sidebar
   chrome, and `st.columns` ratio stacking (the ratios to mirror are listed below).
1. **Check mobile stacking.** 37–56% on all mobile cells. Verify each `st.columns([...])`
   ratio collapses the way `docs/STREAMLIT_VISUAL_REFERENCE.md` specifies. The known ratios to
   mirror are `3:1`, `2:1`, `3:2:2:1.5`, `2:1.5:0.3:1.5:1.5`.
2. **Check the players table.** 813 rows. Streamlit's `themed_dataframe` sets
   `max-height: 500px` on desktop (`pages/1_Players.py:104`). Confirm the React equivalent has
   the same cap or the page grows much taller.
3. **Plotly margins.** `.md` §21 requires matching chart margins. Streamlit charts use explicit
   `margin=dict(l=10, r=10, t=20, b=40)`-style values throughout. Verify the React chart
   wrapper does not add default Plotly margins on top.

Do **not** relax the 5% threshold to make the gate pass. The user explicitly chose pixel-diff
parity over a softer standard.

### Gap 2 — metrics report has two anomalies

`parity/METRICS_REPORT.md`:

```
| Route | App | DCL (ms) | Load (ms) | LCP (ms) | Requests | Transferred (KB) | JS Heap (MB) |
| home       | Streamlit | 727 | 727 |  972 | 170 | 4105.0 | 23.37 |
| home       | React     |  85 |  85 |    0 |  27 | 2704.9 |  9.54 |
| Players    | Streamlit | 254 | 254 |  564 | 166 | 8647.3 | 48.07 |
| players    | React     | 104 | 104 |  196 | 250 | 3616.7 | 16.31 |   ← 250 requests
| Matches    | Streamlit | 217 | 217 | 1000 | 170 | 8639.9 | 35.57 |
| matches    | React     |  79 |  80 |  160 |  37 | 3616.7 | 10.11 |
| Tournaments| Streamlit | 218 | 218 |  992 | 167 | 8570.0 | 33.47 |
| tournaments| React     |  86 |  87 |  160 |  31 | 3616.7 |  9.54 |
| Odds       | Streamlit | 227 | 227 | 1024 | 154 | 7796.1 | 31.57 |
| odds       | React     |  82 |  83 |  156 |  34 | 3616.7 |  9.54 |
| Tools      | Streamlit | 235 | 235 | 1800 | 176 | 8656.8 | 48.07 |
| tools      | React     |  85 |  86 |  172 |  33 | 3616.7 | 12.78 |
```

- **`home / React` LCP = 0.** LCP never fired. Every other React row is 156–196 ms. Likely a
  `PerformanceObserver` registration race in `metrics.ts`, or an LCP entry that was never
  painted because the page had no qualifying content element. Fix the observer, don't report 0.
- **`players / React` = 250 requests** vs 27–37 for every other React route. Almost certainly
  the 813-row table or the rankings chart issuing one request per row, or a render loop. This
  is a real performance bug worth fixing on its own merits.
- Route-name casing is inconsistent (`home` lowercase, `Players`/`Matches`/`Tournaments`/`Odds`/
  `Tools` title-case). Cosmetic, but it makes the table hard to scan. The Streamlit column uses
  Streamlit's route casing and the React column uses the file's, so this is a naming alignment
  issue in `metrics.ts`.

Headline result is genuinely good and should be preserved in any writeup: React is **2.7× faster
on DOMContentLoaded**, transfers **~2.4× fewer bytes**, uses **~3–5× less JS heap**, and holds
**LCP at ~160 ms where Streamlit reaches 1000–1800 ms**.

### Gap 3 — missing detail routes — **CLOSED (2026-12-11)**

`docs/BullzIQ_Streamlit_to_React_Cloudflare_Conversion_Guide.md` §3 and §14–16 mandate these:

```
/players/:playerId
/matches/:matchId
/tournaments/:tournamentId
```

Implemented as optional-param routes in `App.tsx` (`/players/:playerId?` etc.) so list and
detail share one component without remounts. Each page reads `useParams()` and drives its
selection state from the URL; in-page selections (`openProfile`, the match/tournament
selectors, and the clickable upcoming-match cards) navigate to the deep link. A catch-all
404 route was added as well. Stable integer IDs are used throughout.

### Gap 4 — `npm run parity:smoke` points at a missing script — **CLOSED (2026-12-11)**

`parity/smoke_react.ts` now exists. It honors `REACT_URL` (matching how `verify.yml` invokes
it on port 5174), visits all six routes, and gates on zero console errors, zero failed
requests, content presence, and per-route content markers before `parity:react` spends time
on screenshots.

### Gap 5 — library choices deviate from the .md's preferences

The .md §22/§38 recommends `@tanstack/react-table` and `@tanstack/react-query`; neither is in
`frontend/package.json`. Tables and data fetching are currently hand-rolled. This is a
reasonable simplification given the app is read-only, but if you touch table or fetch
behaviour while fixing Gap 1, decide deliberately whether to stay hand-rolled.

### Gap 6 — encoding damage in the reference doc

`docs/STREAMLIT_VISUAL_REFERENCE.md` shows `�?` where em-dashes and similar characters should
be. Fix the encoding or strip the non-ASCII characters.

---

## 5. Verification commands

Run these in order. All of the first four currently pass.

```bash
cd C:\Users\Greg\web_apps\darts

# 1. Python compiles (expect exit 0)
python -m py_compile backend/app.py backend/api/queries.py backend/calculators/client_math.py \
  db/queries.py db/schema.py models/elo.py models/props_model.py models/match_predictor.py \
  jobs/scheduler.py scrapers/odds_api.py scrapers/pdc.py scrapers/dartsdatabase.py \
  predictions.py footer.py components/styles.py components/disclaimers.py scripts/export_best_bets.py

# 2. Frontend typechecks (expect exit 0)
cd frontend && npx tsc -b --noEmit && cd ..

# 3. Calculator parity fixtures (expect "Calculator parity fixtures passed.")
cd frontend && npm run test:calc && cd ..

# 4. Both servers alive
curl http://127.0.0.1:8501                 # Streamlit → 200
curl http://127.0.0.1:8001/api/v1/health   # FastAPI → {"status":"ok",...}

# 5. Full parity cycle (slow — allow ~10 min)
npm run parity:streamlit
npm run parity:react
npm run parity:compare    # currently exits 2 — 72 cells over gate
```

On Windows, `python -m py_compile <files>` works; bare `py_compile` is not a recognised
command in PowerShell.

---

## 6. Preserved semantics — do not regress

These are contract requirements from the `.md` and are already implemented. Keep them intact.

| Concern | Where | Rule |
|---|---|---|
| Elo ratings | `models/elo.py` | K=32, tournament K-multipliers, MOV factor, 1500 default |
| Match predictor | `models/match_predictor.py` | calibrated logistic regression, isotonic, cv=5 |
| Calibrated probabilities | same | must not run sklearn in an HTTP request path |
| Edge | `client_math.calculate_edge` | `(model_prob - dk_implied) * 100` |
| Confidence grading | `predictions.py` | `≥4` high, `≥2` medium, `>0` low |
| Edge grading | `client_math.calculate_edge` | `≥5` A, `≥3` B, `≥1.5` C, else D |
| Steam detection | `jobs/scheduler.py` | `≥3pp` implied shift within `30 min` |
| 180s Poisson | `client_math` | λ = avg180s_per_leg × (legs_to_win × 1.6) |
| Format variance | `client_math.format_adjusted_probability` | clamp `[0.02, 0.98]` |
| Parlay edge | `client_math.parlay` | product of model probs vs product of implied |
| Odds provider | `scrapers/odds_api.py` | odds-api.io, sport=darts, **100 req/hr**, `/odds/multi` batching, books `["DraftKings","Bet365"]` |
| Auto theme | `components/styles.py:493-528` | day = browser-local hour `[7, 19)`; **no manual toggle** |
| Responsible gambling | `components/disclaimers.py` | 21+, 1-800-GAMBLER, NCPG link — must stay |
| Affiliate disclosure | same | DraftKings referral — must stay |
| Model disclaimer | same | shows next to picks |
| Betting Oracle footer | `footer.py` | every page |

No visitor-triggered odds-provider calls, no startup refresh, no browser polling, no continuous
worker. Odds come from the snapshot already in SQLite; refresh happens in
`python -m jobs.scheduler`. This is a hard project rule.

---

## 7. Theme tokens

From `docs/STREAMLIT_VISUAL_REFERENCE.md`, mirrored in `frontend/src/theme/tokens.ts`:

| Token | Light - Sky Glass (day) | Dark - Petrol (night) |
|---|---|---|
| `bg` | `#f6fbff` | `#071418` |
| `bg2` (card) | `#ffffff` | `#0f2026` |
| `bg3` (hover/input) | `#e8f2fb` | `#183039` |
| `text` | `#1f3347` | `#d8edf2` |
| `muted` | `#607a95` | `#7ba7b2` |
| `border` | `#c5d9ed` | `#28505c` |
| `accent` | `#0284c7` | `#00b4d8` |
| `accent2` | `#f97316` | `#f77f00` |
| `pos` | `#15803d` | `#2ec4b6` |
| `neg` | `#dc2626` | `#ef476f` |
| `sidebar` | `#ecf5ff` | `#051015` |

Shell constants: main content max-width **1200px**, sidebar logo width **180px**, home logo
width **200px**, Streamlit chrome hidden.

---

## 8. Page/tab inventory

Parity is checked against these exact orders. Do not reorder.

| Route | Tabs, in order |
|---|---|
| `/` Home | Today's Picks → Schedule → Steam Moves → Model Info → Historical |
| `/players` | Rankings → Player Profile → Head-to-Head |
| `/matches` | Upcoming → Recent Results → Match Detail |
| `/tournaments` | All Tournaments → Tournament Detail |
| `/odds` | Current Lines → Line Movement → Steam Moves |
| `/tools` | Edge Calculator → 180s Calculator → Format Variance → Parlay Edge |

Streamlit sources: `predictions.py` (home), `pages/1_Players.py`, `pages/2_Matches.py`,
`pages/3_Tournaments.py`, `pages/4_Odds.py`, `pages/5_Tools.py`.

Home top metric row (4 equal columns): 30-Day Record, Model ROI (30d), Active Picks Today,
Best Edge Today.

Known column ratios in use: `3:1` (pick card), `2:1.5:0.3:1.5:1.5` (schedule row),
`3:2` (match detail), `5:0.5:5` (H2H stat bars), `3:1.5:1.5` (tournament card),
`2:2.5:0.3:2.5:2:1.5` (upcoming match row). Mirror these as CSS Grid `fr` values.

---

## 9. Artifacts on disk

```
parity/
  streamlit/{day,night}/{6 viewports}/{6 routes}.png    72 PNGs  baseline
  react/{day,night}/{6 viewports}/{6 routes}.png         72 PNGs  current
  diff/{day,night}/{6 viewports}/{6 routes}.png          72 PNGs  diff (magenta = mismatch)
  streamlit-nav-test/{day,night}/{6 viewports}/tools.png 12 PNGs  throwaway nav probe
  DIFF_REPORT.md        6,228 B   worst-first table, 5% gate
  METRICS_REPORT.md       977 B   12-row perf table
  metrics.csv             605 B   same data, CSV
  react-probe.png / source-date-probe.png / source-day-session-probe.png / theme-probe.png
  ~100 *.log files       debug noise from iterative capture attempts
```

Viewports: `desktop_wide` 1440×1000, `desktop_standard` 1280×800, `tablet` 768×1024,
`mobile_large` 430×932, `mobile_standard` 390×844, `mobile_narrow` 375×812.

Routes captured: `home`, `players`, `matches`, `tournaments`, `odds`, `tools`.

---

## 10. Suggested next steps, in order

1. Start Streamlit (:8501), FastAPI (:8001), and Vite dev (:5173).
2. Open the three worst diff PNGs from §1 and determine: **height mismatch, or genuine
   misalignment?** This single answer determines whether the remaining work is in
   `compare.ts`/`capture_react.ts` or in `index.css`.
3. If height: change the harness to capture at fixed viewport height (not `fullPage: true`)
   or align on the fold, then re-run `parity:react` + `parity:compare`.
4. If misalignment: work the CSS grid ratios per §8, starting with mobile (worst band).
5. Fix the 250-request players route (Gap 2) — real bug, independent of parity.
6. Fix the LCP=0 observation in `metrics.ts`.
7. Add the three detail routes (Gap 3) with their parity captures.
8. Fix the `parity:smoke` script reference (Gap 4).
9. Fix the reference-doc encoding (Gap 6).
10. Re-run the full verification chain in §5 and record the new `DIFF_REPORT.md` numbers.

---

## 11. Ground rules for whoever picks this up

- **Do not relax the 5% pixel-diff threshold.** The user chose pixel-diff parity explicitly over
  a softer standard when the Goal was written.
- **Do not run sklearn, scraping, or historical rebuilds inside a request handler.** Heavy Python
  stays in `jobs/` and `scripts/`, triggered by GitHub Actions or the local scheduler.
- **Do not call the odds provider from a request path.** Serve the SQLite snapshot.
- **Do not migrate away from SQLite** and do not add a D1 or Cloudflare layer. The user
  explicitly overrode the `.md`'s Cloudflare recommendation.
- **Do not port 8000.** It is held by an unrelated stale service.
- **Do not add a manual theme toggle.** Auto day/night only, per `.md` §11.
- **Do not remove or de-emphasize** any responsible-gambling, affiliate, model-disclaimer, or
  Betting Oracle footer content.
- **Do not commit unless asked.** Per `AGENTS.md`, commits and PRs need a detailed Markdown
  description.