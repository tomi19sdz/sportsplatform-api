"""
Kontener zależności (composition root) - jedyne miejsce, w którym
tworzone są konkretne implementacje i łączone ze sobą (Dependency Injection).

Reszta aplikacji prosi kontener o gotowy serwis:
    get_container().analysis_service().generate(...)
i nie wie, czy pod spodem jest OpenAI, Tavily, czy atrapa w teście.

Sam kontener jest Singletonem - cała aplikacja korzysta z jednej konfiguracji.
"""
import os
from typing import Optional

from sports.services.analysis import AnalysisService
from sports.services.clients import OpenAIClientProvider
from sports.services.providers import (OpenAITextGenerator, PoissonPredictionProvider,
                                       TavilyNewsProvider)
from sports.services.season_data import SeasonDataStore
from sports.services.singleton import SingletonMeta


def _setting(name: str) -> Optional[str]:
    """Klucz z .env (os.environ), a jeśli go nie ma - z ustawień Django."""
    value = os.environ.get(name)
    if value:
        return value
    try:
        from django.conf import settings
        return getattr(settings, name, None)
    except Exception:
        return None


class Container(metaclass=SingletonMeta):

    # --- Singletony -----------------------------------------------------------
    def season_store(self) -> SeasonDataStore:
        return SeasonDataStore()

    def openai_client_provider(self) -> OpenAIClientProvider:
        provider = OpenAIClientProvider()
        provider.configure(_setting("OPENAI_API_KEY"))
        return provider

    # --- Zależności (implementacje interfejsów) -----------------------------
    def text_generator(self) -> Optional[OpenAITextGenerator]:
        provider = self.openai_client_provider()
        return OpenAITextGenerator(provider) if provider.has_key else None

    def news_provider(self) -> TavilyNewsProvider:
        return TavilyNewsProvider(_setting("TAVILY_API_KEY"))

    def prediction_provider(self) -> PoissonPredictionProvider:
        return PoissonPredictionProvider(self.season_store())

    # --- Serwisy z wstrzykniętymi zależnościami -----------------------------
    def analysis_service(self) -> AnalysisService:
        return AnalysisService(text_generator=self.text_generator(),
                               news_provider=self.news_provider())


def get_container() -> Container:
    return Container()
