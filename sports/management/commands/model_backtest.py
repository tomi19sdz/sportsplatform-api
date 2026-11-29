"""
python manage.py model_backtest --from 2026-10-01
python manage.py model_backtest --from 2026-10-01 --site sports/fixtures/historia_paz_lis_2026.txt
python manage.py model_backtest --from 2026-10-01 --site db      # typy strony z bazy
"""
from django.core.management.base import BaseCommand

from sports import fd_data
from sports.backtest import run_predictions, report, load_site_fixture
from sports.model import _to_date


class Command(BaseCommand):
    help = "Backtest modelu Poissona na wynikach z cache (bez wycieku danych)."

    def add_arguments(self, parser):
        parser.add_argument("--from", dest="date_from", default="2026-10-01")
        parser.add_argument("--to", dest="date_to", default=None)
        parser.add_argument("--site", default=None)
        parser.add_argument("--half-life", type=float, default=90)
        parser.add_argument("--prior", type=float, default=4)

    def handle(self, *args, date_from, date_to, site, half_life, prior, **kw):
        data = {c: fd_data.load(c) for c in fd_data.COMPETITIONS}
        data = {c: m for c, m in data.items() if m}
        if not data:
            self.stdout.write(self.style.ERROR(
                "Brak danych. Najpierw: python manage.py fetch_season_results"))
            return
        recs = run_predictions(data, date_from, date_to, half_life=half_life, prior=prior)
        rows = None
        if site == "db":
            rows = self._site_from_db(date_from)
        elif site:
            rows = load_site_fixture(site)
        self.stdout.write(report(recs, rows))

    def _site_from_db(self, date_from):
        from sports.models import Match
        from sports.settlement import extract_pick
        rows = []
        qs = (Match.objects.filter(status="FINISHED", match_date__date__gte=date_from)
              .exclude(home_score__isnull=True).prefetch_related("analyses"))
        for m in qs:
            an = sorted(m.analyses.all(), key=lambda a: a.id)
            an = [a for a in an if a.is_approved] or an
            pick = extract_pick(an[-1].content) if an else None
            if pick:
                rows.append((_to_date(m.match_date), m.league, False, m.home_team,
                             m.away_team, m.home_score, m.away_score, pick))
        return rows
