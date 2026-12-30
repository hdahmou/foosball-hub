"""Pure view builders for the redesigned page-scoped web endpoints."""

from __future__ import annotations

from collections import Counter
from itertools import chain
from typing import Any

from app.modules.games.elo import DEFAULT_ELO, get_elo_league
from app.modules.games.role_metrics import combine_role_usages
from app.web_ui.analytics import (
    build_duo_chemistry,
    build_opponent_network,
    compute_biggest_deficit,
    game_result,
    game_type_key,
)
from app.web_ui.presenters import as_int, player_id, safe_datetime


HOME_LATEST_GAMES_LIMIT = 5
ELO_MOVERS_PLAY_DAYS = 5
ELO_MOVERS_GROUP_SIZE = 3


def compute_season_elo_deltas(
    games: list[dict[str, Any]],
    starting_elos: dict[int, float],
) -> dict[int, dict[int, float]]:
    """Compute {game_id: {player_id: elo_delta}} by walking season games chronologically."""
    previous_elo: dict[int, float] = {
        pid: float(elo) for pid, elo in starting_elos.items()
    }
    deltas: dict[int, dict[int, float]] = {}

    for game in reversed(games):
        gid = as_int(game.get("game_id"))
        game_deltas: dict[int, float] = {}
        for participant in chain(game.get("red_team") or [], game.get("blue_team") or []):
            elo_after = participant.get("elo_score")
            if elo_after is None:
                continue
            pid = player_id(participant)
            before = previous_elo.get(pid, float(DEFAULT_ELO))
            after = float(elo_after)
            game_deltas[pid] = round(after - before, 2)
            previous_elo[pid] = after
        deltas[gid] = game_deltas

    return deltas


def serialize_game_row(
    game: dict[str, Any],
    *,
    score_progression: list[dict[str, int]] | None = None,
    elo_deltas: dict[int, float] | None = None,
    viewer_id: int | None = None,
    viewer_is_competitive: bool = False,
    viewer_goals: int | None = None,
) -> dict[str, Any]:
    """Uniform game card payload shared across Home, Games, Duos records, and Admin."""
    gid = as_int(game.get("game_id"))
    deltas = elo_deltas or {}

    def _serialize_team(members: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows = []
        for member in members:
            pid = player_id(member)
            is_comp = member.get("elo_score") is not None
            rows.append({
                "player_id": pid,
                "username": member.get("username"),
                "initial_position": member.get("initial_position"),
                "elo_score": member.get("elo_score") if is_comp else None,
                "elo_delta": deltas.get(pid) if is_comp else None,
            })
        return rows

    red_team = _serialize_team(game.get("red_team") or [])
    blue_team = _serialize_team(game.get("blue_team") or [])
    red_score, blue_score, winner = game_result(game)

    viewer_elo_delta = None
    if viewer_id is not None and viewer_is_competitive:
        viewer_elo_delta = deltas.get(viewer_id)

    payload: dict[str, Any] = {
        "game_id": gid,
        "date": safe_datetime(game.get("date")).isoformat(),
        "game_type": game_type_key(game.get("game_type")),
        "red_score": red_score,
        "blue_score": blue_score,
        "winner": winner,
        "duration_seconds": as_int(game.get("duration_seconds")),
        "red_team": red_team,
        "blue_team": blue_team,
        "viewer_elo_delta": viewer_elo_delta,
    }
    if score_progression is not None:
        payload["score_progression"] = score_progression
    if viewer_goals is not None:
        payload["viewer_goals"] = viewer_goals
    return payload


def build_home_private_view(
    *,
    user: dict[str, Any],
    games: list[dict[str, Any]],
    competitive_players: list[dict[str, Any]],
    starting_elos: dict[int, float],
    has_previous_season: bool,
) -> dict[str, Any]:
    """Build signed-in Home sections: personal summary, latest games, and 5-day ELO movers."""
    uid = int(user["id"])
    is_competitive = bool(user.get("is_competitive"))
    deltas_by_game = compute_season_elo_deltas(games, starting_elos)

    # Walk user's games chronologically.
    user_results: list[str] = []
    user_decided_games: list[dict[str, Any]] = []
    user_elo_points: list[float] = []
    user_role_usages: list[dict[str, Any]] = []
    user_games: list[dict[str, Any]] = []

    for game in reversed(games):
        red_ids = {player_id(p) for p in game.get("red_team") or []}
        blue_ids = {player_id(p) for p in game.get("blue_team") or []}
        if uid not in red_ids and uid not in blue_ids:
            continue
        user_games.append(game)
        side = "red" if uid in red_ids else "blue"
        _, _, winner = game_result(game)
        if winner != "draw":
            user_results.append("W" if winner == side else "L")
            user_decided_games.append(game)
        participant = next(
            p for p in game.get(f"{side}_team") or [] if player_id(p) == uid
        )
        if participant.get("elo_score") is not None:
            user_elo_points.append(float(participant["elo_score"]))
        if participant.get("role_usage") is not None:
            user_role_usages.append(participant["role_usage"])

    last_10 = user_results[-10:]
    last_10_wins = sum(1 for r in last_10 if r == "W")
    last_10_losses = sum(1 for r in last_10 if r == "L")
    # The game behind each result, in the same order
    last_10_games = [
        serialize_game_row(
            game,
            elo_deltas=deltas_by_game.get(as_int(game.get("game_id"))),
            viewer_id=uid,
            viewer_is_competitive=is_competitive,
        )
        for game in user_decided_games[-10:]
    ]

    if is_competitive:
        starting_elo = float(starting_elos.get(uid, DEFAULT_ELO))
        ranked_ids = [player_id(p) for p in competitive_players]
        rank = ranked_ids.index(uid) + 1 if uid in ranked_ids else None
        current_elo = user_elo_points[-1] if user_elo_points else starting_elo
        elo_sparkline = [starting_elo, *user_elo_points] if user_elo_points else []
        peak_elo = max(elo_sparkline) if elo_sparkline else starting_elo

        player_ahead = None
        if rank is not None and rank > 1:
            ahead = competitive_players[rank - 2]
            ahead_elo = float(ahead["elo_score"])
            player_ahead = {
                "player_id": player_id(ahead),
                "username": ahead["username"],
                "elo_gap": round(ahead_elo - current_elo, 2),
            }

        starting_source = (
            "previous_season"
            if has_previous_season and starting_elo != DEFAULT_ELO
            else "default"
        )
        personal: dict[str, Any] = {
            "is_competitive": True,
            "rank": rank,
            "ranked_player_count": len(ranked_ids),
            "player_ahead": player_ahead,
            "current_elo": current_elo,
            "starting_elo": starting_elo,
            "starting_elo_source": starting_source,
            "peak_elo": peak_elo,
            "league": get_elo_league(current_elo),
            "elo_sparkline": elo_sparkline,
            "games_played": len(user_games),
            "last_10_results": last_10,
            "last_10_games": last_10_games,
            "last_10_wins": last_10_wins,
            "last_10_losses": last_10_losses,
        }
        elo_movers = _build_elo_movers(
            games=games,
            competitive_players=competitive_players,
            deltas_by_game=deltas_by_game,
            viewer=user,
        )
    else:
        combined_role = combine_role_usages(user_role_usages)
        dominant_role = None
        dominant_share = None
        if user_games:
            if combined_role["attack_share"] >= combined_role["defense_share"]:
                dominant_role = "attack"
                dominant_share = combined_role["attack_share"]
            else:
                dominant_role = "defense"
                dominant_share = combined_role["defense_share"]
        last_game_date = (
            safe_datetime(user_games[-1].get("date")).isoformat()
            if user_games
            else None
        )
        personal = {
            "is_competitive": False,
            "games_played": len(user_games),
            "last_game_date": last_game_date,
            "dominant_role": dominant_role,
            "dominant_role_share": dominant_share,
            "last_10_results": last_10,
            "last_10_games": last_10_games,
            "last_10_wins": last_10_wins,
            "last_10_losses": last_10_losses,
        }
        elo_movers = None

    latest_all = [
        serialize_game_row(
            game,
            elo_deltas=deltas_by_game.get(as_int(game.get("game_id"))),
            viewer_id=uid,
            viewer_is_competitive=is_competitive,
        )
        for game in games[:HOME_LATEST_GAMES_LIMIT]
    ]
    latest_mine = [
        serialize_game_row(
            game,
            elo_deltas=deltas_by_game.get(as_int(game.get("game_id"))),
            viewer_id=uid,
            viewer_is_competitive=is_competitive,
        )
        for game in reversed(user_games[-HOME_LATEST_GAMES_LIMIT:])
    ]

    return {
        "personal": personal,
        "latest_games": {
            "all": latest_all,
            "mine": latest_mine,
            "has_more": {
                "all": len(games) > len(latest_all),
                "mine": len(user_games) > len(latest_mine),
            },
        },
        "elo_movers": elo_movers,
    }


def _build_elo_movers(
    *,
    games: list[dict[str, Any]],
    competitive_players: list[dict[str, Any]],
    deltas_by_game: dict[int, dict[int, float]],
    viewer: dict[str, Any],
) -> dict[str, Any]:
    """Compute biggest ELO gains and drops over the last 5 distinct calendar play days."""
    distinct_days = sorted(
        {safe_datetime(game.get("date")).date().isoformat() for game in games},
        reverse=True,
    )
    window_days = set(distinct_days[:ELO_MOVERS_PLAY_DAYS])
    active_competitive = {
        player_id(p): str(p["username"]) for p in competitive_players
    }

    delta_totals: dict[int, float] = {}
    game_counts: Counter[int] = Counter()

    for game in games:
        if safe_datetime(game.get("date")).date().isoformat() not in window_days:
            continue
        gid = as_int(game.get("game_id"))
        for pid, delta in (deltas_by_game.get(gid) or {}).items():
            if pid not in active_competitive:
                continue
            delta_totals[pid] = delta_totals.get(pid, 0.0) + delta
            game_counts[pid] += 1

    entries = [
        {
            "player_id": pid,
            "username": active_competitive[pid],
            "elo_delta": round(total, 2),
            "games_in_window": game_counts[pid],
        }
        for pid, total in delta_totals.items()
    ]

    gains = sorted(
        (row for row in entries if row["elo_delta"] > 0),
        key=lambda row: (-row["elo_delta"], -row["games_in_window"], row["username"].lower()),
    )[:ELO_MOVERS_GROUP_SIZE]

    drops = sorted(
        (row for row in entries if row["elo_delta"] < 0),
        key=lambda row: (row["elo_delta"], -row["games_in_window"], row["username"].lower()),
    )[:ELO_MOVERS_GROUP_SIZE]

    shown_ids = {row["player_id"] for row in chain(gains, drops)}
    viewer_id = int(viewer["id"])
    current_user = None
    if viewer_id not in shown_ids:
        current_user = {
            "player_id": viewer_id,
            "username": str(viewer["username"]),
            "elo_delta": round(delta_totals.get(viewer_id, 0.0), 2),
            "games_in_window": game_counts.get(viewer_id, 0),
        }

    return {
        "window_play_days": len(window_days),
        "biggest_gains": gains,
        "biggest_drops": drops,
        "current_user": current_user,
    }


def build_ranking_view(
    *,
    games: list[dict[str, Any]],
    competitive_players: list[dict[str, Any]],
    starting_elos: dict[int, float],
) -> dict[str, Any]:
    """Build Ranking leaderboard rows and daily rank-over-time bump chart series."""
    active_competitive = {
        player_id(p): str(p["username"]) for p in competitive_players
    }
    deltas_by_game = compute_season_elo_deltas(games, starting_elos)

    # Walk chronologically to build per-player season records and daily snapshots.
    player_stats: dict[int, dict[str, Any]] = {
        pid: {"games": 0, "wins": 0, "results": []}
        for pid in active_competitive
    }
    current_elos: dict[int, float] = {}
    games_by_day: dict[str, list[dict[str, Any]]] = {}

    for game in reversed(games):
        day = safe_datetime(game.get("date")).date().isoformat()
        games_by_day.setdefault(day, []).append(game)

    rank_over_time: list[dict[str, Any]] = []
    previous_ranks: dict[int, int] = {}

    for day in sorted(games_by_day):
        day_deltas: dict[int, float] = {}
        day_results: dict[int, list[str]] = {}

        for game in games_by_day[day]:
            gid = as_int(game.get("game_id"))
            _, _, winner = game_result(game)
            game_deltas = deltas_by_game.get(gid) or {}

            for side in ("red", "blue"):
                for participant in game.get(f"{side}_team") or []:
                    pid = player_id(participant)
                    if pid not in active_competitive:
                        continue
                    elo_after = participant.get("elo_score")
                    if elo_after is not None:
                        current_elos[pid] = float(elo_after)
                    if pid in game_deltas:
                        day_deltas[pid] = day_deltas.get(pid, 0.0) + game_deltas[pid]

                    player_stats[pid]["games"] += 1
                    if winner != "draw":
                        mark = "W" if winner == side else "L"
                        player_stats[pid]["wins"] += int(mark == "W")
                        player_stats[pid]["results"].append(mark)
                        day_results.setdefault(pid, []).append(mark)

        ranked_today = sorted(
            current_elos,
            key=lambda pid: (-current_elos[pid], active_competitive[pid].lower(), pid),
        )
        standings = []
        new_ranks: dict[int, int] = {}
        for rank_idx, pid in enumerate(ranked_today, start=1):
            new_ranks[pid] = rank_idx
            standings.append({
                "player_id": pid,
                "rank": rank_idx,
                "prev_rank": previous_ranks.get(pid),
                "elo_after": current_elos[pid],
                "daily_elo_delta": round(day_deltas.get(pid, 0.0), 2),
                "results": day_results.get(pid, []),
            })
        previous_ranks = new_ranks
        rank_over_time.append({"date": day, "standings": standings})

    players_table = []
    for rank_idx, row in enumerate(competitive_players, start=1):
        pid = player_id(row)
        elo_score = float(row["elo_score"])
        stats = player_stats[pid]
        played = stats["games"]
        wins = stats["wins"]
        players_table.append({
            "rank": rank_idx,
            "player_id": pid,
            "username": str(row["username"]),
            "elo_score": elo_score,
            "league": get_elo_league(elo_score),
            "games": played,
            "wins": wins,
            "win_rate": wins / played if played else None,
            "last_5_results": stats["results"][-5:],
        })

    return {
        "players": players_table,
        "rank_over_time": rank_over_time,
    }


def build_duos_view(
    *,
    games: list[dict[str, Any]],
    progressions_by_game_id: dict[int, list[dict[str, int]]],
    elo_deltas_by_game_id: dict[int, dict[int, float]],
    viewer_id: int | None = None,
    viewer_is_competitive: bool = False,
) -> dict[str, Any]:
    """Build Duos page payload: season players, Together/Against matrices, and Records."""
    play_counts: Counter[int] = Counter()
    names: dict[int, str] = {}
    for game in games:
        for participant in chain(game.get("red_team") or [], game.get("blue_team") or []):
            pid = player_id(participant)
            if pid:
                play_counts[pid] += 1
                names[pid] = str(participant.get("username") or f"Player {pid}")

    season_players = [
        {"player_id": pid, "username": names[pid], "games": count}
        for pid, count in sorted(
            play_counts.items(),
            key=lambda item: (-item[1], names[item[0]].lower(), item[0]),
        )
    ]

    records = _build_duos_records(
        games=games,
        progressions_by_game_id=progressions_by_game_id,
        elo_deltas_by_game_id=elo_deltas_by_game_id,
        viewer_id=viewer_id,
        viewer_is_competitive=viewer_is_competitive,
    )

    together = build_duo_chemistry(games)
    against = build_opponent_network(games)
    if not viewer_is_competitive:
        # Who wins with whom is for competitive players: the others only get how often pairs played.
        together = [_pair_games(row) for row in together]
        against = [_pair_games(row) for row in against]
        records["longest_winning_streak"] = None

    return {
        "players": season_players,
        "shows_wins": viewer_is_competitive,
        "together": together,
        "against": against,
        "records": records,
    }


def _pair_games(row: dict[str, Any]) -> dict[str, Any]:
    return {"player_ids": row["player_ids"], "games": row["games"]}


def _build_duos_records(
    *,
    games: list[dict[str, Any]],
    progressions_by_game_id: dict[int, list[dict[str, int]]],
    elo_deltas_by_game_id: dict[int, dict[int, float]],
    viewer_id: int | None,
    viewer_is_competitive: bool,
) -> dict[str, Any]:
    if not games:
        return {
            "longest_winning_streak": None,
            "biggest_win": None,
            "biggest_comeback": None,
            "fastest_game": None,
            "longest_game": None,
        }

    # 1. Longest winning streak for a duo (walking chronologically).
    running: dict[tuple[int, int], dict[str, Any]] = {}
    best_streak: dict[str, Any] | None = None
    best_streak_key: tuple[int, int] | None = None

    for game in reversed(games):
        _, _, winner = game_result(game)
        game_day = safe_datetime(game.get("date")).date().isoformat()
        for side in ("red", "blue"):
            team = game.get(f"{side}_team") or []
            if len(team) != 2:
                continue
            p1, p2 = team
            key = tuple(sorted((player_id(p1), player_id(p2))))
            if winner == side:
                state = running.get(key)
                if state is None:
                    state = {
                        "players": [
                            {"id": player_id(p1), "username": p1.get("username")},
                            {"id": player_id(p2), "username": p2.get("username")},
                        ],
                        "streak_length": 0,
                        "start_date": game_day,
                        "end_date": game_day,
                        "ended_by_loss": False,
                    }
                    running[key] = state
                state["streak_length"] += 1
                state["end_date"] = game_day
                if best_streak is None or state["streak_length"] > best_streak["streak_length"]:
                    best_streak = dict(state)
                    best_streak_key = key
            else:
                broken = running.pop(key, None)
                if (
                    broken is not None
                    and best_streak is not None
                    and key == best_streak_key
                    and broken["streak_length"] == best_streak["streak_length"]
                    and broken["start_date"] == best_streak["start_date"]
                ):
                    best_streak["ended_by_loss"] = True

    def _serialize_record_game(game: dict[str, Any]) -> dict[str, Any]:
        gid = as_int(game.get("game_id"))
        return serialize_game_row(
            game,
            elo_deltas=elo_deltas_by_game_id.get(gid),
            viewer_id=viewer_id,
            viewer_is_competitive=viewer_is_competitive,
        )

    # 2. Biggest win, fastest game, longest game, biggest comeback.
    biggest_win_game: dict[str, Any] | None = None
    biggest_margin = -1
    fastest_game: dict[str, Any] | None = None
    longest_game: dict[str, Any] | None = None
    biggest_comeback: dict[str, Any] | None = None

    for game in games:
        gid = as_int(game.get("game_id"))
        red_score, blue_score, winner = game_result(game)
        margin = abs(red_score - blue_score)
        duration = as_int(game.get("duration_seconds"))

        if winner != "draw" and margin > biggest_margin:
            biggest_margin = margin
            biggest_win_game = game

        if duration > 0:
            if fastest_game is None or duration < as_int(fastest_game.get("duration_seconds")):
                fastest_game = game
            if longest_game is None or duration > as_int(longest_game.get("duration_seconds")):
                longest_game = game

        deficit_info = compute_biggest_deficit(
            progressions_by_game_id.get(gid, []),
            winner,
        )
        if deficit_info is not None and (
            biggest_comeback is None or deficit_info["deficit"] > biggest_comeback["deficit"]
        ):
            biggest_comeback = {
                "deficit": deficit_info["deficit"],
                "from_winner_score": deficit_info["winner_score"],
                "from_loser_score": deficit_info["loser_score"],
                "game": _serialize_record_game(game),
            }

    return {
        "longest_winning_streak": best_streak,
        "biggest_win": (
            {"margin": biggest_margin, "game": _serialize_record_game(biggest_win_game)}
            if biggest_win_game is not None
            else None
        ),
        "biggest_comeback": biggest_comeback,
        "fastest_game": _serialize_record_game(fastest_game) if fastest_game is not None else None,
        "longest_game": _serialize_record_game(longest_game) if longest_game is not None else None,
    }
