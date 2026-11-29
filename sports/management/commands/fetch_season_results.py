"""python manage.py fetch_season_results - pobiera wyniki sezonu do cache (raz dziennie)."""
from django.core.management.base import BaseCommand

from sports import fd_data


class Command(BaseCommand):
    help = "Pobiera wszystkie mecze sezonu z football-data.org (darmowy plan) do data/football_data/"

    def add_arguments(self, parser):
        parser.add_argument("--season", type=int, default=None,
                            help="rok startu sezonu, np. 2026 (domyślnie bieżący)")
        parser.add_argument("--only", nargs="*", default=None, help="np. PL SA")

    def handle(self, *args, season=None, only=None, **kw):
        fd_data.refresh_all(codes=only, season=season, log=self.stdout.write)
        self.stdout.write(self.style.SUCCESS(f"Zapisano w {fd_data.cache_dir()}"))
