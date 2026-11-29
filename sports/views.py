import os
import re
import time
import requests
from .utils import wygeneruj_analize_ai
from datetime import date, timedelta
from collections import defaultdict
from django.utils.dateparse import parse_datetime
from django.utils import timezone
from django.http import HttpResponse, JsonResponse
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from .models import Match, Analysis, ChatMessage
from .serializers import MatchSerializer

class MatchListView(ListAPIView):

    serializer_class = MatchSerializer

    def get_queryset(self):

        league = self.request.query_params.get('league')

        month = self.request.query_params.get('month')

        # Jeśli użytkownik użył jakiegokolwiek filtru (miesiąc lub liga ma wartość),

        # odblokowujemy CAŁĄ bazę danych do przeszukania.

        if league or month:

            queryset = Match.objects.all().order_by('match_date')

        else:

            # Strona główna (brak filtrów w URL) - ładujemy tylko ostatnie 4 dni

            tydzien_temu = timezone.now() - timedelta(days=4)

            queryset = Match.objects.filter(match_date__gte=tydzien_temu).order_by('match_date')

        # Aplikujemy filtry (jeśli są)

        if league:

            queryset = queryset.filter(league__iexact=league.strip())

        if month:

            if '-' in month:

                parts = month.split('-')

                queryset = queryset.filter(match_date__year=parts[0], match_date__month=parts[1])

            else:

                queryset = queryset.filter(match_date__month=month)

        return queryset

    def list(self, request, *args, **kwargs):

        queryset = self.get_queryset()

        serializer = self.get_serializer(queryset, many=True)

        grouped_matches = defaultdict(list)

        for match in serializer.data:

            date_key = match['match_date'].split('T')[0]

            grouped_matches[date_key].append(match)

        return Response(grouped_matches)

class MatchDetailView(RetrieveAPIView):

    queryset = Match.objects.all()

    serializer_class = MatchSerializer

    # KRYTYCZNA ZMIANA: Mówi systemowi, żeby szukał meczu po przyjaznym linku zamiast po ID

    lookup_field = 'slug'

class AddAnalysisView(APIView):

    def post(self, request, match_id):

        try:

            match = Match.objects.get(id=match_id)

            content = request.data.get('content')

            if not content:

                return Response({"error": "Brak treści"}, status=status.HTTP_400_BAD_REQUEST)

            Analysis.objects.create(match=match, content=content)

            return Response({"message": "Dodano"}, status=status.HTTP_201_CREATED)

        except Match.DoesNotExist:

            return Response({"error": "Brak meczu"}, status=status.HTTP_404_NOT_FOUND)

class MatchChatView(APIView):

    def get(self, request, match_id):

        messages = ChatMessage.objects.filter(match_id=match_id).order_by('created_at')

        data = [{"id": msg.id, "author": msg.author, "text": msg.text} for msg in messages]

        return Response(data)

    def post(self, request, match_id):

        try:

            match = Match.objects.get(id=match_id)

        except Match.DoesNotExist:

            return Response({"error": "Mecz nie istnieje."}, status=status.HTTP_404_NOT_FOUND)

        author = request.data.get('author', 'Anonim')

        text = request.data.get('text')

        if not text:

            return Response({"error": "Brak tekstu."}, status=status.HTTP_400_BAD_REQUEST)

        new_message = ChatMessage.objects.create(match=match, author=author, text=text)

        return Response({"id": new_message.id, "author": new_message.author, "text": new_message.text}, status=status.HTTP_201_CREATED)

class MatchStatsView(APIView):

    """

    Endpoint zwracający podsumowanie skuteczności (Poprawny wynik, Poprawna wygrana, Błędna analiza)

    Z możliwością filtrowania po query params: ?league=... & ?month=YYYY-MM

    """

    def get(self, request):

        league = request.query_params.get('league')

        month = request.query_params.get('month')

        matches = Match.objects.filter(status='FINISHED').exclude(home_score__isnull=True)

        if league:

            matches = matches.filter(league__iexact=league.strip())

        if month:

            if '-' in month:

                parts = month.split('-')

                matches = matches.filter(match_date__year=parts[0], match_date__month=parts[1])

            else:

                matches = matches.filter(match_date__month=month)

        poprawny_wynik = 0

        poprawna_wygrana = 0

        bledna_analiza = 0

        for m in matches:

            analysis = Analysis.objects.filter(match=m).last()

            if not analysis or not analysis.content:

                continue

            found = re.search(r'Typ:\s(\d+)[-:](\d+)', analysis.content, re.IGNORECASE)

            if not found:

                bledna_analiza += 1

                continue

            pred_home = int(found.group(1))

            pred_away = int(found.group(2))

            actual_home = m.home_score

            actual_away = m.away_score

            if pred_home == actual_home and pred_away == actual_away:

                poprawny_wynik += 1

            else:

                pred_outcome = 'H' if pred_home > actual_away else ('A' if pred_away > pred_home else 'D')

                actual_outcome = 'H' if actual_home > actual_away else ('A' if actual_away > actual_home else 'D')

                if pred_outcome == actual_outcome:

                    poprawna_wygrana += 1

                else:

                    bledna_analiza += 1

        dostepne_ligi = list(Match.objects.values_list('league', flat=True).distinct())

        return Response({

            "poprawny_wynik": poprawny_wynik,

            "poprawna_wygrana": poprawna_wygrana,

            "bledna_analiza": bledna_analiza,

            "dostepne_ligi": [l for l in dostepne_ligi if l]

        })

def trigger_fetch(request):

    token = request.GET.get('token')

    if token != os.environ.get('TRIGGER_TOKEN'):

        return HttpResponse("Brak dostępu", status=403)

    api_key_raw = os.environ.get('FOOTBALL_DATA_KEY')

    if not api_key_raw:

        return HttpResponse("Błąd: Brak klucza FOOTBALL_DATA_KEY w pliku .env na serwerze.", status=500)

    api_key = api_key_raw.strip()

    headers = {

        'X-Auth-Token': api_key

    }

    nazwy_lig = {

        'WC': 'FIFA World Cup',

        'CL': 'UEFA Champions League',

        'BL1': 'Bundesliga',

        'DED': 'Eredivisie',

        'PD': 'La Liga',

        'FL1': 'Ligue 1',

        'ELC': 'Championship',

        'PPL': 'Primeira Liga',

        'EC': 'European Championship',

        'SA': 'Serie A',

        'PL': 'Premier League'

    }

    znalezione_dzisiaj = 0

    zaktualizowane_wczoraj = 0

    dzisiaj = date.today()

    wczoraj = dzisiaj - timedelta(days=1)

    dzisiaj_str = dzisiaj.strftime('%Y-%m-%d')

    raport = f"<b>Raport z pobierania:</b> Pobieranie na dzisiaj ({dzisiaj}) i aktualizacja z wczoraj ({wczoraj})<br><br>"

    for kod_ligi, pelna_nazwa_ligu in nazwy_lig.items():

        url = f'https://api.football-data.org/v4/competitions/{kod_ligi}/matches?dateFrom={wczoraj}&dateTo={dzisiaj}'

        try:

            response = requests.get(url, headers=headers)

            if response.status_code == 200:

                data = response.json()

                matches = data.get('matches', [])

                raport += f"- Liga <b>{pelna_nazwa_ligu}</b>: Przetwarzanie {len(matches)} meczów...<br>"

                for m in matches:

                    home_team = m.get('homeTeam', {}).get('name')

                    away_team = m.get('awayTeam', {}).get('name')

                    match_date_raw = m.get('utcDate')

                    status_val = m.get('status')

                    score_info = m.get('score', {}).get('fullTime', {})

                    home_score = score_info.get('home')

                    away_score = score_info.get('away')

                    if not home_team or not away_team or not match_date_raw:

                        continue

                    parsed_date = parse_datetime(match_date_raw)

                    match_day_str = parsed_date.strftime('%Y-%m-%d') if parsed_date else None

                    if status_val == 'FINISHED':

                        mapped_status = 'FINISHED'

                    elif status_val in ['IN_PLAY', 'PAUSED']:

                        mapped_status = 'IN_PLAY'

                    else:

                        mapped_status = 'SCHEDULED'

                    if match_day_str != dzisiaj_str:

                        updated_count = Match.objects.filter(

                            home_team=home_team,

                            away_team=away_team,

                            match_date=parsed_date

                        ).update(

                            home_score=home_score,

                            away_score=away_score,

                            status=mapped_status

                        )

                        if updated_count > 0:

                            zaktualizowane_wczoraj += updated_count

                    else:

                        Match.objects.update_or_create(

                            home_team=home_team,

                            away_team=away_team,

                            match_date=parsed_date,

                            defaults={

                                'home_logo': m.get('homeTeam', {}).get('crest', ''),

                                'away_logo': m.get('awayTeam', {}).get('crest', ''),

                                'home_score': home_score,

                                'away_score': away_score,

                                'status': mapped_status,

                                'league': pelna_nazwa_ligu

                            }

                        )

                        znalezione_dzisiaj += 1

            elif response.status_code == 403:

                raport += f"- Liga <b>{pelna_nazwa_ligu}</b>: Brak dostępu w planie darmowym.<br>"

            else:

                raport += f"- Liga <b>{pelna_nazwa_ligu}</b>: Kod {response.status_code}<br>"

        except Exception as e:

            raport += f"- Liga {pelna_nazwa_ligu}: Błąd - {e}<br>"

        time.sleep(15)

    raport += f"<br><b>Podsumowanie:</b><br>"

    raport += f"- Zaktualizowano wyników z wczoraj: <b>{zaktualizowane_wczoraj}</b><br>"

    raport += f"- Pobrano / zaktualizowano meczów na dzisiaj: <b>{znalezione_dzisiaj}</b>"

    return HttpResponse(raport)

def api_generuj_analize(request):

    mecz = request.GET.get('mecz')

    if not mecz:

        return JsonResponse({'blad': 'Nie podano nazwy meczu.'}, status=400)

    try:

        gotowa_analiza = wygeneruj_analize_ai(mecz)

        return JsonResponse({

            'mecz': mecz,

            'analiza': gotowa_analiza

        })

    except Exception as e:

        return JsonResponse({'blad': f'Wystąpił błąd: {str(e)}'}, status=500)
