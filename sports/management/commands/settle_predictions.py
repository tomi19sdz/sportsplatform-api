"""
Automatyczne rozliczanie typów zakończonych meczów.

    python manage.py settle_predictions --dry-run      # tylko pokaż, nic nie zapisuj
    python manage.py settle_predictions                # rozlicz mecze bez statusu
    python manage.py settle_predictions --overwrite    # przelicz też ręcznie ustawione
    python manage.py settle_predictions --days 7       # tylko ostatnie 7 dni

Typ jest brany z linii "PROGNOZA: ..." ostatniej zatwierdzonej analizy.
Wynik: prediction_status = WINNER (trafiony) / WRONG (nietrafiony) /
NOPICK (analiza bez typu - model nie widział wyraźnej przewagi).
Typy, których nie da się jednoznacznie odczytać, zostają bez statusu
i są wypisane na końcu - te trzeba rozliczyć ręcznie w adminie.

Na PythonAnywhere dodaj jako zadanie cykliczne (Tasks), np. co godzinę,
po komendzie aktualizującej wyniki meczów.
"""
import re
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from sports.models import Match
from sports.settlement import extract_pick, parse_pick, settle, describe, WON

STATUS = {WON: "WINNER"}


class Command(BaseCommand):
    help = "Rozlicza typy (PROGNOZA) zakończonych meczów na podstawie wyniku."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--overwrite", action="store_true",
                            help="przelicz także mecze z już ustawionym statusem")
        parser.add_argument("--days", type=int, default=None)

    def handle(self, *args, dry_run=False, overwrite=False, days=None, **kw):
        qs = (Match.objects.filter(status="FINISHED")
              .exclude(home_score__isnull=True).exclude(away_score__isnull=True))
        if not overwrite:
            qs = qs.filter(prediction_status__isnull=True)
        if days:
            qs = qs.filter(match_date__gte=timezone.now() - timedelta(days=days))

        changed, same, unclear = 0, 0, []
        for m in qs.prefetch_related("analyses"):
            analyses = sorted(m.analyses.all(), key=lambda a: a.id)
            approved = [a for a in analyses if a.is_approved] or analyses
            if not approved:
                continue
            pick = extract_pick(approved[-1].content)
            legs, op = parse_pick(pick, m.home_team, m.away_team)
            result = settle(legs, op, m.home_score, m.away_score)
            label = f"{m.home_team} {m.home_score}:{m.away_score} {m.away_team}"
            if result is None:
                if pick and re.match(r"\s*(brak|no bet)", pick, re.IGNORECASE):
                    new = "NOPICK"          # model nie dał typu -> "Analiza bez typu"
                else:
                    unclear.append(f"{label} | {pick!r}")
                    continue
            else:
                new = STATUS.get(result, "WRONG")
            if m.prediction_status == new:
                same += 1
                continue
            self.stdout.write(f"{label} | {pick} | {describe(legs, op)} | "
                              f"{m.prediction_status or '-'} -> {new}")
            if not dry_run:
                m.prediction_status = new
                m.save(update_fields=["prediction_status"])
            changed += 1

        verb = "Do zmiany" if dry_run else "Zmieniono"
        self.stdout.write(self.style.SUCCESS(
            f"{verb}: {changed}, bez zmian: {same}, do ręcznej oceny: {len(unclear)}"))
        for u in unclear:
            self.stdout.write(self.style.WARNING(f"  ? {u}"))
