"""Testy rozliczania na prawdziwych typach z sportsplatform.pl (paź-lis 2026).

Uruchom:  python -m unittest sports.test_settlement
(nie wymaga Django)
"""
import unittest

from sports.settlement import extract_pick, parse_pick, settle, describe, WON, LOST

H, A = "Home Team FC", "Away Side CF"

CASES = [
    # (typ, gospodarz, gość, wynik, oczekiwany rynek, oczekiwane rozliczenie)
    ("Powyżej 2.5 gola w meczu.", H, A, (2, 0), "OVER 2.5", LOST),
    ("Powyżej 2.5 goli", H, A, (2, 2), "OVER 2.5", WON),
    ("Poniżej 2.5 goli", H, A, (1, 0), "UNDER 2.5", WON),        # strona liczyła błąd
    ("Poniżej 2.5 gola", H, A, (3, 1), "UNDER 2.5", LOST),
    ("BTTS (obie drużyny strzelą)", H, A, (1, 3), "BTTS_YES", WON),
    ("OBA DRUŻYNY STRZELĄ", H, A, (0, 0), "BTTS_YES", LOST),
    ("Obydwie drużyny strzelą bramki (BTTS)", H, A, (1, 3), "BTTS_YES", WON),
    ("BTTS - OBIE DRUŻYNY STRZELĄ GOLA", H, A, (2, 3), "BTTS_YES", WON),
    ("BTTS: NIE", H, A, (1, 0), "BTTS_NO", WON),
    ("Obie drużyny nie strzelą", H, A, (1, 1), "BTTS_NO", LOST),
    ("1X", H, A, (2, 1), "DC_1X", WON),
    ("NORWICH CITY nie przegra meczu z WATFORD (1X)", "Norwich City FC", "Watford FC", (3, 2), "DC_1X", WON),
    ("Frosinone wygrywa lub remisuje (1X)", "Frosinone Calcio", "US Cremonese", (5, 1), "DC_1X", WON),
    ("1X (wygrana LECHII lub remis)", "Lechia Gdańsk", "Lech Poznań", (0, 6), "DC_1X", LOST),
    ("1X (Charlton Athletic wygra lub zremisuje)", "Charlton Athletic FC", "Hull City AFC", (1, 3), "DC_1X", LOST),
    ("1X (wygrana lub remis 1. FC KÖLN)", "1. FC Köln", "Hamburger SV", (0, 0), "DC_1X", WON),
    ("1X (wygrana IRLANDII PÓŁNOCNEJ lub remis)", "Irlandia Północna", "Luksemburg", (1, 0), "DC_1X", WON),
    ("1X, z wysokim prawdopodobieństwem zwycięstwa LAZIO.", "SS Lazio", "Genoa CFC", (2, 1), "DC_1X", WON),
    # "1X" przypisane drużynie gości -> w praktyce X2
    ("1X (wygrana lub remis dla Atlético)", "Levante UD", "Club Atlético de Madrid", (0, 2), "DC_X2", WON),
    ("1X (wygrana lub remis dla Atlético)", "Club Atlético de Madrid", "FC Bayern München", (0, 2), "DC_1X", LOST),
    ("BELGIA WYGRA LUB ZREMISUJE (1X)", "Turcja", "Belgia", (1, 2), "DC_X2", WON),
    ("Juventus nie przegra (1X)", "Genoa", "Juventus", (2, 0), "DC_X2", LOST),
    ("WOLVERHAMPTON WANDERERS 1X", "Bristol City FC", "Wolverhampton Wanderers FC", (1, 2), "DC_X2", WON),
    ("1X dla Chelsea FC.", "Sunderland AFC", "Chelsea FC", (1, 0), "DC_X2", LOST),
    ("2X (wygrana HISZPANII lub remis)", "Czechy", "Hiszpania", (0, 2), "DC_X2", WON),
    ("X2 (wygrana SHEFFIELD UNITED lub remis)", "Charlton Athletic FC", "Sheffield United FC", (2, 1), "DC_X2", LOST),
    ("1X (Gospodarze nie przegrają)", "1. FSV Mainz 05", "SV Werder Bremen", (2, 3), "DC_1X", LOST),
    ("ISLANDIA WYGRA LUB ZREMISUJE", "Bułgaria", "Islandia", (0, 5), "DC_X2", WON),
    ("BAYER LEVERKUSEN WYGRA MEZCZY", "TSG 1899 Hoffenheim", "Bayer 04 Leverkusen", (3, 0), "AWAY_WIN", LOST),
    ("FULHAM WYGRA LUB ZREMISUJE", "Fulham FC", "Everton FC", (1, 1), "DC_1X", WON),
    ("MIDDLESBROUGH WYGRA", "Middlesbrough FC", "Derby County FC", (3, 0), "HOME_WIN", WON),
    # kombinacje AND - strona liczyła je jako trafione
    ("BTTS oraz Powyżej 2.5 goli", H, A, (1, 1), "BTTS_YES AND OVER 2.5", LOST),
    ("BTTS (obie drużyny strzelą) oraz Powyżej 2.5 goli", H, A, (3, 0), "BTTS_YES AND OVER 2.5", LOST),
    ("BTTS oraz Powyżej 2.5 goli", H, A, (0, 3), "BTTS_YES AND OVER 2.5", LOST),
    ("1X, Powyżej 2.5 goli", H, A, (0, 0), "DC_1X AND OVER 2.5", LOST),
    ("BTTS oraz powyżej 2.5 goli", H, A, (2, 4), "BTTS_YES AND OVER 2.5", WON),
    ("1X oraz Powyżej 2.5 gola", H, A, (2, 1), "DC_1X AND OVER 2.5", WON),
    ("Powyżej 2.5 gola oraz BTTS", H, A, (3, 1), "OVER 2.5 AND BTTS_YES", WON),
    ("1X oraz BTTS", H, A, (2, 1), "DC_1X AND BTTS_YES", WON),
    ("Real Madrid wygra mecz, a łączna liczba goli wyniesie powyżej 2.5.",
     "Getafe CF", "Real Madrid CF", (0, 3), "AWAY_WIN AND OVER 2.5", WON),
    ("Troyes lub remis i poniżej 4.5 goli", "ES Troyes AC", "Le Havre AC", (3, 1), "DC_1X AND UNDER 4.5", WON),
    # kombinacje OR
    ("1X lub Powyżej 2.5 goli", H, A, (1, 0), "DC_1X OR OVER 2.5", WON),
    ("1X lub BTTS", H, A, (0, 2), "DC_1X OR BTTS_YES", LOST),
    ("BTTS lub 1X", H, A, (4, 3), "BTTS_YES OR DC_1X", WON),
    # gole jednej drużyny
    ("Frosinone z większym prawdopodobieństwem strzeli więcej niż 1.5 gola w meczu.",
     "Frosinone Calcio", "Spezia Calcio", (2, 0), "TEAM_OVER[H] 1.5", WON),
]


class SettlementTests(unittest.TestCase):
    def test_real_picks(self):
        for pick, home, away, (h, a), want_desc, want in CASES:
            with self.subTest(pick=pick):
                legs, op = parse_pick(pick, home, away)
                self.assertEqual(describe(legs, op), want_desc)
                self.assertEqual(settle(legs, op, h, a), want)

    def test_unclear_pick_is_not_settled(self):
        self.assertEqual(parse_pick("Wygra lepsza drużyna", H, A), (None, None))
        self.assertEqual(parse_pick("Ciekawy mecz", H, A), (None, None))

    def test_extract_pick(self):
        txt = "Wstęp...\nPrognoza i Wnioski Algorytmu: bla\nPROGNOZA: Powyżej 2.5 gola\n"
        self.assertEqual(extract_pick(txt), "Powyżej 2.5 gola")
        txt2 = "...\n--- AKTUALIZACJA:\nPROGNOZA: 1X\n...\nPROGNOZA: **BTTS**"
        self.assertEqual(extract_pick(txt2), "BTTS")
        self.assertIsNone(extract_pick("brak typu"))


if __name__ == "__main__":
    unittest.main()
