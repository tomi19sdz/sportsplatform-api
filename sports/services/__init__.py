"""
Warstwa serwisów aplikacji - tu zastosowano wzorce projektowe:

  * Singleton            - singleton.py (SingletonMeta), season_data.py
                           (SeasonDataStore), clients.py (OpenAIClientProvider),
                           container.py (Container)
  * Dependency Injection - analysis.py (AnalysisService dostaje zależności
                           w konstruktorze), providers.py (implementacje),
                           interfaces.py (abstrakcje), container.py (łączenie)
"""
