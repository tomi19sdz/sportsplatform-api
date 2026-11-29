"""
Backtest modelu NA PRAWDZIWYCH KURSACH z football-data.co.uk.

Pliki CSV sezonu (np. https://www.football-data.co.uk/mmz4281/2627/E0.csv)
wgraj do  data/odds/  (E0.csv, E1.csv, SP1.csv, D1.csv, I1.csv, F1.csv, N1.csv, P1.csv).

    python manage.py odds_backtest --from 2026-10-01

Dla każdego typu liczy: trafność, średni kurs bukmachera i ZWROT (ROI) -
ile zostałoby z każdych postawionych 100 zł. ROI > 0 = typy zarabiają.
Kursy: średnia rynkowa (Avg*) z momentu zbierania danych przez serwis
(piątek / wtorek przed meczem) oraz kursy zamknięcia (AvgC*), jeśli są.
"""
from __future__ import annotations

import csv
import difflib
import math
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from sports import fd_data
from sports.backtest import run_predictions, CONFIGS
from sports.model import choose_pick, _to_date

FILES = {"PL": "E0", "ELC": "E1", "PD": "SP1", "BL1": "D1", "SA": "I1",
         "FL1": "F1", "DED": "N1", "PPL": "P1"}

# skróty z football-data.co.uk -> fragment pełnej nazwy z football-data.org
ALIASES = {
    "man united": "manchester united", "man city": "manchester city",
    "nott'm forest": "nottingham forest", "wolves": "wolverhampton",
    "qpr": "queens park rangers", "west brom": "west bromwich",
    "sheffield weds": "sheffield wednesday", "ath madrid": "atletico madrid",
    "ath bilbao": "athletic", "sociedad": "real sociedad", "betis": "real betis",
    "espanol": "espanyol", "celta": "celta vigo", "vallecano": "rayo vallecano",
    "la coruna": "deportivo la coruna", "paris sg": "paris saint germain",
    "st etienne": "saint etienne", "m'gladbach": "monchengladbach",
    "ein frankfurt": "eintracht frankfurt", "fc koln": "koln", "hamburg": "hamburger",
    "inter": "internazionale", "milan": "ac milan", "roma": "as roma",
    "sp lisbon": "sporting", "sp braga": "braga", "for sittard": "fortuna sittard",
    "go ahead eagles": "go ahead", "nijmegen": "nec", "psv eindhoven": "psv",
    "ajax": "afc ajax", "az alkmaar": "az", "twente": "twente",
}


_STOP = {"fc", "cf", "afc", "sc", "ac", "as", "ssc", "us", "cd", "ud", "rc", "rcd", "sv",
         "tsg", "vfb", "vfl", "club", "de", "calcio", "1909", "1913", "1907", "65", "1", "fk", "sk"}


def _tokens(name: str) -> set:
    s = unicodedata.normalize("NFKD", name.lower().replace("ł", "l"))
    s = "".join(c for c in s if not unicodedata.combining(c)).strip()
    s = ALIASES.get(s, s)
    return {t for t in re.sub(r"[^a-z0-9 ]", " ", s).split() if t not in _STOP}


def _sim(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    overlap = len(ta & tb) / min(len(ta), len(tb))
    ratio = difflib.SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
    return max(overlap, ratio)


def _f(row, *keys):
    for k in keys:
        v = (row.get(k) or "").strip()
        if v:
            try:
                return float(v)
            except ValueError:
                pass
    return None


def load_odds(folder: Path):
    """code -> lista dict(date, home, away, H, D, A, O25, U25, CH, CD, CA)"""
    out = {}
    for code, name in FILES.items():
        p = folder / f"{name}.csv"
        if not p.exists():
            continue
        rows = []
        with open(p, encoding="utf-8-sig", errors="replace") as fh:
            for r in csv.DictReader(fh):
                try:
                    d = datetime.strptime(r["Date"].strip(), "%d/%m/%Y").date()
                except (ValueError, KeyError):
                    try:
                        d = datetime.strptime(r["Date"].strip(), "%d/%m/%y").date()
                    except Exception:
                        continue
                rows.append(dict(
                    date=d, home=r.get("HomeTeam", ""), away=r.get("AwayTeam", ""),
                    H=_f(r, "AvgH", "B365H", "PSH"), D=_f(r, "AvgD", "B365D", "PSD"),
                    A=_f(r, "AvgA", "B365A", "PSA"),
                    O25=_f(r, "Avg>2.5", "B365>2.5", "P>2.5"),
                    U25=_f(r, "Avg<2.5", "B365<2.5", "P<2.5"),
                    CH=_f(r, "AvgCH", "B365CH", "PSCH"), CD=_f(r, "AvgCD", "B365CD", "PSCD"),
                    CA=_f(r, "AvgCA", "B365CA", "PSCA"),
                    CO25=_f(r, "AvgC>2.5", "B365C>2.5"), CU25=_f(r, "AvgC<2.5", "B365C<2.5"),
                ))
        out[code] = rows
    return out


def attach_odds(recs, odds_by_code):
    """Dopasowuje kursy do rekordów backtestu (ta sama liga, data +-1 dzień, nazwy)."""
    idx = defaultdict(list)
    for code, rows in odds_by_code.items():
        for r in rows:
            idx[(code, r["date"])].append(r)
    hit = 0
    for rec in recs:
        cands = []
        for dd in (rec["date"], rec["date"] - timedelta(days=1), rec["date"] + timedelta(days=1)):
            cands += idx.get((rec["code"], dd), [])
        best, score = None, 0.0
        for r in cands:
            s = _sim(rec["m"]["home"], r["home"]) + _sim(rec["m"]["away"], r["away"])
            if s > score:
                best, score = r, s
        if best and score >= 1.0:
            rec["odds"] = best
            hit += 1
    return hit


def _price(market, o, closing=False):
    """Kurs bukmachera dla rynku (podwójna szansa liczona z 1X2)."""
    H, D, A = (o["CH"], o["CD"], o["CA"]) if closing else (o["H"], o["D"], o["A"])
    O, U = (o["CO25"], o["CU25"]) if closing else (o["O25"], o["U25"])
    if market == "HOME":
        return H
    if market == "AWAY":
        return A
    if market == "DRAW":
        return D
    if None in (H, D, A):
        return None
    if market == "DC_1X":
        return 1 / (1 / H + 1 / D)
    if market == "DC_X2":
        return 1 / (1 / A + 1 / D)
    if market == "DC_12":
        return 1 / (1 / H + 1 / A)
    if market == "OVER_2_5":
        return O
    if market == "UNDER_2_5":
        return U
    return None


def _won(market, hg, ag):
    from sports.model import MARKETS
    return MARKETS[market][1](hg, ag)


def _line(name, bets):
    if not bets:
        return f"   {name:<38}{0:>5}"
    n = len(bets)
    hit = 100 * sum(w for w, _ in bets) / n
    avg = sum(o for _, o in bets) / n
    roi = 100 * sum((o if w else 0) - 1 for w, o in bets) / n
    return f"   {name:<38}{n:>5}{hit:>8.0f}%{avg:>8.2f}{roi:>+9.1f}%"


def value_pick(rec, min_edge, markets=("HOME", "AWAY", "DC_1X", "DC_X2", "OVER_2_5", "UNDER_2_5"),
               max_odds=4.0):
    """Typ 'value': rynek, gdzie prob_modelu * kurs - 1 jest największe i >= min_edge."""
    best = None
    for mk in markets:
        price = _price(mk, rec["odds"])
        if not price or price > max_odds:
            continue
        ev = rec["p"].markets[mk] * price - 1
        if ev >= min_edge and (best is None or ev > best[0]):
            best = (ev, mk, price)
    return best


def report(recs):
    rr = [r for r in recs if "odds" in r]
    out = [f"Mecze z kursami: {len(rr)} (z {len(recs)} w backteście)"]
    if not rr:
        return "\n".join(out + ["Brak dopasowanych kursów - sprawdź pliki w data/odds/"])

    # A. model vs bukmacher (1X2)
    ll_m = ll_b = 0.0
    n = 0
    for r in rr:
        o = r["odds"]
        if None in (o["H"], o["D"], o["A"]):
            continue
        s = 1 / o["H"] + 1 / o["D"] + 1 / o["A"]
        book = {"HOME": 1 / o["H"] / s, "DRAW": 1 / o["D"] / s, "AWAY": 1 / o["A"] / s}
        hg, ag = r["m"]["hg"], r["m"]["ag"]
        res = "HOME" if hg > ag else "AWAY" if ag > hg else "DRAW"
        ll_m -= math.log(max(r["p"].markets[res], 1e-9))
        ll_b -= math.log(max(book[res], 1e-9))
        n += 1
    out += ["", "A. Kto lepiej przewiduje 1X2 (log-loss, niżej = lepiej)",
            f"   model {ll_m/n:.3f}   bukmacherzy (średnia rynkowa) {ll_b/n:.3f}"]

    # B. typy modelu z prawdziwymi kursami
    out += ["", "B. Typy modelu na prawdziwych kursach        typów trafność  śr.kurs   ZWROT",
            "   (kursy średnie rynkowe; ZWROT = zysk/strata na każde postawione 100 zł)"]
    for name, kw in CONFIGS:
        bets, per_mk = [], defaultdict(list)
        for r in rr:
            pk = choose_pick(r["p"], r["base"], **kw)
            if not pk:
                continue
            price = _price(pk.market, r["odds"])
            if not price:
                continue
            w = _won(pk.market, r["m"]["hg"], r["m"]["ag"])
            bets.append((w, price))
            per_mk[pk.market].append((w, price))
        out.append(_line(name, bets))
        for mk, b in sorted(per_mk.items(), key=lambda kv: -len(kv[1])):
            out.append("      " + _line(mk, b).strip())

    # C. typy 'value' - tylko gdy model widzi więcej niż kurs
    out += ["", "C. Typy VALUE (model daje więcej niż wynika z kursu)  typów trafność śr.kurs  ZWROT"]
    for edge in (0.03, 0.07, 0.12, 0.20):
        bets, per_mk = [], defaultdict(list)
        for r in rr:
            v = value_pick(r, edge)
            if v:
                _, mk, price = v
                w = _won(mk, r["m"]["hg"], r["m"]["ag"])
                bets.append((w, price))
                per_mk[mk].append((w, price))
        out.append(_line(f"przewaga >= {int(edge*100)}%", bets))
        for mk, b in sorted(per_mk.items(), key=lambda kv: -len(kv[1])):
            out.append("      " + _line(mk, b).strip())

    # D. kursy zamknięcia (CLV) dla V2
    clv = []
    for r in rr:
        pk = choose_pick(r["p"], r["base"], mode="smart", order=("win", "dc"), win_min=0.55)
        if pk:
            a, c = _price(pk.market, r["odds"]), _price(pk.market, r["odds"], closing=True)
            if a and c:
                clv.append(a / c - 1)
    if clv:
        out += ["", "D. Ruch kursów dla typów V2 (dodatni = rynek potem 'zgodził się' z modelem)",
                f"   {len(clv)} typów, średnio {100*sum(clv)/len(clv):+.1f}% "
                f"(kurs przy zbieraniu danych vs kurs zamknięcia)"]
    out += ["", "Uwaga: przy ~200 typach różnica ZWROTU +-5% to wciąż w dużej mierze przypadek."]
    return "\n".join(out)


def main(date_from="2026-10-01", folder=None):
    folder = Path(folder) if folder else fd_data.cache_dir().parent / "odds"
    data = {c: fd_data.load(c) for c in FILES}
    data = {c: m for c, m in data.items() if m}
    recs = run_predictions(data, date_from)
    odds = load_odds(folder)
    matched = attach_odds(recs, odds)
    head = (f"Pliki z kursami: {', '.join(FILES[c] for c in odds) or 'BRAK'} (folder {folder})\n"
            f"Dopasowano kursy do {matched} z {len(recs)} meczów\n")
    return head + "\n" + report(recs)
