"""python manage.py podglad_modelu - pokazuje, co model wybierze dla nadchodzących meczów (bez GPT, za darmo)."""
from django.core.management.base import BaseCommand
from django.utils import timezone

from sports.models import Match
from sports.predict import model_for_match


class Command(BaseCommand):
    help = "Podgląd typów modelu dla nadchodzących meczów z bazy."

    def handle(self, *args, **kw):
        qs = Match.objects.filter(match_date__gte=timezone.now()).order_by("match_date")[:60]
        for m in qs:
            try:
                r = model_for_match(m)
            except Exception as e:
                r = None
                self.stdout.write(f"BŁĄD {m}: {e}")
            if r is None:
                self.stdout.write(f"{m.match_date:%d.%m %H:%M} {m.home_team} - {m.away_team} [{m.league}]: poza modelem")
                continue
            p, pk = r["prediction"], r["pick"]
            typ = f"{pk.label} {pk.prob:.0%}{' HOT' if r['hot'] else ''}" if pk else "brak typu"
            self.stdout.write(f"{m.match_date:%d.%m %H:%M} {m.home_team} - {m.away_team}: "
                              f"1X2 {p.markets['HOME']:.0%}/{p.markets['DRAW']:.0%}/{p.markets['AWAY']:.0%}, "
                              f"O2.5 {p.markets['OVER_2_5']:.0%} -> {typ}")
