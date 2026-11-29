"""python -m unittest sports.test_model  (bez Django)"""
import math, random, unittest
from datetime import date, timedelta
from sports.model import fit, score_matrix, choose_pick, MARKETS
from sports.settlement import parse_pick


def _pois(l, rnd):
    L, k, p = math.exp(-l), 0, 1.0
    while True:
        p *= rnd.random()
        if p < L:
            return k
        k += 1


class ModelTests(unittest.TestCase):
    def test_matrix_sums_to_one(self):
        self.assertAlmostEqual(sum(map(sum, score_matrix(1.6, 1.1))), 1.0, places=9)

    def test_recovers_strong_team_and_no_leakage(self):
        rnd = random.Random(7)
        teams = [f"T{i}" for i in range(12)]
        strength = {t: 1.0 for t in teams}
        strength["T0"] = 2.2
        ms = []
        for r in range(3):
            for i, h in enumerate(teams):
                for a in teams:
                    if h != a:
                        d = date(2026, 8, 1) + timedelta(days=r * 60 + i)
                        ms.append(dict(date=d.isoformat(), home=h, away=a,
                                       hg=_pois(1.4 * strength[h] / strength[a] ** .3, rnd),
                                       ag=_pois(1.1 * strength[a] / strength[h] ** .3, rnd)))
        m = fit(ms)
        self.assertEqual(max(m.att, key=m.att.get), "T0")
        p = m.predict("T0", "T5")
        self.assertGreater(p.markets["HOME"], 0.6)
        # mecze z dnia as_of i późniejsze nie mogą wpływać na model
        cut = date(2026, 9, 1)
        a = fit(ms, as_of=cut)
        b = fit([x for x in ms if x["date"] < cut.isoformat()], as_of=cut)
        self.assertAlmostEqual(a.att["T0"], b.att["T0"], places=9)

    def test_labels_are_settleable(self):
        for code, (label, _) in MARKETS.items():
            legs, op = parse_pick(label, "Alpha FC", "Beta FC")
            self.assertIsNotNone(legs, code)


if __name__ == "__main__":
    unittest.main()
