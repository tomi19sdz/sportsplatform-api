"""
OpenAIClientProvider - SINGLETON klienta OpenAI.

Klient OpenAI utrzymuje pulę połączeń HTTP, więc aplikacja powinna mieć
jedną jego instancję zamiast tworzyć nową przy każdej analizie
(wcześniej klient powstawał przy każdym wywołaniu). Klient jest tworzony
leniwie - dopiero przy pierwszym użyciu - i jest bezpieczny wątkowo.
"""
import threading
from typing import Optional

from sports.services.singleton import SingletonMeta


class OpenAIClientProvider(metaclass=SingletonMeta):

    def __init__(self, api_key: Optional[str] = None):
        self._api_key = api_key
        self._client = None
        self._lock = threading.Lock()

    def configure(self, api_key: Optional[str]):
        """Ustawia klucz (np. po wczytaniu .env). Zmiana klucza tworzy nowego klienta."""
        with self._lock:
            if api_key != self._api_key:
                self._api_key = api_key
                self._client = None

    @property
    def has_key(self) -> bool:
        return bool(self._api_key)

    def get(self):
        if self._client is None:
            with self._lock:
                if self._client is None:
                    from openai import OpenAI
                    self._client = OpenAI(api_key=self._api_key)
        return self._client
