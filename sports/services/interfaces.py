"""
Interfejsy (abstrakcje) zależności serwisu analiz.

AnalysisService zależy od tych abstrakcji, a NIE od konkretnych bibliotek
(OpenAI, Tavily). Konkretne implementacje są wstrzykiwane z zewnątrz
(Dependency Injection) - w aplikacji przez kontener (container.py),
a w testach przez atrapy (fake).
"""
from typing import Optional, Protocol, Tuple


class TextGenerator(Protocol):
    """Generuje tekst analizy na podstawie promptów."""

    def generate(self, system_prompt: str, user_prompt: str,
                 temperature: float, max_tokens: int) -> Tuple[str, str]:
        """Zwraca (tekst, finish_reason)."""
        ...


class NewsProvider(Protocol):
    """Dostarcza świeże informacje o meczu (forma, kontuzje)."""

    def fetch(self, match_name: str) -> Optional[str]:
        ...


class PredictionProvider(Protocol):
    """Dostarcza prognozę modelu statystycznego dla meczu (albo None)."""

    def for_match(self, match, settings: Optional[dict] = None) -> Optional[dict]:
        ...
