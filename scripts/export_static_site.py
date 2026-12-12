"""Materialize the BullzIQ API payloads for static hosting.

The React frontend normally requests these payloads from the read-only
FastAPI service. This exporter runs in the nightly GitHub Actions workflow
after the odds refresh lands in ``data_files/bullziq.db`` and writes the same
query-layer outputs under ``frontend/public/data/snapshots``. Cloudflare
Pages then serves the bundle with ``VITE_STATIC_DATA_ONLY=true`` — no
backend exists in the request path, and every odds price shown is the cached
overnight snapshot, per the repository's odds policy.

Layout (all paths relative to frontend/public/data/snapshots):

    manifest.json           file map with bytes/sha256 + counts + generated_at
    home.json               model record, picks, yearly, era, bulk Elo history
    odds.json               current odds entries (latest snapshot per match)
    steam.json              steam events (48h window, client filters by hours)
    players.json            roster + full stats cache (one fetch per session)
    matches-upcoming.json   upcoming matches within 14 days (client filters)
    matches-recent.json     recent results (100 rows)
    tournaments.json        all tournaments
    h2h.json                head-to-head for every played pair, both orders
    players/{id}.json       profile payload (player, stats, Elo, matches)
    tournaments/{id}.json   tournament detail + results
    matches/{id}.json       match detail + odds history (upcoming + priced)
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db.seed import ensure_seeded  # noqa: E402
from db.schema import Match, SessionLocal  # noqa: E402
from backend.api import queries  # noqa: E402

OUTPUT_DIR = ROOT / "frontend" / "public" / "data" / "snapshots"

UPCOMING_DAYS = 14          # the widest window the UI requests
STEAM_HOURS = 48             # the widest steam window the UI requests
RECENT_LIMIT = 100           # matches({limit: 100}) on the Matches page
PLAYER_MATCH_LIMIT = 30      # widest per-player history the UI requests
TOURNAMENT_RESULTS_LIMIT = 100


def _dump(payload: dict) -> bytes:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return encoded


def _write(files: dict, relative: str, payload: dict) -> bytes:
    encoded = _dump(payload)
    path = OUTPUT_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded + b"\n")
    files[relative] = {
        "url": f"/data/snapshots/{relative}",
        "bytes": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
    }
    print(f"{relative}: {len(encoded):,} bytes")
    return encoded


def _completed_pairs() -> list[tuple[int, int]]:
    """Every unordered player pair with at least one completed match."""
    with SessionLocal() as s:
        rows = (
            s.query(Match.player1_id, Match.player2_id)
            .filter(Match.is_upcoming == False)  # noqa: E712
            .all()
        )
    pairs: set[tuple[int, int]] = set()
    for a, b in rows:
        if a is None or b is None or a == b:
            continue
        pairs.add((min(a, b), max(a, b)))
    return sorted(pairs)


def _priced_or_upcoming_match_ids() -> list[int]:
    """Matches reachable from the detail/movement selectors.

    The Matches page lists upcoming fixtures (14 days); the Odds page lists
    matches with a current snapshot. Export detail + odds history for the
    union so every selectable match resolves statically.
    """
    from db.schema import OddsSnapshot  # noqa: PLC0415 — local to keep import light

    with SessionLocal() as s:
        upcoming = {
            row[0]
            for row in s.query(Match.id).filter(Match.is_upcoming == True).all()  # noqa: E712
            if row[0] is not None
        }
        priced = {
            row[0]
            for row in s.query(OddsSnapshot.match_id).distinct().all()
            if row[0] is not None
        }
    return sorted(upcoming | priced)


def main() -> int:
    started = datetime.now(timezone.utc)
    ensure_seeded()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    files: dict[str, dict] = {}

    # ── roster + stats cache (one fetch per session in the browser) ──────────
    players = queries.get_all_players()
    player_ids = [p["id"] for p in players]
    stats = queries.get_players_stats_cache(player_ids)
    _write(files, "players.json", {"players": players, "stats": stats})

    # ── home page payloads ───────────────────────────────────────────────────
    _write(
        files,
        "home.json",
        {
            "model_record": queries.get_model_record(30),
            "picks": queries.get_active_picks(0.0),
            "yearly": queries.get_yearly_stats().to_dict(orient="records"),
            "era": queries.get_era_performance().to_dict(orient="records"),
            "elo_history": queries.get_all_elo_history(),
        },
    )

    # ── odds / steam (the UI filters these client-side) ─────────────────────
    _write(files, "odds.json", {"odds": queries.get_current_odds()})
    _write(files, "steam.json", {"steam": queries.get_recent_steam_events(STEAM_HOURS)})

    # ── matches ──────────────────────────────────────────────────────────────
    _write(files, "matches-upcoming.json", {"matches": queries.get_upcoming_matches(UPCOMING_DAYS)})
    _write(files, "matches-recent.json", {"matches": queries.get_recent_results(RECENT_LIMIT)})
    for match_id in _priced_or_upcoming_match_ids():
        _write(
            files,
            f"matches/{match_id}.json",
            {
                "match": queries.get_match_by_id(match_id),
                "odds_history": queries.get_odds_history(match_id),
            },
        )

    # ── players ──────────────────────────────────────────────────────────────
    for player_id in player_ids:
        _write(
            files,
            f"players/{player_id}.json",
            {
                "player": queries.get_player_by_id(player_id),
                "stats": queries.get_player_stats_cache(player_id),
                "elo_history": queries.get_elo_history(player_id),
                "matches": queries.get_player_match_history(player_id, limit=PLAYER_MATCH_LIMIT),
            },
        )

    # ── head-to-head, both orientations (exact get_h2h parity, no client math)
    h2h: dict[str, dict] = {}
    for a, b in _completed_pairs():
        h2h[f"{a}|{b}"] = queries.get_h2h(a, b)
        h2h[f"{b}|{a}"] = queries.get_h2h(b, a)
    _write(files, "h2h.json", {"h2h": h2h})

    # ── tournaments ─────────────────────────────────────────────────────────
    tournaments = queries.get_all_tournaments()
    _write(files, "tournaments.json", {"tournaments": tournaments})
    for tournament in tournaments:
        tournament_id = tournament["id"]
        _write(
            files,
            f"tournaments/{tournament_id}.json",
            {
                "tournament": queries.get_tournament_by_id(tournament_id),
                "results": queries.get_tournament_results(
                    tournament_id, limit=TOURNAMENT_RESULTS_LIMIT
                ),
            },
        )

    counts = queries.table_counts()
    manifest = {
        "schema_version": 1,
        "generated_at": started.isoformat(),
        "source_revision": os.environ.get("GITHUB_SHA"),
        "counts": counts,
        "h2h_pairs": len(h2h),
        "files": files,
    }
    encoded = _dump(manifest)
    (OUTPUT_DIR / "manifest.json").write_bytes(encoded + b"\n")
    print(
        f"manifest: {len(files)} files, "
        f"{counts['players']} players, {counts['matches']} matches"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
