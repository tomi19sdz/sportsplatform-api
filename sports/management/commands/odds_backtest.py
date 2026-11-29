"""python manage.py odds_backtest --from 2026-10-01  - backtest na prawdziwych kursach (data/odds/*.csv)"""
from django.core.management.base import BaseCommand

from sports.odds_backtest import main


class Command(BaseCommand):
    help = "Backtest modelu na prawdziwych kursach z football-data.co.uk"

    def add_arguments(self, parser):
        parser.add_argument("--from", dest="date_from", default="2026-10-01")
        parser.add_argument("--folder", default=None)

    def handle(self, *args, date_from, folder, **kw):
        self.stdout.write(main(date_from, folder))
