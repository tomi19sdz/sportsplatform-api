"""
Model goli (Poisson z poprawką Dixon-Coles) liczony wyłącznie z wyników meczów.

Czysty Python, bez numpy/scipy - działa na darmowym PythonAnywhere.

Jak działa:
  1. Każda drużyna dostaje siłę ataku (att) i "dziurawość" obrony (dfn).
     Spodziewane gole:  gospodarz = c_dom * att[g] * dfn[gosc]
                        gość      = c_wyj * att[gosc] * dfn[g]
  2. Ratingi dopasowujemy do wyników sezonu; nowsze mecze ważą więcej
     (half_life dni), a każda drużyna dostaje `prior` "wirtualnych" meczów
     przeciętnej drużyny - przy małej liczbie meczów rating zostaje bliżej średniej.
  3. Z λ liczymy macierz wyników 0:0 ... 10:10 (z poprawką Dixon-Coles dla
     niskich wyników), a z niej prawdopodobieństwa wszystkich rynków.

    m = fit(mecze_przed_data)          # mecze: dict(date, home, away, hg, ag)
    p = m.predict("Arsenal FC", "Chelsea FC")
    p.markets["OVER_2_5"]   -> 0.57
    choose_pick(p, ...)     -> Pick("OVER_2_5", 0.57, ...)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Iterable, Optional

MAX_GOALS = 10

# kod rynku -> (opis na stronę, funkcja (h, a) -> bool)
MARKETS = {
    "OVER_1_5":  ("Powyżej 1.5 gola",       lambda h, a: h + a > 1.5),
    "UNDER_1_5": ("Poniżej 1.5 gola",       lambda h, a: h + a < 1.5),
    "OVER_2_5":  ("Powyżej 2.5 gola",       lambda h, a: h + a > 2.5),
    "UNDER_2_5": ("Poniżej 2.5 gola",       lambda h, a: h + a < 2.5),
    "OVER_3_5":  ("Powyżej 3.5 gola",       lambda h, a: h + a > 3.5),
    "UNDER_3_5": ("Poniżej 3.5 gola",       lambda h, a: h + a < 3.5),
    "BTTS_YES":  ("BTTS - obie drużyny strzelą", lambda h, a: h > 0 and a > 0),
    "BTTS_NO":   ("BTTS - nie (co najmniej jedna drużyna nie strzeli)",
                  lambda h, a: h == 0 or a == 0),
    "HOME":      ("Wygrana gospodarzy (1)", lambda h, a: h > a),
    "DRAW":      ("Remis (X)",              lambda h, a: h == a),
    "AWAY":      ("Wygrana gości (2)",      lambda h, a: a > h),
    "DC_1X":     ("1X - gospodarze nie przegrają", lambda h, a: h >= a),
    "DC_X2":     ("X2 - goście nie przegrają",     lambda h, a: a >= h),
    "DC_12":     ("Nie będzie remisu (12)",        lambda h, a: h != a),
}

# Rynki, spośród których model wybiera typ dnia. Celowo bez 1X przy wielkich
# faworytach "za darmo" - patrz choose_pick(mode="edge").
DEFAULT_CANDIDATES = ("OVER_2_5", "UNDER_2_5", "BTTS_YES", "BTTS_NO", "DC_1X", "DC_X2")


def _to_date(d) -> date:
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, date):
        return d
    return datetime.fromisoformat(str(d).replace("Z", "+00:00")).date()


def _pois(k: int, lam: float) -> float:
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _tau(h: int, a: int, lh: float, la: float, rho: float) -> float:
    """Poprawka Dixon-Coles: koryguje częstość wyników 0:0, 1:0, 0:1, 1:1."""
    if h == 0 and a == 0:
        return 1 - lh * la * rho
    if h == 0 and a == 1:
        return 1 + lh * rho
    if h == 1 and a == 0:
        return 1 + la * rho
    if h == 1 and a == 1:
        return 1 - rho
    return 1.0


def score_matrix(lh: float, la: float, rho: float = -0.06):
    ph = [_pois(i, lh) for i in range(MAX_GOALS + 1)]
    pa = [_pois(j, la) for j in range(MAX_GOALS + 1)]
    m = [[ph[i] * pa[j] * _tau(i, j, lh, la, rho) for j in range(MAX_GOALS + 1)]
         for i in range(MAX_GOALS + 1)]
    s = sum(map(sum, m))
    return [[x / s for x in row] for row in m]


@dataclass
class Prediction:
    home: str
    away: str
    lam_home: float
    lam_away: float
    matrix: list
    n_home: float          # efektywna liczba meczów w danych (pewność ratingu)
    n_away: float
    markets: dict = field(default_factory=dict)

    def most_likely_score(self):
        best = max(((i, j) for i in range(MAX_GOALS + 1) for j in range(MAX_GOALS + 1)),
                   key=lambda ij: self.matrix[ij[0]][ij[1]])
        return f"{best[0]}:{best[1]}"


@dataclass
class TeamModel:
    att: dict
    dfn: dict
    c_home: float
    c_away: float
    rho: float
    games: dict            # drużyna -> ważona liczba meczów
    base_rates: dict       # rynek -> częstość w danych (benchmark ligi)

    def predict(self, home: str, away: str) -> Optional[Prediction]:
        if home not in self.att or away not in self.att:
            return None
        lh = self.c_home * self.att[home] * self.dfn[away]
        la = self.c_away * self.att[away] * self.dfn[home]
        mx = score_matrix(lh, la, self.rho)
        p = Prediction(home, away, lh, la, mx, self.games[home], self.games[away])
        for code, (_, f) in MARKETS.items():
            p.markets[code] = sum(mx[i][j] for i in range(MAX_GOALS + 1)
                                  for j in range(MAX_GOALS + 1) if f(i, j))
        return p


def fit(matches: Iterable[dict], as_of=None, half_life: float = 90.0,
        prior: float = 4.0, rho: float = -0.06, iters: int = 60) -> Optional[TeamModel]:
    """Dopasowuje ratingi do zakończonych meczów sprzed `as_of` (bez wycieku danych).

    matches: dict z kluczami date, home, away, hg, ag.
    half_life: po ilu dniach mecz waży połowę.
    prior: ile "wirtualnych" przeciętnych meczów dostaje każda drużyna.
    """
    as_of = _to_date(as_of) if as_of else None
    data = []
    for m in matches:
        if m.get("hg") is None or m.get("ag") is None:
            continue
        d = _to_date(m["date"])
        if as_of and d >= as_of:
            continue
        data.append((d, m["home"], m["away"], int(m["hg"]), int(m["ag"])))
    if len(data) < 10:
        return None
    ref = as_of or max(d for d, *_ in data)
    lam_decay = math.log(2) / half_life
    rows = [(math.exp(-lam_decay * (ref - d).days), h, a, hg, ag) for d, h, a, hg, ag in data]

    teams = sorted({r[1] for r in rows} | {r[2] for r in rows})
    att = {t: 1.0 for t in teams}
    dfn = {t: 1.0 for t in teams}
    W = sum(r[0] for r in rows)
    c_home = sum(r[0] * r[3] for r in rows) / W
    c_away = sum(r[0] * r[4] for r in rows) / W
    games = {t: 0.0 for t in teams}
    for w, h, a, *_ in rows:
        games[h] += w
        games[a] += w

    for _ in range(iters):
        m_avg = (c_home + c_away) / 2  # gole przeciętnej drużyny na mecz
        # atak
        for t in teams:
            scored = expected = 0.0
            for w, h, a, hg, ag in rows:
                if h == t:
                    scored += w * hg
                    expected += w * c_home * dfn[a]
                elif a == t:
                    scored += w * ag
                    expected += w * c_away * dfn[h]
            att[t] = (scored + prior * m_avg) / (expected + prior * m_avg)
        # obrona
        for t in teams:
            conc = expected = 0.0
            for w, h, a, hg, ag in rows:
                if h == t:
                    conc += w * ag
                    expected += w * c_away * att[a]
                elif a == t:
                    conc += w * hg
                    expected += w * c_home * att[h]
            dfn[t] = (conc + prior * m_avg) / (expected + prior * m_avg)
        # normalizacja (średnia geometryczna = 1) i stałe ligi
        ga = math.exp(sum(math.log(v) for v in att.values()) / len(teams))
        gd = math.exp(sum(math.log(v) for v in dfn.values()) / len(teams))
        for t in teams:
            att[t] /= ga
            dfn[t] /= gd
        c_home = sum(w * hg for w, h, a, hg, ag in rows) / sum(w * att[h] * dfn[a] for w, h, a, hg, ag in rows)
        c_away = sum(w * ag for w, h, a, hg, ag in rows) / sum(w * att[a] * dfn[h] for w, h, a, hg, ag in rows)

    base = {code: sum(f(hg, ag) for _, _, _, hg, ag in data) / len(data)
            for code, (_, f) in MARKETS.items()}
    return TeamModel(att, dfn, c_home, c_away, rho, games, base)


@dataclass
class Pick:
    market: str
    prob: float
    edge: float            # prob minus częstość tego rynku w lidze
    label: str             # tekst na stronę
    confidence: str        # "WYSOKA" / "SREDNIA"


def choose_pick(p: Prediction, base_rates: dict, candidates=DEFAULT_CANDIDATES,
                min_prob: float = 0.62, hot_prob: float = 0.72,
                min_edge: float = 0.0, mode: str = "prob",
                min_games: float = 5.0, **smart) -> Optional[Pick]:
    """Wybiera typ albo zwraca None (brak wyraźnej przewagi -> bez typu).

    mode="prob":  rynek o najwyższym prawdopodobieństwie (w praktyce prawie zawsze 1X/X2).
    mode="edge":  rynek, w którym model najbardziej odbiega od średniej ligi.
    mode="smart": unika typów z kursem ~1.05 - kolejność:
        1) gole (Over 2.5 / BTTS), jeśli prob >= goals_min
        2) czysta wygrana, jeśli prob >= win_min
        3) podwójna szansa 1X/X2 tylko w przedziale dc_min..dc_max
       i żaden typ powyżej max_prob (uczciwy kurs poniżej ~1.22 nic nie daje).
    """
    if p is None or min(p.n_home, p.n_away) < min_games:
        return None
    if mode == "smart":
        return _smart_pick(p, base_rates, **smart)
    opts = []
    for code in candidates:
        prob = p.markets[code]
        edge = prob - base_rates.get(code, 0.5)
        if prob >= min_prob and edge >= min_edge:
            opts.append((prob if mode == "prob" else edge, code, prob, edge))
    if not opts:
        return None
    _, code, prob, edge = max(opts)
    return Pick(code, prob, edge, MARKETS[code][0],
                "WYSOKA" if prob >= hot_prob else "SREDNIA")


def _smart_pick(p, base_rates, goals=("OVER_2_5", "BTTS_YES"), goals_min=0.68,
                goals_hot=0.75, win_min=0.60, win_hot=0.70, dc_min=0.70,
                dc_max=0.80, max_prob=0.82, use_win=True,
                order=("goals", "win", "dc")):
    """order: kolejność sprawdzania rodzajów typu ("win", "dc", "goals")."""
    mk = p.markets

    def make(code, hot):
        prob = mk[code]
        return Pick(code, prob, prob - base_rates.get(code, 0.5), MARKETS[code][0],
                    "WYSOKA" if prob >= hot else "SREDNIA")

    for kind in order:
        if kind == "goals":
            g = [(mk[c], c) for c in goals if goals_min <= mk[c] <= max_prob]
            if g:
                return make(max(g)[1], goals_hot)
        elif kind == "win" and use_win:
            w = [(mk[c], c) for c in ("HOME", "AWAY") if win_min <= mk[c] <= max_prob]
            if w:
                return make(max(w)[1], win_hot)
        elif kind == "dc":
            d = [(mk[c], c) for c in ("DC_1X", "DC_X2") if dc_min <= mk[c] <= dc_max]
            if d:
                return make(max(d)[1], 2.0)      # podpórka nigdy nie jest HOT
    return None


def prompt_block(p: Prediction, pick: Optional[Pick]) -> str:
    """Tekst z liczbami modelu do wklejenia w prompt GPT."""
    mk = p.markets
    lines = [
        "WYNIKI MODELU STATYSTYCZNEGO (nie zmieniaj tych liczb ani typu):",
        f"- Spodziewane gole: {p.home} {p.lam_home:.2f}, {p.away} {p.lam_away:.2f}",
        f"- 1X2: {mk['HOME']:.0%} / {mk['DRAW']:.0%} / {mk['AWAY']:.0%}",
        f"- Powyżej 2.5 gola: {mk['OVER_2_5']:.0%}, BTTS: {mk['BTTS_YES']:.0%}",
        f"- Najbardziej prawdopodobny wynik: {p.most_likely_score()}",
    ]
    if pick:
        lines.append(f"- TYP: {pick.label} (prawdopodobieństwo {pick.prob:.0%}, "
                     f"pewność {pick.confidence})")
    else:
        lines.append("- TYP: brak - model nie widzi wyraźnej przewagi")
    return "\n".join(lines)
