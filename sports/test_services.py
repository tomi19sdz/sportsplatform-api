"""
Testy wzorców projektowych: Singleton i Dependency Injection.

Uruchom (nie wymaga internetu, kluczy API ani bazy danych):
    python -m unittest sports.test_services -v

Testy DI pokazują główną zaletę wstrzykiwania zależności: AnalysisService
działa z ATRAPAMI (FakeTextGenerator, FakeNews) zamiast prawdziwego OpenAI
i Tavily, więc całą jego logikę można sprawdzić lokalnie.
"""
import json
import random
import tempfile
import threading
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from sports.services.analysis import AnalysisService
from sports.services.clients import OpenAIClientProvider
from sports.services.container import Container, get_container
from sports.services.providers import OpenAITextGenerator, PoissonPredictionProvider
from sports.services.season_data import SeasonDataStore
from sports.services.singleton import SingletonMeta

ODPOWIEDZ_GPT = """START_THINKING analiza robocza END_THINKING
Wstęp i Obraz Meczu: tekst analizy.
PROGNOZA: Powyżej 2.5 gola
[DANE_SYSTEMU]
PEWNOSC: 81
IS_VALUE: True
VALUE_PROCENT: 12.5
TYP: Powyżej 2.5 gola
[/DANE_SYSTEMU]"""


# ----------------------------------------------------------------- atrapy (fake)

class FakeTextGenerator:
    """Atrapa generatora tekstu: zwraca zaplanowane odpowiedzi i zapisuje wywołania."""

    def __init__(self, odpowiedzi):
        self.odpowiedzi = list(odpowiedzi)
        self.wywolania = []

    def generate(self, system_prompt, user_prompt, temperature, max_tokens):
        self.wywolania.append(dict(user=user_prompt, temperature=temperature))
        odp = self.odpowiedzi.pop(0)
        if isinstance(odp, Exception):
            raise odp
        return odp


class FakeNews:
    def __init__(self, tekst="- Kontuzja napastnika gospodarzy"):
        self.tekst = tekst
        self.zapytania = []

    def fetch(self, match_name):
        self.zapytania.append(match_name)
        return self.tekst


def fake_dane_modelu(market="HOME", prob=0.74, hot=True):
    mk = {"HOME": 0.74, "DRAW": 0.16, "AWAY": 0.10, "OVER_2_5": 0.61, "BTTS_YES": 0.48,
          "DC_1X": 0.90, "DC_X2": 0.26}
    p = SimpleNamespace(home="Arsenal FC", away="Chelsea FC", lam_home=2.1, lam_away=0.9, markets=mk)
    pick = SimpleNamespace(market=market, prob=prob, label="Wygrana gospodarzy (1)")
    return {"prediction": p, "pick": pick, "hot": hot}


# ----------------------------------------------------------------- Singleton

class SingletonTests(unittest.TestCase):
    def setUp(self):
        SingletonMeta.reset()

    def test_jedna_instancja(self):
        self.assertIs(SeasonDataStore(), SeasonDataStore())
        self.assertIs(OpenAIClientProvider(), OpenAIClientProvider())
        self.assertIs(get_container(), Container())

    def test_rozne_klasy_maja_osobne_instancje(self):
        self.assertIsNot(SeasonDataStore(), OpenAIClientProvider())

    def test_bezpieczny_watkowo(self):
        wyniki = []
        start = threading.Barrier(20)

        def utworz():
            start.wait()
            wyniki.append(SeasonDataStore())

        watki = [threading.Thread(target=utworz) for _ in range(20)]
        for w in watki:
            w.start()
        for w in watki:
            w.join()
        self.assertEqual(len({id(x) for x in wyniki}), 1)

    def test_klient_openai_tworzony_raz(self):
        provider = OpenAIClientProvider()
        provider._client = object()          # udajemy utworzonego klienta
        provider.configure(None)              # ten sam (brak) klucz - klient zostaje
        self.assertIsNotNone(provider._client)
        provider.configure("nowy-klucz")      # zmiana klucza - nowy klient przy get()
        self.assertIsNone(provider._client)

    def test_cache_odswieza_sie_po_zmianie_pliku(self):
        with tempfile.TemporaryDirectory() as d:
            store = SeasonDataStore(Path(d))
            plik = Path(d) / "PL.json"
            plik.write_text(json.dumps({"fetched": 0, "matches": [{"a": 1}]}))
            self.assertEqual(len(store.matches("PL")), 1)
            plik.write_text(json.dumps({"fetched": 0, "matches": [{"a": 1}, {"a": 2}]}))
            import os
            os.utime(plik, (plik.stat().st_atime, plik.stat().st_mtime + 5))
            self.assertEqual(len(store.matches("PL")), 2)


# ----------------------------------------------------------------- Dependency Injection

class AnalysisServiceDITests(unittest.TestCase):
    def test_analiza_bez_modelu(self):
        gen, news = FakeTextGenerator([(ODPOWIEDZ_GPT, "stop")]), FakeNews()
        wynik = AnalysisService(gen, news, sleep=lambda s: None).generate("A vs B w lidze X")
        self.assertEqual(wynik["pewnosc"], 81)
        self.assertFalse(wynik["is_valuebet"])               # HOT nadaje tylko model
        self.assertNotIn("[DANE_SYSTEMU]", wynik["tekst"])
        self.assertNotIn("START_THINKING", wynik["tekst"])
        self.assertEqual(news.zapytania, ["A vs B w lidze X"])
        self.assertIn("Kontuzja napastnika", gen.wywolania[0]["user"])  # dane z news trafiły do promptu
        self.assertEqual(gen.wywolania[0]["temperature"], 0.65)

    def test_model_nadpisuje_wniosek_gpt(self):
        gen = FakeTextGenerator([(ODPOWIEDZ_GPT, "stop")])
        wynik = AnalysisService(gen, FakeNews(), sleep=lambda s: None).generate(
            "Arsenal FC vs Chelsea FC", dane_modelu=fake_dane_modelu())
        self.assertTrue(wynik["tekst"].endswith("PROGNOZA: Arsenal FC wygra mecz"))
        self.assertEqual(wynik["tekst"].count("PROGNOZA:"), 1)     # linia od GPT usunięta
        self.assertEqual(wynik["pewnosc"], 74)
        self.assertTrue(wynik["is_valuebet"])
        self.assertIn("WYNIKI NASZEGO MODELU", gen.wywolania[0]["user"])
        self.assertEqual(gen.wywolania[0]["temperature"], 0.5)

    def test_ponawia_ucieta_odpowiedz(self):
        gen = FakeTextGenerator([("ucięte...", "length"), (ODPOWIEDZ_GPT, "stop")])
        wynik = AnalysisService(gen, FakeNews(), sleep=lambda s: None).generate("A vs B")
        self.assertEqual(len(gen.wywolania), 2)
        self.assertEqual(wynik["pewnosc"], 81)

    def test_blad_po_wszystkich_probach(self):
        czekanie = []
        gen = FakeTextGenerator([RuntimeError("timeout")] * 3)
        wynik = AnalysisService(gen, FakeNews(), sleep=czekanie.append).generate("A vs B")
        self.assertIn("Wystąpił błąd komunikacji", wynik["tekst"])
        self.assertEqual(czekanie, [2, 2])                    # wstrzyknięte "czekanie"

    def test_brak_klucza_openai(self):
        wynik = AnalysisService(None, FakeNews()).generate("A vs B")
        self.assertIn("Brak klucza OpenAI", wynik["tekst"])

    def test_generator_openai_uzywa_wstrzyknietego_klienta(self):
        odp = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=" tekst "), finish_reason="stop")])
        klient = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
            create=lambda **kw: odp)))
        provider = SimpleNamespace(get=lambda: klient)
        self.assertEqual(OpenAITextGenerator(provider).generate("s", "u", 0.5, 10),
                         ("tekst", "stop"))


class PredictionProviderDITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rnd = random.Random(3)
        teams = [f"T{i}" for i in range(10)]
        cls.matches = []
        for r in range(2):
            for i, h in enumerate(teams):
                for a in teams:
                    if h != a:
                        d = date(2026, 8, 1) + timedelta(days=r * 50 + i)
                        cls.matches.append(dict(date=d.isoformat(), home=h, away=a,
                                                hg=rnd.randint(0, 3), ag=rnd.randint(0, 2)))

    def _provider(self):
        from sports.model import fit
        matches = self.matches

        class FakeStore:                      # atrapa magazynu danych zamiast plików JSON
            def model(self, code, as_of):
                return fit(matches, as_of=as_of)

        return PoissonPredictionProvider(FakeStore())

    def test_prognoza_dla_ligi_z_modelu(self):
        mecz = SimpleNamespace(league="Premier League", home_team="T1", away_team="T2",
                               match_date=date(2026, 11, 1))
        wynik = self._provider().for_match(mecz)
        self.assertIsNotNone(wynik)
        self.assertAlmostEqual(sum(wynik["prediction"].markets[k] for k in ("HOME", "DRAW", "AWAY")), 1, 6)

    def test_liga_mistrzow_i_inne_ligi_poza_modelem(self):
        for liga in ("UEFA Champions League", "Liga Europy"):
            mecz = SimpleNamespace(league=liga, home_team="T1", away_team="T2",
                                   match_date=date(2026, 11, 1))
            self.assertIsNone(self._provider().for_match(mecz))


if __name__ == "__main__":
    unittest.main()
