"""
Konkretne implementacje zależności (interfaces.py).

Każda klasa dostaje SWOJE zależności przez konstruktor (constructor
injection) - np. OpenAITextGenerator nie tworzy sam klienta OpenAI,
tylko dostaje dostawcę klienta. Dzięki temu każdą z nich można
łatwo podmienić w testach albo zastąpić inną usługą.
"""
from datetime import date
from typing import Callable, Optional, Tuple

from sports import fd_data
from sports.model import _to_date, choose_pick, prompt_block

# Ustawienia wyboru typu (backtest 22.11.2026, 514 meczów): czysta wygrana >=55%
# trafiała ~71-74%, podpórka 70-80% ~68%, gole słabo
# -> najpierw wygrana, potem podpórka, bez typów na gole.
PICK_SETTINGS = dict(mode="smart", order=("win", "dc"), win_min=0.55)


class OpenAITextGenerator:
    """TextGenerator oparty o OpenAI. Klient jest wstrzykiwany (Singleton z clients.py)."""

    def __init__(self, client_provider, model: str = "gpt-4o-mini"):
        self._client_provider = client_provider
        self._model = model

    def generate(self, system_prompt: str, user_prompt: str,
                 temperature: float, max_tokens: int) -> Tuple[str, str]:
        odp = self._client_provider.get().chat.completions.create(
            model=self._model,
            messages=[{"role": "system", "content": system_prompt},
                      {"role": "user", "content": user_prompt}],
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return odp.choices[0].message.content.strip(), odp.choices[0].finish_reason


class TavilyNewsProvider:
    """NewsProvider oparty o Tavily. Klucz i fabryka klienta są wstrzykiwane."""

    def __init__(self, api_key: Optional[str], client_factory: Optional[Callable] = None):
        self._api_key = api_key
        self._client_factory = client_factory

    def _client(self):
        if self._client_factory:
            return self._client_factory(self._api_key)
        from tavily import TavilyClient
        return TavilyClient(api_key=self._api_key)

    def fetch(self, match_name: str) -> Optional[str]:
        if not self._api_key:
            print("BŁĄD: Brak klucza TAVILY_API_KEY w konfiguracji / pliku .env!")
            return None
        try:
            zapytanie = f"{match_name} match preview team news h2h stats prediction {date.today().year}"
            odp = self._client().search(query=zapytanie, search_depth="basic", max_results=5)
            if not odp.get("results"):
                return None
            return "\n".join(f"- {w['content']}" for w in odp["results"])
        except Exception as e:
            print(f"Błąd wyszukiwania Tavily: {e}")
            return None


class PoissonPredictionProvider:
    """PredictionProvider oparty o model Poissona. Magazyn danych (Singleton) jest wstrzykiwany."""

    def __init__(self, store, default_settings: Optional[dict] = None,
                 excluded_codes=("CL",)):
        self._store = store
        self._settings = default_settings or PICK_SETTINGS
        self._excluded = set(excluded_codes)   # LM: za mało meczów na model

    def for_match(self, match, settings: Optional[dict] = None) -> Optional[dict]:
        code = fd_data.code_for_league(match.league)
        if not code or code in self._excluded:
            return None
        model = self._store.model(code, _to_date(match.match_date))
        if model is None:
            return None
        p = model.predict(match.home_team, match.away_team)
        if p is None:
            return None
        pick = choose_pick(p, model.base_rates, **(settings or self._settings))
        return {
            "prediction": p,
            "pick": pick,
            "prompt": prompt_block(p, pick),
            "prognoza": f"PROGNOZA: {pick.label}" if pick else "PROGNOZA: brak typu",
            "hot": bool(pick and pick.confidence == "WYSOKA"),
        }
