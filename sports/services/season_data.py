"""
SeasonDataStore - SINGLETON z danymi sezonu i dopasowanymi modelami.

Dlaczego Singleton:
  * dane sezonu (pliki JSON z football-data) i dopasowane modele statystyczne
    są kosztowne do wczytania/policzenia, więc powinny istnieć w JEDNEJ kopii
    współdzielonej przez całą aplikację (widoki, komendy, wątki),
  * jedna instancja pilnuje spójności cache: gdy plik z danymi się zmieni
    (codzienne pobieranie), stare modele są automatycznie odrzucane.
"""
import json
import threading
from pathlib import Path
from typing import Optional

from sports import fd_data
from sports.model import TeamModel, fit
from sports.services.singleton import SingletonMeta


class SeasonDataStore(metaclass=SingletonMeta):

    def __init__(self, data_dir: Optional[Path] = None):
        self._dir = Path(data_dir) if data_dir else None
        self._matches = {}     # code -> (mtime, lista meczów)
        self._models = {}      # (code, as_of, mtime) -> TeamModel
        self._lock = threading.Lock()

    @property
    def data_dir(self) -> Path:
        return self._dir or fd_data.cache_dir()

    def _mtime(self, code: str) -> float:
        p = self.data_dir / f"{code}.json"
        return p.stat().st_mtime if p.exists() else 0.0

    def matches(self, code: str) -> list:
        """Mecze sezonu danej ligi (z pamięci, odświeżane po zmianie pliku)."""
        mtime = self._mtime(code)
        with self._lock:
            cached = self._matches.get(code)
            if cached and cached[0] == mtime:
                return cached[1]
        p = self.data_dir / f"{code}.json"
        data = json.loads(p.read_text(encoding="utf-8"))["matches"] if p.exists() else []
        with self._lock:
            self._matches[code] = (mtime, data)
        return data

    def model(self, code: str, as_of) -> Optional[TeamModel]:
        """Model dopasowany do meczów sprzed dnia as_of (bez wycieku danych)."""
        key = (code, as_of, self._mtime(code))
        with self._lock:
            if key in self._models:
                return self._models[key]
        m = fit(self.matches(code), as_of=as_of)
        with self._lock:
            self._models[key] = m
        return m
