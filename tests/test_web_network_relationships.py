import unittest

from app.web_ui.analytics import best_balanced_split, build_duo_chemistry, build_opponent_network


class WebNetworkRelationshipTests(unittest.TestCase):
    def test_balanced_split_ranks_three_unique_pairings_with_unrated_players(self):
        split = best_balanced_split([
            {"id": 4, "elo_score": 1100},
            {"id": 2, "elo_score": 1050},
            {"id": 1, "elo_score": 1150},
            {"id": 3, "elo_score": None},
        ])

        self.assertEqual(split["difference"], 0)
        self.assertEqual([row["red_ids"] for row in split["alternatives"]], [[1, 3], [1, 2], [1, 4]])
        self.assertEqual([player["id"] for player in split["blue_team"]], [4, 2])

    def test_duo_chemistry_counts_same_side_games_only(self):
        rows = build_duo_chemistry(_sample_games())

        alice_bob = _row_for(rows, 1, 2)
        alice_chloe = _row_for(rows, 1, 3)
        bob_dana = _row_for(rows, 2, 4)

        self.assertEqual(alice_bob["games"], 1)
        self.assertEqual(alice_bob["wins"], 1)
        self.assertEqual(alice_chloe["games"], 1)
        self.assertEqual(alice_chloe["wins"], 0)
        self.assertEqual(bob_dana["games"], 1)
        self.assertEqual(bob_dana["wins"], 1)

    def test_opponent_network_counts_cross_side_games_and_wins(self):
        rows = build_opponent_network(_sample_games())

        alice_bob = _row_for(rows, 1, 2)
        chloe_dana = _row_for(rows, 3, 4)

        self.assertEqual(alice_bob["games"], 2)
        self.assertEqual(alice_bob["wins_by_player"], {"1": 0, "2": 1})
        self.assertEqual(chloe_dana["games"], 2)
        self.assertEqual(chloe_dana["wins_by_player"], {"3": 0, "4": 1})

    def test_opponent_network_counts_draws_without_wins(self):
        rows = build_opponent_network([_game(
            red_team=[_player(1, "Alice"), _player(4, "Dana")],
            blue_team=[_player(2, "Bob"), _player(3, "Chloe")],
            red_score=5,
            blue_score=5,
        )])

        alice_bob = _row_for(rows, 1, 2)

        self.assertEqual(alice_bob["games"], 1)
        self.assertEqual(alice_bob["wins_by_player"], {"1": 0, "2": 0})


def _sample_games():
    return [
        _game(
            red_team=[_player(1, "Alice"), _player(2, "Bob")],
            blue_team=[_player(3, "Chloe"), _player(4, "Dana")],
            red_score=10,
            blue_score=8,
        ),
        _game(
            red_team=[_player(1, "Alice"), _player(3, "Chloe")],
            blue_team=[_player(2, "Bob"), _player(4, "Dana")],
            red_score=6,
            blue_score=10,
        ),
        _game(
            red_team=[_player(1, "Alice"), _player(4, "Dana")],
            blue_team=[_player(2, "Bob"), _player(3, "Chloe")],
            red_score=5,
            blue_score=5,
        ),
    ]


def _game(red_team, blue_team, red_score, blue_score):
    return {
        "red_team": red_team,
        "blue_team": blue_team,
        "red_score": red_score,
        "blue_score": blue_score,
    }


def _player(player_id, username):
    return {"id": player_id, "username": username}


def _row_for(rows, first_id, second_id):
    key = sorted([first_id, second_id])
    for row in rows:
        if row["player_ids"] == key:
            return row
    raise AssertionError(f"Missing row for {first_id}, {second_id}")


if __name__ == "__main__":
    unittest.main()
