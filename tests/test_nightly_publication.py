"""Nightly fixtures and two-sided prices survive a historical reseed."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from db import seed_real
from db.schema import Base, Match, OddsSnapshot, Player, Tournament
from scrapers import odds_api
from scripts.export_best_bets import get_bets

NOW = datetime(2026, 12, 21, 10)


def _utc(value):
    return value.replace(tzinfo=timezone.utc).isoformat()


def _tournament(s, player1_id, player2_id, tournament_id):
    a = Player(id=player1_id, name="Alice Test", elo=1800)
    b = Player(id=player2_id, name="Bob Test", elo=1500)
    tournament = Tournament(
        id=tournament_id, name="World Championship", tournament_type="world_championship"
    )
    s.add_all([a, b, tournament])
    s.flush()
    return tournament, a, b


def test_reseed_remaps_future_fixture_and_quote_ids_but_not_started_rows(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    sessions = sessionmaker(engine)
    monkeypatch.setattr(seed_real, "engine", engine)
    monkeypatch.setattr(seed_real, "SessionLocal", sessions)
    Base.metadata.create_all(engine)
    with sessions.begin() as s:
        tournament, a, b = _tournament(s, 9, 7, 12)
        for when in (NOW - timedelta(hours=1), NOW + timedelta(hours=2)):
            match = Match(
                tournament_id=tournament.id, player1_id=a.id, player2_id=b.id,
                match_date=when, is_upcoming=True,
            )
            s.add(match)
            s.flush()
            s.add(OddsSnapshot(
                match_id=match.id, snapshot_time=NOW - timedelta(hours=2),
                p1_odds=-110, p2_odds=-110, book="Selected Book",
            ))

    cache = seed_real._capture_future_matches(NOW)
    assert len(cache) == 1

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with sessions.begin() as s:
        tournament, a, b = _tournament(s, 2, 1, 3)
        seed_real._restore_future_matches(
            s, cache, {a.name: a.id, b.name: b.id},
            {tournament.tournament_type: tournament.id},
        )
    with sessions() as s:
        match = s.query(Match).one()
        assert (match.player1_id, match.player2_id, match.tournament_id) == (2, 1, 3)
        coverage = {}
        pick, = get_bets(s, now=NOW, coverage=coverage)
        assert pick["quote_timestamp"] == _utc(NOW - timedelta(hours=2))
        assert pick["bookmaker"] == "Selected Book"
        assert coverage == {"upcoming_match_count": 1, "priced_match_count": 1}
        match.odds_snapshots[0].snapshot_time = NOW - timedelta(hours=31)
        assert not get_bets(s, now=NOW, coverage=coverage)
        assert coverage == {"upcoming_match_count": 1, "priced_match_count": 0}


def test_price_lookup_uses_only_the_selected_books(monkeypatch):
    monkeypatch.setattr(odds_api, "ODDS_API_IO_KEY", "fixture-key")
    def response(path, params):
        if path == "bookmakers/selected":
            return SimpleNamespace(status_code=200, json=lambda: {"bookmakers": ["Unibet"]})
        assert params == {"eventIds": "1", "bookmakers": "Unibet", "markets": "ML"}
        return SimpleNamespace(status_code=200, json=lambda: [
            {"id": 1, "bookmakers": {"Unibet": [
                {"name": "ML", "odds": [{"home": "1.80", "away": "2.10"}]}
            ]}},
        ])
    get = Mock(side_effect=response)
    monkeypatch.setattr(odds_api, "_get", get)
    today = datetime.now(timezone.utc)
    result, = odds_api.fetch_darts_odds([
        {"id": 1, "home": "Alice Test", "away": "Bob Test",
         "date": (today + timedelta(hours=2)).isoformat()},
        {"id": 2, "home": "Alice Test", "away": "Bob Test",
         "date": (today - timedelta(hours=2)).isoformat()},
    ])
    assert result["event_id"] == "1"
    assert result["book"] == "Unibet"
    assert (result["p1_odds"], result["p2_odds"]) == (-125, 110)
    assert datetime.fromisoformat(result["fetched_at"]) >= today
    assert get.call_count == 2


def test_no_selected_books_uses_no_price_requests(monkeypatch):
    monkeypatch.setattr(odds_api, "ODDS_API_IO_KEY", "fixture-key")
    get = Mock(return_value=SimpleNamespace(status_code=200, json=lambda: {"bookmakers": []}))
    monkeypatch.setattr(odds_api, "_get", get)
    assert odds_api.fetch_darts_odds([{
        "id": 1, "home": "Alice Test", "away": "Bob Test",
        "date": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
    }]) == []
    get.assert_called_once_with("bookmakers/selected", {})
