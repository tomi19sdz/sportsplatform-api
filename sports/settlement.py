"""
Automatyczne rozliczanie typów na podstawie linii "PROGNOZA: ..." z analizy AI.

Czysty Python (bez zależności od Django), żeby dało się go łatwo testować.

    legs, op = parse_pick("BTTS oraz Powyżej 2.5 goli", "Bologna FC 1909", "AC Monza")
    settle(legs, op, 2, 1)  # -> "WON"

Obsługiwane rynki (kod, parametr):
    OVER / UNDER (linia, np. 2.5)         - suma goli w meczu
    TEAM_OVER / TEAM_UNDER ("H"/"A", linia) - gole jednej drużyny
    BTTS_YES / BTTS_NO
    DC_1X / DC_X2 / DC_12                 - podwójna szansa
    HOME_WIN / AWAY_WIN / DRAW
Kilka rynków w jednym typie łączy się przez AND ("oraz", "i", ",", "a")
albo OR ("lub"). Gdy typu nie da się jednoznacznie odczytać, parse_pick
zwraca (None, None) - taki mecz trzeba rozliczyć ręcznie.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Optional

WON, LOST = "WON", "LOST"


@dataclass(frozen=True)
class Leg:
    market: str
    side: Optional[str] = None   # "H" / "A" dla rynków drużynowych
    line: Optional[float] = None

    def __str__(self):
        s = self.market
        if self.side:
            s += f"[{self.side}]"
        if self.line is not None:
            s += f" {self.line}"
        return s


# ---------------------------------------------------------------- pomocnicze

def _norm(s: str) -> str:
    """Małe litery, bez polskich znaków i akcentów (Atlético -> atletico)."""
    s = s.lower().replace("ł", "l")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


_STOP = {"fc", "cf", "ac", "as", "sc", "afc", "club", "de", "del", "la", "le",
         "the", "city", "united", "real", "calcio", "rc", "osc", "ud", "sv",
         "vfb", "vfl", "tsg", "rcd", "ssc", "us", "cd", "sd", "ca", "and", "of",
         "1.", "fk", "sk", "nk", "bk", "if", "kv", "krc", "ss", "acf", "uc",
         "alsace"}


def _stems(team: str) -> list[str]:
    """Rdzenie nazwy drużyny odporne na odmianę (Lechia -> 'lech' łapie 'LECHII')."""
    out = []
    for tok in re.findall(r"[a-z0-9]+", _norm(team)):
        if tok in _STOP or tok.isdigit() or len(tok) < 3:
            continue
        out.append(tok[: max(3, len(tok) - 2)] if len(tok) > 4 else tok)
    return out


def _team_hits(text: str, team: str) -> list[int]:
    """Pozycje w tekście, w których pada nazwa drużyny."""
    hits = []
    for st in _stems(team):
        for m in re.finditer(r"\b" + re.escape(st), text):
            hits.append(m.start())
    return hits


def _nearest_side(text: str, pos: int, home: str, away: str,
                  window: int = 60) -> Optional[str]:
    """Która drużyna jest wymieniona najbliżej pozycji `pos`."""
    best, best_d = None, window + 1
    for side, team in (("H", home), ("A", away)):
        for h in _team_hits(text, team):
            d = abs(h - pos)
            if d < best_d:
                best, best_d = side, d
    return best


def extract_pick(content: str) -> Optional[str]:
    """Wyciąga treść ostatniej linii 'PROGNOZA: ...' z analizy."""
    found = re.findall(r"PROGNOZA\s*:\s*\**\s*([^\n]+)", content or "", re.IGNORECASE)
    if not found:
        # starszy format promptu z repozytorium
        found = re.findall(r"Proponowany typ:\**\s*([^\n]+)", content or "", re.IGNORECASE)
    return found[-1].strip(" *.") if found else None


def _only_side(text: str, home: str, away: str) -> Optional[str]:
    """'H'/'A', jeśli w tekście pada nazwa tylko jednej z drużyn."""
    h, a = bool(_team_hits(text, home)), bool(_team_hits(text, away))
    return "H" if h and not a else ("A" if a and not h else None)


# --------------------------------------------------------------- parsowanie

_NUM = r"(\d+(?:[.,]5)?)"
_CODE_RX = (r"\b1x\b", r"\b(?:x2|2x)\b", r"\(12\)")
_PATTERNS = [
    # (regex, funkcja tworząca Leg z dopasowania)
    (r"\b(?:btts|obie druzyny|oba zespoly|obydwie druzyny|oba druzyny|obydwa zespoly)"
     r"[^,;]{0,25}?\bnie\s+strzel",
     lambda m, c: Leg("BTTS_NO")),
    (r"\bbtts\s*[:\-–]?\s*\(?\s*nie\b", lambda m, c: Leg("BTTS_NO")),
    (r"\bbtts\b|\b(?:obie druzyny|oba zespoly|obydwie druzyny|oba druzyny|obydwa zespoly)"
     r"(?:\s+\w+)?\s+strzel",
     lambda m, c: Leg("BTTS_YES")),
    (r"\b(?:powyzej|ponad|over|wiecej niz)\s*" + _NUM, lambda m, c: c("OVER", m)),
    (r"\b(?:ponizej|under|mniej niz)\s*" + _NUM, lambda m, c: c("UNDER", m)),
    (r"\b1x\b", lambda m, c: c("DC_1X", m)),
    (r"\b(?:x2|2x)\b", lambda m, c: c("DC_X2", m)),
    (r"\(12\)", lambda m, c: Leg("DC_12")),
    (r"(?:wygra(?:wa)?|wygrana|zwyciestwo)\s+lub\s+(?:zremisuje|remisuje|remis)"
     r"|nie\s+przegra|lub\s+remis|\w+\s+lub\s+remis", lambda m, c: c("DC_WORDS", m)),
    (r"\b(?:wygra|wygrywa|wygrana|zwyciestwo|zwyciezy|zwycieza)\b",
     lambda m, c: c("WIN_WORDS", m)),
    (r"\bremis\b", lambda m, c: Leg("DRAW")),
]


def parse_pick(pick: str, home: str, away: str):
    """Zwraca (lista Leg, 'AND'/'OR') albo (None, None), gdy typ jest niejasny."""
    if not pick:
        return None, None
    text = _norm(pick)
    found = []          # (start, end, Leg, rodzaj: "code" / "dcw" / "")
    skipped = False
    taken = [False] * len(text)

    def ctx(kind, m):
        pos = m.start()
        line = float(m.group(1).replace(",", ".")) if m.groups() and m.group(1) else None
        if kind in ("OVER", "UNDER"):
            # "Frosinone strzeli więcej niż 1.5 gola" -> rynek drużynowy
            before = text[max(0, pos - 40):pos]
            if "strzel" in before:
                side = _nearest_side(text, pos, home, away)
                if side:
                    return Leg("TEAM_" + kind, side, line)
            return Leg(kind, None, line)
        if kind in ("DC_1X", "DC_X2"):
            # Kod bywa przypisany do drużyny gości ("1X dla Atlético",
            # "WOLVERHAMPTON 1X" przy Wolves na wyjeździe) - wtedy to X2.
            # 1) drużyna wymieniona zaraz PO kodzie, 2) jedyna drużyna w typie.
            after = text[m.end():m.end() + 45]
            side = _only_side(after, home, away) or _only_side(text, home, away)
            if side == "A":
                return Leg("DC_X2")
            if side == "H":
                return Leg("DC_1X")
            return Leg(kind)
        side = _nearest_side(text, pos, home, away)
        if side is None:
            if re.search(r"gospodarz", text):
                side = "H"
            elif re.search(r"\bgosc|\bgoscie", text):
                side = "A"
        if kind == "DC_WORDS":
            return {"H": Leg("DC_1X"), "A": Leg("DC_X2")}.get(side, "SKIP")
        if kind == "WIN_WORDS":
            return {"H": Leg("HOME_WIN"), "A": Leg("AWAY_WIN")}.get(side, "SKIP")
        return None

    for rx, make in _PATTERNS:
        for m in re.finditer(rx, text):
            if any(taken[m.start():m.end()]):
                continue
            leg = make(m, ctx)
            if leg is None:
                return None, None
            for i in range(m.start(), m.end()):
                taken[i] = True
            if leg == "SKIP":              # "wygra"/"nie przegra" bez drużyny
                skipped = True
                continue
            kind = ("code" if rx in _CODE_RX else
                    "dcw" if "przegra" in rx else "")
            found.append((m.start(), m.end(), leg, kind))

    if not found:
        return None, None
    found.sort(key=lambda x: x[0])

    # Rynek wyniku opisany i kodem, i słowami - jedna noga, nie dwie.
    # Słowny opis podwójnej szansy z nazwą drużyny ("Belgia wygra lub zremisuje
    # (1X)" przy Belgii na wyjeździe) jest pewniejszy niż kod, który LLM myli.
    # Kod jest pewniejszy niż samo "wygra" ("1X, prawdopodobne zwycięstwo Lazio").
    result_mk = {"DC_1X", "DC_X2", "DC_12", "HOME_WIN", "AWAY_WIN", "DRAW"}
    if any(f[3] == "dcw" for f in found):
        found = [f for f in found if f[3] == "dcw" or f[2].market not in result_mk]
    elif any(f[3] == "code" for f in found):
        found = [f for f in found if f[3] == "code" or f[2].market not in result_mk]

    if not found or (skipped and not any(f[3] for f in found)):
        return None, None

    # duplikaty (ten sam rynek opisany dwa razy)
    uniq = []
    for f in found:
        if f[2] not in [u[2] for u in uniq]:
            uniq.append(f)
    legs = [f[2] for f in uniq]
    if len(legs) == 1:
        return legs, "AND"

    # spójnik między kolejnymi nogami, poza nawiasami
    ops = set()
    for a, b in zip(uniq, uniq[1:]):
        between = re.sub(r"\([^)]*\)", " ", text[a[1]:b[0]])
        ops.add("OR" if re.search(r"\blub\b", between) else "AND")
    if len(ops) > 1:
        return None, None                  # mieszane AND/OR - do ręcznej oceny
    return legs, ops.pop()


# --------------------------------------------------------------- rozliczanie

def _leg_won(leg: Leg, h: int, a: int) -> bool:
    t = h + a
    m = leg.market
    if m == "OVER":
        return t > leg.line
    if m == "UNDER":
        return t < leg.line
    if m in ("TEAM_OVER", "TEAM_UNDER"):
        g = h if leg.side == "H" else a
        return g > leg.line if m == "TEAM_OVER" else g < leg.line
    if m == "BTTS_YES":
        return h > 0 and a > 0
    if m == "BTTS_NO":
        return h == 0 or a == 0
    if m == "DC_1X":
        return h >= a
    if m == "DC_X2":
        return a >= h
    if m == "DC_12":
        return h != a
    if m == "HOME_WIN":
        return h > a
    if m == "AWAY_WIN":
        return a > h
    if m == "DRAW":
        return h == a
    raise ValueError(f"Nieznany rynek: {m}")


def settle(legs, op, home_score: int, away_score: int) -> Optional[str]:
    if not legs or home_score is None or away_score is None:
        return None
    res = [_leg_won(l, home_score, away_score) for l in legs]
    ok = all(res) if op == "AND" else any(res)
    return WON if ok else LOST


def describe(legs, op) -> str:
    if not legs:
        return "NIEROZPOZNANY"
    return f" {op} ".join(str(l) for l in legs)
