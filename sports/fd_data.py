"""
Wyniki sezonu z darmowego football-data.org, z cache na dysku.

Darmowy plan: 10 zapytań/min, 12 rozgrywek, tylko bieżący sezon.
Jedno zapytanie na ligę zwraca cały sezon, więc pełne odświeżenie to ~9 zapytań
z przerwą 7 s. Robimy je raz-dwa razy dziennie (zadanie cykliczne), a model
czyta już tylko pliki JSON.
"""
import json
import os
import time
from pathlib import Path

import requests

API = "https://api.football-data.org/v4"

# kod football-data -> nazwa ligi używana na stronie (pole Match.league)
COMPETITIONS = {
    "PL": "Premier League",
    "ELC": "Championship",
    "PD": "La Liga",
    "BL1": "Bundesliga",
    "SA": "Serie A",
    "FL1": "Ligue 1",
    "DED": "Eredivisie",
    "PPL": "Primeira Liga",
    "CL": "UEFA Champions League",
}
LEAGUE_TO_CODE = {v.lower(): k for k, v in COMPETITIONS.items()}


def cache_dir() -> Path:
    try:
        from django.conf import settings
        base = Path(settings.BASE_DIR)
    except Exception:
        base = Path(__file__).resolve().parent.parent
    d = base / "data" / "football_data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def fetch_competition(code: str, api_key: str, season: int = None) -> list:
    url = f"{API}/competitions/{code}/matches"
    params = {"season": season} if season else {}
    r = requests.get(url, headers={"X-Auth-Token": api_key}, params=params, timeout=30)
    if r.status_code == 429:
        time.sleep(61)
        r = requests.get(url, headers={"X-Auth-Token": api_key}, params=params, timeout=30)
    r.raise_for_status()
    out = []
    for m in r.json().get("matches", []):
        ft = (m.get("score") or {}).get("fullTime") or {}
        out.append({
            "id": m.get("id"),
            "date": m.get("utcDate"),
            "status": m.get("status"),
            "stage": m.get("stage"),
            "home": (m.get("homeTeam") or {}).get("name"),
            "away": (m.get("awayTeam") or {}).get("name"),
            "hg": ft.get("home") if m.get("status") == "FINISHED" else None,
            "ag": ft.get("away") if m.get("status") == "FINISHED" else None,
            "home_crest": (m.get("homeTeam") or {}).get("crest") or "",
            "away_crest": (m.get("awayTeam") or {}).get("crest") or "",
        })
    return [m for m in out if m["home"] and m["away"]]


def refresh_all(api_key: str = None, codes=None, season: int = None, log=print):
    api_key = (api_key or os.environ.get("FOOTBALL_DATA_KEY", "")).strip()
    if not api_key:
        raise RuntimeError("Brak FOOTBALL_DATA_KEY w .env")
    for i, code in enumerate(codes or COMPETITIONS):
        if i:
            time.sleep(7)      # 10 zapytań/min w darmowym planie
        try:
            matches = fetch_competition(code, api_key, season)
        except Exception as e:
            log(f"{code}: błąd {e}")
            continue
        path = cache_dir() / f"{code}.json"
        path.write_text(json.dumps({"fetched": time.time(), "matches": matches},
                                   ensure_ascii=False), encoding="utf-8")
        done = sum(m["hg"] is not None for m in matches)
        log(f"{code}: {len(matches)} meczów, {done} zakończonych")


def load(code: str) -> list:
    path = cache_dir() / f"{code}.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))["matches"]


def code_for_league(league: str):
    return LEAGUE_TO_CODE.get((league or "").strip().lower())
