# Sports Platform – API statystycznej analizy meczów piłkarskich

Backend serwisu [sportsplatform.pl](https://www.sportsplatform.pl): REST API w **Django + Django REST Framework**,
które pobiera mecze i wyniki z football-data.org, liczy prawdopodobieństwa wyników modelem
statystycznym (rozkład Poissona z poprawką Dixona-Colesa), generuje opisowe analizy meczów
i automatycznie rozlicza trafność prognoz. Frontend (Next.js) korzysta z tego API.

Projekt wykorzystuje dwa wzorce projektowe: **Dependency Injection** i **Singleton** (opis niżej).

---

## Wzorce projektowe

Oba wzorce są w pakiecie [`sports/services/`](sports/services).

### 1. Singleton

Wzorzec zapewnia, że klasa ma w całej aplikacji **dokładnie jedną instancję**.

**Implementacja:** metaklasa [`SingletonMeta`](sports/services/singleton.py). Pierwsze wywołanie
`Klasa()` tworzy obiekt, każde kolejne zwraca ten sam obiekt. Implementacja jest **bezpieczna
wątkowo** (double-checked locking), bo endpoint `trigger-model/` generuje analizy równolegle w kilku wątkach.

```python
class SingletonMeta(type):
    _instances = {}
    _lock = threading.Lock()

    def __call__(cls, *args, **kwargs):
        if cls not in SingletonMeta._instances:
            with SingletonMeta._lock:
                if cls not in SingletonMeta._instances:
                    SingletonMeta._instances[cls] = super().__call__(*args, **kwargs)
        return SingletonMeta._instances[cls]
```

**Gdzie i dlaczego jest użyty:**

| Klasa | Plik | Dlaczego jedna instancja |
|---|---|---|
| `SeasonDataStore` | [`season_data.py`](sports/services/season_data.py) | Dane sezonu i dopasowane modele statystyczne są kosztowne do wczytania/policzenia – wszystkie części aplikacji (widoki, komendy, wątki) korzystają z jednego wspólnego cache. Cache sam się unieważnia, gdy plik z danymi się zmieni. |
| `OpenAIClientProvider` | [`clients.py`](sports/services/clients.py) | Klient OpenAI utrzymuje pulę połączeń HTTP – aplikacja tworzy go raz (leniwie, przy pierwszym użyciu), zamiast przy każdej analizie. |
| `Container` | [`container.py`](sports/services/container.py) | Jedna, wspólna konfiguracja zależności dla całej aplikacji. |

```python
SeasonDataStore() is SeasonDataStore()   # True
```

### 2. Dependency Injection (wstrzykiwanie zależności)

Klasa **nie tworzy sama swoich zależności** – dostaje je z zewnątrz (tu: przez konstruktor).
Zależy od **abstrakcji**, a nie od konkretnych bibliotek.

**Abstrakcje** – [`interfaces.py`](sports/services/interfaces.py):
`TextGenerator`, `NewsProvider`, `PredictionProvider` (typing.Protocol).

**Serwis z wstrzykiwanymi zależnościami** – [`analysis.py`](sports/services/analysis.py):

```python
class AnalysisService:
    def __init__(self, text_generator: TextGenerator, news_provider: NewsProvider,
                 sleep=time.sleep):
        self._text_generator = text_generator
        self._news = news_provider
        self._sleep = sleep
```

`AnalysisService` zawiera całą logikę analizy (budowa promptu, ponawianie prób, parsowanie
odpowiedzi, nadpisanie wniosku przez model statystyczny), ale nie wie, czy tekst generuje OpenAI,
czy atrapa w teście.

**Implementacje** – [`providers.py`](sports/services/providers.py), też z wstrzykiwanymi zależnościami:

| Klasa | Implementuje | Wstrzykiwana zależność |
|---|---|---|
| `OpenAITextGenerator` | `TextGenerator` | dostawca klienta OpenAI (Singleton) |
| `TavilyNewsProvider` | `NewsProvider` | klucz API, opcjonalnie fabryka klienta |
| `PoissonPredictionProvider` | `PredictionProvider` | magazyn danych sezonu (Singleton) |

**Composition root** – [`container.py`](sports/services/container.py): jedyne miejsce, gdzie
konkretne obiekty są tworzone i łączone:

```python
def analysis_service(self) -> AnalysisService:
    return AnalysisService(text_generator=self.text_generator(),
                           news_provider=self.news_provider())
```

Reszta aplikacji prosi kontener o gotowy serwis (`sports/utils.py`, `sports/predict.py`):

```python
def wygeneruj_analize_ai(mecz, max_proby=3, dane_modelu=None):
    return get_container().analysis_service().generate(mecz, max_proby=max_proby,
                                                       dane_modelu=dane_modelu)
```

**Korzyść – testowalność.** W [`sports/test_services.py`](sports/test_services.py) serwis dostaje
atrapy (`FakeTextGenerator`, `FakeNews`, `FakeStore`) zamiast OpenAI, Tavily i plików z danymi,
więc całą logikę sprawdzamy bez internetu i bez kluczy API:

```python
gen = FakeTextGenerator([("ucięte...", "length"), (ODPOWIEDZ_GPT, "stop")])
wynik = AnalysisService(gen, FakeNews(), sleep=lambda s: None).generate("A vs B")
assert len(gen.wywolania) == 2        # serwis ponowił uciętą odpowiedź
```

---

## Architektura

```
football-data.org ──► fd_data.py ──► SeasonDataStore (Singleton)
                                          │
                                          ▼
                              PoissonPredictionProvider ──► model.py (Poisson / Dixon-Coles)
                                          │
Tavily ──► TavilyNewsProvider ──┐         ▼
OpenAI ──► OpenAITextGenerator ─┴─► AnalysisService (DI) ──► Analysis (baza danych)
                                                                   │
                                     settlement.py (rozliczanie) ◄─┘
                                          │
                              REST API (views.py) ──► frontend Next.js
```

| Moduł | Rola |
|---|---|
| `sports/models.py` | Modele Django: `Match`, `Analysis`, `Video`, `ChatMessage` |
| `sports/views.py`, `serializers.py`, `urls.py` | REST API |
| `sports/views_model.py` | Endpoint dziennej aktualizacji (mecze, analizy, wyniki, rozliczenie) |
| `sports/model.py` | Model statystyczny: ratingi ataku/obrony, prawdopodobieństwa rynków, wybór prognozy |
| `sports/settlement.py` | Automatyczne rozliczanie prognoz na podstawie wyniku |
| `sports/backtest.py`, `odds_backtest.py` | Weryfikacja modelu na historycznych meczach |
| `sports/services/` | Wzorce Singleton i Dependency Injection |

## Endpointy API (prefiks `/api/`)

| Metoda | Ścieżka | Opis |
|---|---|---|
| GET | `matches/` | Lista meczów |
| GET | `matches/<id>/` | Szczegóły meczu z analizą |
| GET/POST | `matches/<id>/chat/` | Komentarze do meczu |
| GET | `stats/` | Statystyki skuteczności |
| GET | `trigger-model/?token=…` | Dzienna aktualizacja (chroniona tokenem) |

## Uruchomienie lokalne

```bash
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # uzupełnij klucze
python manage.py migrate
python manage.py fetch_season_results                 # dane sezonu do modelu
python manage.py runserver
```

## Testy

```bash
python -m unittest sports.test_services sports.test_model sports.test_settlement -v
```

* `test_services.py` – wzorce Singleton (jedna instancja, bezpieczeństwo wątkowe, odświeżanie cache)
  i Dependency Injection (serwis z atrapami zamiast zewnętrznych API),
* `test_model.py` – model statystyczny (m.in. brak wycieku danych z przyszłości),
* `test_settlement.py` – rozliczanie prognoz na prawdziwych przykładach.

## Przydatne komendy

| Komenda | Opis |
|---|---|
| `python manage.py fetch_season_results` | Pobiera wyniki sezonu z football-data.org |
| `python manage.py podglad_modelu` | Prognozy modelu dla nadchodzących meczów |
| `python manage.py settle_predictions` | Rozlicza prognozy zakończonych meczów |
| `python manage.py prediction_report --days 21` | Raport skuteczności |
| `python manage.py model_backtest --from 2026-10-01` | Backtest modelu |

## Uwaga

Projekt ma charakter analityczny i edukacyjny. Prognozy są wynikiem modelu statystycznego,
nie gwarantują wyniku i nie stanowią zachęty do udziału w grach losowych (18+).
