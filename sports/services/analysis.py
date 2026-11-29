"""
AnalysisService - generowanie analizy meczu z wykorzystaniem DEPENDENCY INJECTION.

Serwis NIE tworzy sam swoich zależności. Dostaje je w konstruktorze:
  * text_generator  - generator tekstu (w aplikacji: OpenAI, w testach: atrapa),
  * news_provider   - dostawca świeżych informacji (w aplikacji: Tavily),
  * sleep           - funkcja czekania między próbami (w testach: bez czekania).

Dzięki temu logika serwisu (prompt, ponawianie prób, parsowanie odpowiedzi,
nadpisanie wniosku przez model statystyczny) jest testowalna bez internetu
i bez kluczy API - patrz sports/test_services.py.
Konkretne obiekty łączy ze sobą kontener w container.py (composition root).
"""
import re
import time
from typing import Callable, Optional

from sports.services.interfaces import NewsProvider, TextGenerator

BLAD_BRAK_KLUCZA = {"tekst": "Błąd konfiguracji serwera: Brak klucza OpenAI.", "pewnosc": 50,
                    "is_valuebet": False, "value_percentage": 0.0, "valuebet_name": ""}

SYSTEM_PROMPT = """Jesteś elitarnym analitykiem danych sportowych. Twoim GŁÓWNYM I JEDYNYM CELEM JEST MAKSYMALNA TRAFNOŚĆ PROGNOZ STATYSTYCZNYCH.
Twoje analizy są głębokie, obiektywne, a Twoi czytelnicy muszą po ich przeczytaniu dokładnie rozumieć, dlaczego dany scenariusz jest statystycznie najbardziej prawdopodobny.

Każdą odpowiedź MUSISZ zacząć od sekcji weryfikacyjnej zamkniętej w znacznikach START_THINKING oraz END_THINKING.
W tej sekcji wykonaj następujące kroki:
1. Zidentyfikuj formę obu drużyn (GOSPODARZ vs GOŚĆ).
2. OCEŃ RYZYKO: Jeśli mecz jest wyrównany, ZAKAZUJĘ prognozowania "czystej 1" lub "czystej 2". Szukaj bezpieczniejszych scenariuszy (1X, X2, BTTS, Poniżej/Powyżej goli).
3. OBLICZ PEWNOŚĆ (1-100%). Jeśli pewność wynosi poniżej 60%, ustal typ na "NO BET".
4. OBLICZENIA: Jeśli pewność > 65% i znalazłeś kurs, pomnóż Pewność przez Kurs. Jeśli wynik <= 100, VALUE_PROCENT = 0.0. Jeśli > 100, VALUEBET to wynik MINUS 100.

We właściwej analizie (DOPIERO PO END_THINKING) przestrzegaj tych ZASAD:
1. FORMATOWANIE I CZYTELNOŚĆ: Tekst musi być długi (minimum 300 słów). BARDZO WAŻNE: NIE używaj formatowania Markdown (żadnych gwiazdek ** ani płotków ###). Używaj WIELKICH LITER dla wyróżnienia najważniejszych statystyk, kluczowych zawodników i nazw drużyn.
2. STRUKTURA ANALIZY (MUSISZ zachować ten podział, podając same tytuły bez znaków specjalnych):
   - Wstęp i Obraz Meczu: Obszerny akapit o aktualnej formie, kontuzjach i tym, jak te drużyny grały w ostatnich tygodniach.
   - Kluczowe Argumenty Statystyczne: Wymień twarde, konkretne powody używając zwykłych myślników na początku nowej linii (taktyka, absencje, statystyki z H2H).
   - Prognoza i Wnioski Algorytmu: Obszernie, krok po kroku wyjaśnij, dlaczego dany scenariusz (np. Powyżej 2.5 gola) ma najwyższe prawdopodobieństwo.
3. CAŁKOWITY ZAKAZ typowania dokładnych wyników (np. 2:1).
4. ZAKAZANE SŁOWA: Bezwzględnie zakazuję używania słów: "zakład", "typ", "kupon", "bukmacher", "obstawiać", "gramy", "inwestycja", "pewniak", "Podsumowując", "Reasumując", "Warto zauważyć". Pisz językiem chłodnego analityka statystycznego.
5. Na końcu tekstu napisz wyraźnie na nowej linii (bez gwiazdek): PROGNOZA: [TWÓJ WNIOSEK STATYSTYCZNY]

Na samym końcu analizy wygeneruj ukryty blok danych DOKŁADNIE w tym formacie (Jeśli "NO BET", podaj Typ: NO BET i Pewność 0). Parametr "TYP" zachowaj jako zmienną systemową do parsowania.
[DANE_SYSTEMU]
PEWNOSC: [WPISZ LICZBĘ]
IS_VALUE: [True lub False]
VALUE_PROCENT: [WPISZ WYNIK OBLICZEŃ]
TYP: [TUTAJ WPISZ KONKRETNĄ NAZWĘ PROPONOWANEGO ZDARZENIA LUB 'NO BET']
[/DANE_SYSTEMU]"""


# ---------------------------------------------------------------------------
# MODEL STATYSTYCZNY (sports/model.py) - wybiera wniosek, GPT tylko go opisuje
# ---------------------------------------------------------------------------

def _etykieta_prognozy(dane_modelu):
    """Tekst linii PROGNOZA z nazwą drużyny tam, gdzie to ma sens."""
    pick = dane_modelu.get("pick")
    if not pick:
        return "brak wyraźnej przewagi statystycznej"
    p = dane_modelu["prediction"]
    if pick.market == "DC_1X":
        return f"{p.home} nie przegra (1X)"
    if pick.market == "DC_X2":
        return f"{p.away} nie przegra (X2)"
    if pick.market == "HOME":
        return f"{p.home} wygra mecz"
    if pick.market == "AWAY":
        return f"{p.away} wygra mecz"
    return pick.label


def _blok_modelu(dane_modelu):
    """Liczby z modelu do wklejenia w prompt."""
    p = dane_modelu["prediction"]
    mk = p.markets
    linie = [
        "WYNIKI NASZEGO MODELU STATYSTYCZNEGO (liczone z wyników całego sezonu):",
        f"- Oczekiwana liczba goli: {p.home} {p.lam_home:.2f}, {p.away} {p.lam_away:.2f}",
        f"- Prawdopodobieństwa: wygrana {p.home} {mk['HOME']:.0%}, remis {mk['DRAW']:.0%}, "
        f"wygrana {p.away} {mk['AWAY']:.0%}",
        f"- Powyżej 2.5 gola: {mk['OVER_2_5']:.0%}, obie drużyny strzelą: {mk['BTTS_YES']:.0%}",
    ]
    pick = dane_modelu.get("pick")
    wniosek = _etykieta_prognozy(dane_modelu)
    if pick:
        linie.append(f"- WNIOSEK MODELU: {wniosek} (prawdopodobieństwo {pick.prob:.0%})")
        linie.append(
            "\nZASADY DLA TEJ ANALIZY (mają pierwszeństwo nad punktami 3 i 4 z instrukcji):\n"
            f"1. Wniosek jest już ustalony przez model: {wniosek}. NIE wybieraj innego scenariusza.\n"
            "2. Twoim zadaniem jest rzetelnie wyjaśnić czytelnikowi, dlaczego ten scenariusz jest "
            "najbardziej prawdopodobny - użyj liczb modelu i danych z sieci.\n"
            "3. Jeśli dane z sieci wskazują na ważne absencje, które przemawiają przeciw wnioskowi, "
            "wspomnij o tym uczciwie jako o ryzyku.\n"
            f"4. Ostatnia linia tekstu: PROGNOZA: {wniosek}"
        )
    else:
        linie.append("- WNIOSEK MODELU: brak wyraźnej przewagi statystycznej w żadnym scenariuszu")
        linie.append(
            "\nZASADY DLA TEJ ANALIZY (mają pierwszeństwo nad punktami 3 i 4 z instrukcji):\n"
            "1. Opisz mecz i liczby modelu, ale NIE wskazuj żadnego scenariusza jako pewnego.\n"
            "2. Ostatnia linia tekstu: PROGNOZA: brak wyraźnej przewagi statystycznej"
        )
    return "\n".join(linie)


def _pewnosc_modelu(dane_modelu):
    pick = dane_modelu.get("pick")
    if pick:
        return int(round(pick.prob * 100))
    p = dane_modelu["prediction"]
    return int(round(100 * max(p.markets[k] for k in ("DC_1X", "DC_X2", "BTTS_YES", "OVER_2_5"))))


def _wymus_prognoze(tekst, dane_modelu):
    """Usuwa linie PROGNOZA napisane przez GPT i dopisuje tę z modelu."""
    bez = re.sub(r"(?im)^\s*\**\s*PROGNOZA\s*:.*$", "", tekst).rstrip()
    return f"{bez}\n\nPROGNOZA: {_etykieta_prognozy(dane_modelu)}"


class AnalysisService:

    def __init__(self, text_generator: Optional[TextGenerator], news_provider: NewsProvider,
                 sleep: Callable[[float], None] = time.sleep):
        self._text_generator = text_generator   # None = brak klucza OpenAI
        self._news = news_provider
        self._sleep = sleep

    def generate(self, mecz: str, max_proby: int = 3, dane_modelu: Optional[dict] = None) -> dict:
        """Generuje analizę. Jeśli podano dane_modelu, wniosek, pewność i etykietę HOT
        ustala model statystyczny, a generator tekstu pisze uzasadnienie."""
        if self._text_generator is None:
            return dict(BLAD_BRAK_KLUCZA)
        swieze_dane = self._news.fetch(mecz)

        if swieze_dane:
            kontekst = f"DANE Z SIECI (Ostatnia forma, kursy, kontuzje):\n{swieze_dane}"
        else:
            kontekst = "Brak najnowszych doniesień. Oprzyj się na historycznych statystykach, ale graj ekstremalnie bezpiecznie. Maksymalna pewność to 45%."

        user_prompt = f"Mecz do analizy: {mecz}\n\n{kontekst}"
        if dane_modelu:
            user_prompt += "\n\n" + _blok_modelu(dane_modelu)

        for proba in range(max_proby):
            try:
                pelny_tekst, finish_reason = self._text_generator.generate(
                    SYSTEM_PROMPT, user_prompt,
                    temperature=0.5 if dane_modelu else 0.65, max_tokens=1500)

                if finish_reason == 'length' or "[/DANE_SYSTEMU]" not in pelny_tekst:
                    print(f"Próba {proba + 1}/{max_proby} ucięta. Generuję ponownie...")
                    continue

                return self._przetworz(pelny_tekst, dane_modelu)

            except Exception as e:
                print(f"Błąd AI podczas próby {proba + 1}: {e}")
                if proba == max_proby - 1:
                    return {"tekst": f"Wystąpił błąd komunikacji z modelem AI po {max_proby} próbach.", "pewnosc": 50, "is_valuebet": False, "value_percentage": 0.0, "valuebet_name": ""}
                self._sleep(2)

        return {"tekst": "Błąd: Analiza ucinana z powodu zbyt dużej ilości danych. Przepraszamy za usterkę.", "pewnosc": 50, "is_valuebet": False, "value_percentage": 0.0, "valuebet_name": ""}

    @staticmethod
    def _przetworz(pelny_tekst: str, dane_modelu: Optional[dict]) -> dict:
        czysta_analiza = pelny_tekst
        if "END_THINKING" in czysta_analiza:
            czysta_analiza = czysta_analiza.split("END_THINKING")[-1].strip()

        pewnosc = 50
        is_valuebet = False
        value_percentage = 0.0
        valuebet_name = ""

        if "[DANE_SYSTEMU]" in czysta_analiza:
            dane_blok = czysta_analiza.split("[DANE_SYSTEMU]")[1].split("[/DANE_SYSTEMU]")[0]
            match_pewnosc = re.search(r"PEWNOSC:\s*(\d+)", dane_blok)
            if match_pewnosc:
                pewnosc = int(match_pewnosc.group(1))
            match_value = re.search(r"VALUE_PROCENT:\s*([\d\.]+)", dane_blok)
            if match_value:
                value_percentage = float(match_value.group(1))
            match_typ = re.search(r"TYP:\s*(.+)", dane_blok)
            if match_typ:
                valuebet_name = match_typ.group(1).strip()
            is_valuebet = False   # HOT tylko z modelu, nie od GPT
            czysta_analiza = czysta_analiza.split("[DANE_SYSTEMU]")[0].strip()

        # --- Model statystyczny nadpisuje wniosek, pewność i etykietę HOT ---
        if dane_modelu:
            czysta_analiza = _wymus_prognoze(czysta_analiza, dane_modelu)
            pewnosc = _pewnosc_modelu(dane_modelu)
            is_valuebet = bool(dane_modelu.get("hot"))
            value_percentage = 0.0   # bez kursów nie liczymy "value"
            valuebet_name = _etykieta_prognozy(dane_modelu)

        return {
            "tekst": czysta_analiza,
            "pewnosc": pewnosc,
            "is_valuebet": is_valuebet,
            "value_percentage": value_percentage,
            "valuebet_name": valuebet_name
        }
