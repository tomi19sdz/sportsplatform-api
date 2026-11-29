"""
Przelicza analizy NADCHODZĄCYCH meczów (jeszcze nie rozpoczętych) nowym modelem.

    python manage.py przelicz_nadchodzace --dry-run     # tylko pokaż listę, bez GPT
    python manage.py przelicz_nadchodzace               # przelicz mecze z najbliższych 3 dni
    python manage.py przelicz_nadchodzace --hours 24    # tylko najbliższa doba

Dla każdego meczu z ligi obsługiwanej przez model: generuje nową analizę
(model + GPT) i podmienia treść ostatniej analizy oraz pewność / etykietę HOT.
Mecze, które zaczynają się za mniej niż 15 minut, są pomijane.
Status zatwierdzenia (is_approved) zostaje bez zmian.
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from sports.models import Match, Analysis
from sports.predict import model_for_match
from sports.utils import wygeneruj_analize_ai

BLEDY = ("Wystąpił błąd komunikacji", "Błąd konfiguracji", "Błąd: Analiza ucinana")


class Command(BaseCommand):
    help = "Przelicza analizy nadchodzących meczów nowym modelem."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--hours", type=int, default=72)

    def handle(self, *args, dry_run=False, hours=72, **kw):
        teraz = timezone.now()
        qs = Match.objects.filter(
            match_date__gte=teraz + timedelta(minutes=15),
            match_date__lte=teraz + timedelta(hours=hours),
        ).order_by("match_date")

        zrobione = pominiete = bledy = 0
        for m in qs:
            dane_modelu = model_for_match(m)
            opis = f"{m.match_date:%d.%m %H:%M} {m.home_team} - {m.away_team}"
            if dane_modelu is None:
                pominiete += 1
                self.stdout.write(f"  pomijam (poza modelem): {opis}")
                continue
            pick = dane_modelu["pick"]
            typ = pick.label if pick else "brak typu"
            if dry_run:
                self.stdout.write(f"  przeliczę: {opis} -> {typ}")
                zrobione += 1
                continue

            nazwa = f"{m.home_team} vs {m.away_team} w lidze {m.league}"
            dane_ai = wygeneruj_analize_ai(nazwa, dane_modelu=dane_modelu)
            if any(b in dane_ai["tekst"] for b in BLEDY):
                bledy += 1
                self.stdout.write(self.style.ERROR(f"  błąd GPT, zostawiam starą analizę: {opis}"))
                continue

            analiza = m.analyses.order_by("-id").first()
            if analiza:
                analiza.content = dane_ai["tekst"]
                analiza.save(update_fields=["content"])
            else:
                Analysis.objects.create(match=m, content=dane_ai["tekst"])
            Match.objects.filter(id=m.id).update(
                confidence_score=dane_ai["pewnosc"],
                is_valuebet=dane_ai["is_valuebet"],
                value_percentage=dane_ai["value_percentage"],
            )
            zrobione += 1
            self.stdout.write(self.style.SUCCESS(f"  OK: {opis} -> {typ}"))

        slowo = "Do przeliczenia" if dry_run else "Przeliczono"
        self.stdout.write(f"{slowo}: {zrobione}, poza modelem: {pominiete}, błędy: {bledy}")
