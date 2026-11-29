"""
Wzorzec SINGLETON.

Metaklasa SingletonMeta gwarantuje, że klasa, która jej używa, ma w całym
procesie aplikacji dokładnie jedną instancję. Pierwsze wywołanie Klasa()
tworzy obiekt, każde kolejne zwraca ten sam obiekt.

Implementacja jest bezpieczna wątkowo (double-checked locking), bo link
/api/trigger-model/ generuje analizy równolegle w kilku wątkach.

Użycie:
    class SeasonDataStore(metaclass=SingletonMeta): ...
    SeasonDataStore() is SeasonDataStore()   # True
"""
import threading


class SingletonMeta(type):
    _instances: dict = {}
    _lock = threading.Lock()

    def __call__(cls, *args, **kwargs):
        # szybka ścieżka bez blokady - instancja już istnieje
        if cls not in SingletonMeta._instances:
            with SingletonMeta._lock:
                # ponowne sprawdzenie pod blokadą: dwa wątki mogły
                # jednocześnie przejść pierwszy warunek
                if cls not in SingletonMeta._instances:
                    SingletonMeta._instances[cls] = super().__call__(*args, **kwargs)
        return SingletonMeta._instances[cls]

    @classmethod
    def reset(mcs, cls=None):
        """Usuwa zapamiętane instancje - używane tylko w testach."""
        with mcs._lock:
            if cls is None:
                mcs._instances.clear()
            else:
                mcs._instances.pop(cls, None)
