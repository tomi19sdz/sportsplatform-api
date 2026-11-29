"""
Funkcje używane przez resztę aplikacji (models.py, views.py, admin, komendy).

Zachowują dotychczasowe nazwy i sygnatury, ale same nic nie tworzą -
delegują do serwisów pobranych z kontenera zależności
(sports/services/container.py). Logika generowania analiz jest w
sports/services/analysis.py (AnalysisService).
"""
from datetime import date

from sports.services.analysis import (  # noqa: F401  (zgodność wstecz)
    _blok_modelu, _etykieta_prognozy, _pewnosc_modelu, _wymus_prognoze)
from sports.services.container import get_container


def pobierz_swieze_dane(mecz):
    """Pobiera świeże informacje o meczu (Tavily)."""
    return get_container().news_provider().fetch(mecz)


def wygeneruj_analize_ai(mecz, max_proby=3, dane_modelu=None):
    """Generuje analizę. Jeśli podano dane_modelu (sports.predict.model_for_match),
    wniosek, pewność i etykietę HOT ustala model statystyczny, a GPT pisze uzasadnienie."""
    return get_container().analysis_service().generate(mecz, max_proby=max_proby,
                                                       dane_modelu=dane_modelu)


def aktualizuj_analize(stara_analiza, mecz, dane_modelu=None):
    dane_ai = wygeneruj_analize_ai(mecz, dane_modelu=dane_modelu)
    nowa_tresc = dane_ai.get("tekst", "")

    if "Wystąpił błąd komunikacji" in nowa_tresc or "Błąd konfiguracji" in nowa_tresc or "Błąd: Analiza ucinana" in nowa_tresc:
        return stara_analiza

    data_aktualizacji = date.today().strftime("%d.%m.%Y %H:%M")
    if not stara_analiza or stara_analiza.strip() == "":
        return nowa_tresc
    return f"{stara_analiza}\n\n--- AKTUALIZACJA ({data_aktualizacji}):\n{nowa_tresc}"
