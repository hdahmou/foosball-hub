import unittest

from app.modules.games.elo import MARGIN_WEIGHTS, compute_new_elo, get_elo_league, starting_elo_from_peak


class EloTests(unittest.TestCase):
    def test_reset_uses_the_displayed_league_including_half_points(self):
        cases = [
            (980, "wooden", 1000),
            (1000, "wooden", 1000),
            (1049.49, "wooden", 1000),
            (1049.5, "iron", 1045),
            (1099.49, "iron", 1045),
            (1099.5, "bronze", 1095),
            (1199.49, "bronze", 1095),
            (1199.5, "silver", 1195),
            (1349.49, "silver", 1195),
            (1349.5, "gold", 1195),
            (1500, "gold", 1195),
        ]
        for peak, league, start in cases:
            with self.subTest(peak=peak):
                self.assertEqual(get_elo_league(peak), league)
                self.assertEqual(starting_elo_from_peak(peak), start)

    def test_margin_weights_match_original_curve(self):
        expected = [
            -0.9866792540926506,
            -0.295941506415351,
            -0.178507363908416,
            -0.09880679359788279,
            -0.031813366079476484,
            0.03181336607947646,
            0.09880679359788279,
            0.17850736390841596,
            0.29594150641535094,
            0.9866792540926504,
            1.5,
            1.8,
            2.1,
        ]
        for actual, reference in zip(MARGIN_WEIGHTS, expected, strict=True):
            self.assertAlmostEqual(actual, reference, places=15)

    def test_new_ratings_match_original_results(self):
        # Reference results cover bonus thresholds, loss protection and the margin cap.
        cases = [
            ((1050, 1000, 1000, 1000, 11, 10), 1064.702660190717),
            ((1000, 1000, 1000, 1000, 10, 0), 1024.9333962704632),
            ((1210, 980, 1120, 1030, 3, 10), 1198.902547243842),
            ((1150, 1100, 1400, 1350, 10, 6), 1168.367680676658),
            ((975, 1050, 1100, 1050, 0, 10), 975.0),
            ((1100, 1000, 950, 1200, 15, 0), 1126.9725530047492),
        ]
        for inputs, expected in cases:
            with self.subTest(inputs=inputs):
                self.assertAlmostEqual(compute_new_elo(*inputs), expected, places=10)


if __name__ == "__main__":
    unittest.main()
