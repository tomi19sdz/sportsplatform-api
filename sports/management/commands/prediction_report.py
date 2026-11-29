"""python manage.py prediction_report [--days 30] - raport skuteczności z bazy."""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from sports.models import Match
from sports.report import build_report
from sports.settlement import extract_pick


class Command(BaseCommand):
    help = "Raport skuteczności typów z benchmarkiem ślepego typowania."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=None)

    def handle(self, *args, days=None, **kw):
        qs = (Match.objects.filter(status="FINISHED")
              .exclude(home_score__isnull=True).exclude(away_score__isnull=True))
        if days:
            qs = qs.filter(match_date__gte=timezone.now() - timedelta(days=days))
        rows = []
        for m in qs.prefetch_related("analyses"):
            analyses = sorted(m.analyses.all(), key=lambda a: a.id)
            approved = [a for a in analyses if a.is_approved] or analyses
            if not approved:
                continue
            pick = extract_pick(approved[-1].content)
            if pick:
                hot = bool(getattr(m, "is_valuebet", False))
                rows.append((m.league, hot, m.home_team, m.away_team,
                             m.home_score, m.away_score, pick))
        self.stdout.write(build_report(rows))
