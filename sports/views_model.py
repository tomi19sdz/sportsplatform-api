"""
JEDEN link do codziennej obsługi strony (zastępuje trigger-fetch):

    https://tomi19sdz.pythonanywhere.com/api/trigger-model/?token=TWOJ_TOKEN

Co robi, po kolei:
 1) pobiera cały sezon 9 lig z football-data (jeśli dane są starsze niż 3 h)  ~1 min
 2) dodaje DZISIEJSZE mecze (każdy nowy dostaje analizę: model + GPT)
    i wpisuje wyniki meczów z ostatnich 2 dni
 3) rozlicza typy zakończonych meczów

Analizy GPT generują się równolegle (po 8 naraz), więc jedno kliknięcie
obsługuje ok. 40 meczów. Gdyby meczów było więcej, raport skończy się
"ZOSTAŁO ... - otwórz link jeszcze raz" - kolejne wywołanie dokończy resztę.

Opcje:  &odswiez=1  - wymuś pobranie danych z football-data
        &dni=1      - dodaj też mecze z kolejnych dni (domyślnie 0 = tylko dziś)
"""
import io
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.core.management import call_command
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from sports import fd_data
from sports.models import Match, Analysis

LIMIT_SEKUND = 170          # bezpieczny zapas przed limitem czasu serwera
WATKI = 8                   # ile analiz GPT generować jednocześnie
SEKUND_NA_ANALIZE = 25      # ostrożny szacunek czasu jednej analizy
BLEDY_AI = ("Wystąpił błąd komunikacji", "Błąd konfiguracji", "Błąd: Analiza ucinana")
STARE_DANE_SEKUND = 3 * 3600


def _wiek_danych():
    import json
    wieki = []
    for code in fd_data.COMPETITIONS:
        p = fd_data.cache_dir() / f"{code}.json"
        if not p.exists():
            return None
        wieki.append(time.time() - json.loads(p.read_text(encoding="utf-8"))["fetched"])
    return max(wieki)


def _status(s):
    if s == "FINISHED":
        return "FINISHED"
    if s in ("IN_PLAY", "PAUSED"):
        return "IN_PLAY"
    return "SCHEDULED"


def trigger_model(request):
    oczekiwany = os.environ.get("TRIGGER_TOKEN", "").strip()
    if not oczekiwany or request.GET.get("token") != oczekiwany:
        return HttpResponse("Brak dostępu", status=403)

    start = time.time()
    log = io.StringIO()
    w = log.write

    # --- 1. dane sezonu -------------------------------------------------------
    wiek = _wiek_danych()
    if request.GET.get("odswiez") or wiek is None or wiek > STARE_DANE_SEKUND:
        w("=== 1. Pobieranie danych sezonu z football-data ===\n")
        try:
            fd_data.refresh_all(log=lambda s: w(s + "\n"))
        except Exception as e:
            w(f"BŁĄD: {e}\n")
    else:
        w(f"=== 1. Dane sezonu aktualne (sprzed {int(wiek // 60)} min) - pomijam pobieranie ===\n")

    # --- 2. mecze i wyniki ----------------------------------------------------
    dni = int(request.GET.get("dni", 0))
    dzis = timezone.now().date()
    od, do = dzis - timedelta(days=2), dzis + timedelta(days=dni)
    w(f"\n=== 2. Wyniki od {od}, nowe mecze do {do} ===\n")

    wyniki, kandydaci = 0, []
    for code, liga in fd_data.COMPETITIONS.items():
        for x in fd_data.load(code):
            d = parse_datetime(x["date"])
            if not d or not (od <= d.date() <= do):
                continue
            status = _status(x["status"])
            m = Match.objects.filter(home_team=x["home"], away_team=x["away"], match_date=d).first()
            if m:
                zmiany = {}
                if m.status != status:
                    zmiany["status"] = status
                if x["hg"] is not None and (m.home_score != x["hg"] or m.away_score != x["ag"]):
                    zmiany["home_score"], zmiany["away_score"] = x["hg"], x["ag"]
                if zmiany:
                    Match.objects.filter(id=m.id).update(**zmiany)
                    if "home_score" in zmiany:
                        wyniki += 1
                continue
            if d <= timezone.now():
                continue            # nie dodajemy już rozegranych meczów z przeszłości
            kandydaci.append((d, liga, status, x))
    w(f"Wpisane wyniki: {wyniki}, nowych meczów do analizy: {len(kandydaci)}\n")

    # --- 2b. analizy dla nowych meczów - równolegle -------------------------
    from sports.predict import model_for_match
    from sports.utils import wygeneruj_analize_ai

    zostalo_czasu = LIMIT_SEKUND - (time.time() - start)
    ile = max(0, int(zostalo_czasu // SEKUND_NA_ANALIZE) * WATKI)
    teraz, potem = kandydaci[:ile], kandydaci[ile:]

    zadania = []
    for d, liga, status, x in teraz:
        szkic = Match(home_team=x["home"], away_team=x["away"], match_date=d, league=liga)
        try:
            dane_modelu = model_for_match(szkic)
        except Exception as e:
            w(f"  model niedostępny dla {x['home']} - {x['away']}: {e}\n")
            dane_modelu = None
        nazwa = f"{x['home']} vs {x['away']} w lidze {liga}"
        zadania.append((d, liga, status, x, nazwa, dane_modelu))

    def _generuj(z):
        try:
            return wygeneruj_analize_ai(z[4], dane_modelu=z[5])
        except Exception as e:
            return {"tekst": f"Wystąpił błąd komunikacji: {e}"}

    with ThreadPoolExecutor(max_workers=WATKI) as pula:
        wyniki_ai = list(pula.map(_generuj, zadania))

    # analizy są już gotowe - na czas zapisu wyłączamy automatyczne generowanie z models.py
    from django.db.models.signals import post_save
    from sports.models import create_ai_analysis
    post_save.disconnect(create_ai_analysis, sender=Match)

    nowe, nieudane = 0, []
    try:
      for (d, liga, status, x, nazwa, dane_modelu), ai in zip(zadania, wyniki_ai):
          if any(b in ai.get("tekst", "") for b in BLEDY_AI):
              nieudane.append(f"{x['home']} - {x['away']}")
              continue
          m = Match(home_team=x["home"], away_team=x["away"], match_date=d, league=liga,
                    status=status, home_score=x["hg"], away_score=x["ag"],
                    home_logo=x.get("home_crest") or None, away_logo=x.get("away_crest") or None,
                    confidence_score=ai["pewnosc"], is_valuebet=ai["is_valuebet"],
                    value_percentage=ai["value_percentage"])
          m.save()
          Analysis.objects.create(match=m, content=ai["tekst"])
          nowe += 1
          w(f"  + {d:%d.%m %H:%M} {x['home']} - {x['away']} ({liga})\n")
    finally:
        post_save.connect(create_ai_analysis, sender=Match)
    w(f"Nowe mecze z analizą: {nowe}\n")
    if nieudane:
        w(f"Błąd GPT (spróbuje ponownie przy następnym kliknięciu): {', '.join(nieudane)}\n")
    zostalo = [f"{x['home']} - {x['away']}" for *_, x in potem] + nieudane

    # --- 3. rozliczenie --------------------------------------------------------
    w("\n=== 3. Rozliczanie typów ===\n")
    try:
        call_command("settle_predictions", stdout=log, stderr=log)
    except Exception as e:
        w(f"BŁĄD: {e}\n")

    w(f"\nCzas: {int(time.time() - start)} s\n")
    if zostalo:
        w(f"\n>>> ZOSTAŁO {len(zostalo)} meczów bez analizy - OTWÓRZ LINK JESZCZE RAZ <<<\n")
    else:
        w("\n>>> GOTOWE - wszystko aktualne <<<\n")
    return HttpResponse(log.getvalue(), content_type="text/plain; charset=utf-8")
