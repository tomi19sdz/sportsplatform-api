"""
Prognoza modelu dla meczu z bazy - to podpinamy pod generowanie analizy.

    from sports.predict import model_for_match
    res = model_for_match(match)          # None, jeśli liga poza modelem
    res["prompt"]   # blok z liczbami do wklejenia w prompt GPT
    res["pick"]     # Pick albo None (brak typu)
    res["prognoza"] # gotowa linia "PROGNOZA: ..." do wstawienia na końcu analizy

Funkcja deleguje do PoissonPredictionProvider z kontenera zależności,
który korzysta ze współdzielonego SeasonDataStore (Singleton).
"""
from sports.services.container import get_container
from sports.services.providers import PICK_SETTINGS  # noqa: F401  (zgodność wstecz)


def model_for_match(match, settings=None):
    return get_container().prediction_provider().for_match(match, settings)
