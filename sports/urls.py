from django.urls import path
from .views import MatchListView, MatchDetailView, trigger_fetch, AddAnalysisView, MatchChatView, api_generuj_analize, MatchStatsView
from .views_model import trigger_model

urlpatterns = [
    path('matches/', MatchListView.as_view(), name='match-list'),
    path('matches/<slug:slug>/', MatchDetailView.as_view(), name='match-detail'),
    path('matches/<int:match_id>/add_analysis/', AddAnalysisView.as_view(), name='add-analysis'),
    path('trigger-fetch/', trigger_fetch, name='trigger_fetch'),
    path('trigger-model/', trigger_model, name='trigger_model'),
    path('matches/<int:match_id>/chat/', MatchChatView.as_view(), name='match-chat'),

    # Zmieniona ścieżka - usunęliśmy "api/" z początku:
    path('generuj-analize/', api_generuj_analize, name='api_generuj_analize'),

    # NOWA ŚCIEŻKA DO STATYSTYK (publiczna dla wszystkich):
    path('stats/', MatchStatsView.as_view(), name='match-stats'),
]