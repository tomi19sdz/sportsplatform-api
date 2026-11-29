import os
import requests
import urllib.parse
import unicodedata
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from dotenv import load_dotenv
from .utils import wygeneruj_analize_ai
from django.utils.text import slugify

# --- ŁADOWANIE KLUCZA ---
load_dotenv()
load_dotenv('/home/tomi19sdz/sports-platform/.env')

def pobierz_logo_z_api(nazwa_druzyny):
    nazwa = nazwa_druzyny.strip()

    # 1. KULOODPORNY SYSTEM FLAG - PAŃSTWA
    flagi_panstw = {
        # EUROPA I KAUKAZ
        'Polska': 'https://flagcdn.com/w160/pl.png', 'Szkocja': 'https://flagcdn.com/w160/gb-sct.png',
        'Walia': 'https://flagcdn.com/w160/gb-wls.png', 'Anglia': 'https://flagcdn.com/w160/gb-eng.png',
        'Irlandia Północna': 'https://flagcdn.com/w160/gb-nir.png', 'Niemcy': 'https://flagcdn.com/w160/de.png',
        'Włochy': 'https://flagcdn.com/w160/it.png', 'Hiszpania': 'https://flagcdn.com/w160/es.png',
        'Francja': 'https://flagcdn.com/w160/fr.png', 'Holandia': 'https://flagcdn.com/w160/nl.png',
        'Belgia': 'https://flagcdn.com/w160/be.png', 'Portugalia': 'https://flagcdn.com/w160/pt.png',
        'Chorwacja': 'https://flagcdn.com/w160/hr.png', 'Czechy': 'https://flagcdn.com/w160/cz.png',
        'Dania': 'https://flagcdn.com/w160/dk.png', 'Szwecja': 'https://flagcdn.com/w160/se.png',
        'Szwajcaria': 'https://flagcdn.com/w160/ch.png', 'Austria': 'https://flagcdn.com/w160/at.png',
        'Węgry': 'https://flagcdn.com/w160/hu.png', 'Słowacja': 'https://flagcdn.com/w160/sk.png',
        'Słowenia': 'https://flagcdn.com/w160/si.png', 'Ukraina': 'https://flagcdn.com/w160/ua.png',
        'Rumunia': 'https://flagcdn.com/w160/ro.png', 'Turcja': 'https://flagcdn.com/w160/tr.png',
        'Grecja': 'https://flagcdn.com/w160/gr.png', 'Serbia': 'https://flagcdn.com/w160/rs.png',
        'Irlandia': 'https://flagcdn.com/w160/ie.png', 'Norwegia': 'https://flagcdn.com/w160/no.png',
        'Finlandia': 'https://flagcdn.com/w160/fi.png', 'Albania': 'https://flagcdn.com/w160/al.png',
        'Gruzja': 'https://flagcdn.com/w160/ge.png', 'Armenia': 'https://flagcdn.com/w160/am.png',
        'Czarnogóra': 'https://flagcdn.com/w160/me.png', 'Islandia': 'https://flagcdn.com/w160/is.png',
        'Wyspy Owcze': 'https://flagcdn.com/w160/fo.png', 'Cypr': 'https://flagcdn.com/w160/cy.png',
        'Litwa': 'https://flagcdn.com/w160/lt.png', 'Łotwa': 'https://flagcdn.com/w160/lv.png',
        'Estonia': 'https://flagcdn.com/w160/ee.png', 'Mołdawia': 'https://flagcdn.com/w160/md.png',
        'Kazachstan': 'https://flagcdn.com/w160/kz.png', 'Bośnia i Hercegowina': 'https://flagcdn.com/w160/ba.png',
        'Macedonia Północna': 'https://flagcdn.com/w160/mk.png', 'Luksemburg': 'https://flagcdn.com/w160/lu.png',
        'Izrael': 'https://flagcdn.com/w160/il.png', 'Kosowo': 'https://flagcdn.com/w160/xk.png',
        'Bułgaria': 'https://flagcdn.com/w160/bg.png', 'Andora': 'https://flagcdn.com/w160/ad.png',
        'San Marino': 'https://flagcdn.com/w160/sm.png', 'Liechtenstein': 'https://flagcdn.com/w160/li.png',
        'Malta': 'https://flagcdn.com/w160/mt.png', 'Gibraltar': 'https://flagcdn.com/w160/gi.png',
        'Azerbejdżan': 'https://flagcdn.com/w160/az.png', 'Białoruś': 'https://flagcdn.com/w160/by.png',
        'Rosja': 'https://flagcdn.com/w160/ru.png',

        # AMERYKA POŁUDNIOWA, PÓŁNOCNA I KARAIBY
        'USA': 'https://flagcdn.com/w160/us.png', 'Brazylia': 'https://flagcdn.com/w160/br.png',
        'Argentyna': 'https://flagcdn.com/w160/ar.png', 'Kolumbia': 'https://flagcdn.com/w160/co.png',
        'Urugwaj': 'https://flagcdn.com/w160/uy.png', 'Chile': 'https://flagcdn.com/w160/cl.png',
        'Ekwador': 'https://flagcdn.com/w160/ec.png', 'Peru': 'https://flagcdn.com/w160/pe.png',
        'Wenezuela': 'https://flagcdn.com/w160/ve.png', 'Paragwaj': 'https://flagcdn.com/w160/py.png',
        'Boliwia': 'https://flagcdn.com/w160/bo.png', 'Meksyk': 'https://flagcdn.com/w160/mx.png',
        'Kanada': 'https://flagcdn.com/w160/ca.png', 'Kostaryka': 'https://flagcdn.com/w160/cr.png',
        'Jamajka': 'https://flagcdn.com/w160/jm.png', 'Panama': 'https://flagcdn.com/w160/pa.png',
        'Honduras': 'https://flagcdn.com/w160/hn.png', 'Salwador': 'https://flagcdn.com/w160/sv.png',
        'Brytyjskie Wyspy Dziewicze': 'https://flagcdn.com/w160/vg.png', 'Montserrat': 'https://flagcdn.com/w160/ms.png',
        'Wyspy Dziewicze Stanów Zjednoczonych': 'https://flagcdn.com/w160/vi.png', 'Saint-Martin': 'https://flagcdn.com/w160/mf.png',
        'Dominika': 'https://flagcdn.com/w160/dm.png', 'Gujana': 'https://flagcdn.com/w160/gy.png',
        'Dominikana': 'https://flagcdn.com/w160/do.png', 'Trynidad i Tobago': 'https://flagcdn.com/w160/tt.png',
        'Gwadelupa': 'https://flagcdn.com/w160/gp.png', 'Martynika': 'https://flagcdn.com/w160/mq.png',
        'Saint Lucia': 'https://flagcdn.com/w160/lc.png', 'Saint Vincent i Grenadyny': 'https://flagcdn.com/w160/vc.png',
        'Grenada': 'https://flagcdn.com/w160/gd.png', 'Antigua i Barbuda': 'https://flagcdn.com/w160/ag.png',
        'Saint Kitts i Nevis': 'https://flagcdn.com/w160/kn.png', 'Portoryko': 'https://flagcdn.com/w160/pr.png',
        'Kuba': 'https://flagcdn.com/w160/cu.png', 'Haiti': 'https://flagcdn.com/w160/ht.png',
        'Nikaragua': 'https://flagcdn.com/w160/ni.png', 'Gwatemala': 'https://flagcdn.com/w160/gt.png',
        'Belize': 'https://flagcdn.com/w160/bz.png', 'Surinam': 'https://flagcdn.com/w160/sr.png',
        'Gujana Francuska': 'https://flagcdn.com/w160/gf.png', 'Bermudy': 'https://flagcdn.com/w160/bm.png',
        'Kajmany': 'https://flagcdn.com/w160/ky.png',

        # AFRYKA
        'Maroko': 'https://flagcdn.com/w160/ma.png', 'Senegal': 'https://flagcdn.com/w160/sn.png',
        'Egipt': 'https://flagcdn.com/w160/eg.png', 'Nigeria': 'https://flagcdn.com/w160/ng.png',
        'Kamerun': 'https://flagcdn.com/w160/cm.png', 'Ghana': 'https://flagcdn.com/w160/gh.png',
        'Wybrzeże Kości Słoniowej': 'https://flagcdn.com/w160/ci.png', 'Algieria': 'https://flagcdn.com/w160/dz.png',
        'Tunezja': 'https://flagcdn.com/w160/tn.png', 'Mali': 'https://flagcdn.com/w160/ml.png',
        'RPA': 'https://flagcdn.com/w160/za.png', 'Republika Południowej Afryki': 'https://flagcdn.com/w160/za.png',
        'DR Kongo': 'https://flagcdn.com/w160/cd.png', 'DR Konga': 'https://flagcdn.com/w160/cd.png',
        'Angola': 'https://flagcdn.com/w160/ao.png', 'Zambia': 'https://flagcdn.com/w160/zm.png',
        'Gwinea': 'https://flagcdn.com/w160/gn.png', 'Burkina Faso': 'https://flagcdn.com/w160/bf.png',
        'Kenia': 'https://flagcdn.com/w160/ke.png', 'Botswana': 'https://flagcdn.com/w160/bw.png',
        'Zimbabwe': 'https://flagcdn.com/w160/zw.png', 'Republika Środkowoafr.': 'https://flagcdn.com/w160/cf.png',
        'Gwinea Równikowa': 'https://flagcdn.com/w160/gq.png', 'Sierra Leone': 'https://flagcdn.com/w160/sl.png',
        'Somalia': 'https://flagcdn.com/w160/so.png', 'Liberia': 'https://flagcdn.com/w160/lr.png',
        'Kongo': 'https://flagcdn.com/w160/cg.png', 'Gabon': 'https://flagcdn.com/w160/ga.png',
        'Niger': 'https://flagcdn.com/w160/ne.png', 'Benin': 'https://flagcdn.com/w160/bj.png',
        'Mauretania': 'https://flagcdn.com/w160/mr.png', 'Togo': 'https://flagcdn.com/w160/tg.png',
        'Uganda': 'https://flagcdn.com/w160/ug.png', 'Libia': 'https://flagcdn.com/w160/ly.png',
        'Republika Zielonego Przylądka': 'https://flagcdn.com/w160/cv.png', 'Rwanda': 'https://flagcdn.com/w160/rw.png',
        'Gwinea-Bissau': 'https://flagcdn.com/w160/gw.png', 'Gambia': 'https://flagcdn.com/w160/gm.png',
        'Madagaskar': 'https://flagcdn.com/w160/mg.png', 'Tanzania': 'https://flagcdn.com/w160/tz.png',
        'Sudan Południowy': 'https://flagcdn.com/w160/ss.png', 'Sudan': 'https://flagcdn.com/w160/sd.png',
        'Mozambik': 'https://flagcdn.com/w160/mz.png', 'Lesotho': 'https://flagcdn.com/w160/ls.png',
        'Komory': 'https://flagcdn.com/w160/km.png', 'Namibia': 'https://flagcdn.com/w160/na.png',
        'Etiopia': 'https://flagcdn.com/w160/et.png', 'Burundi': 'https://flagcdn.com/w160/bi.png',
        'Malawi': 'https://flagcdn.com/w160/mw.png', 'Erytrea': 'https://flagcdn.com/w160/er.png',
        'Dżibuti': 'https://flagcdn.com/w160/dj.png', 'Wyspy Świętego Tomasza i Książęca': 'https://flagcdn.com/w160/st.png',
        'Seszele': 'https://flagcdn.com/w160/sc.png', 'Mauritius': 'https://flagcdn.com/w160/mu.png',
        'Eswatini': 'https://flagcdn.com/w160/sz.png', 'Czad': 'https://flagcdn.com/w160/td.png',

        # AZJA I OCEANIA
        'Japonia': 'https://flagcdn.com/w160/jp.png', 'Korea Południowa': 'https://flagcdn.com/w160/kr.png',
        'Iran': 'https://flagcdn.com/w160/ir.png', 'Australia': 'https://flagcdn.com/w160/au.png',
        'Arabia Saudyjska': 'https://flagcdn.com/w160/sa.png', 'Katar': 'https://flagcdn.com/w160/qa.png',
        'Chiny': 'https://flagcdn.com/w160/cn.png', 'Irak': 'https://flagcdn.com/w160/iq.png',
        'Zjednoczone Emiraty Arabskie': 'https://flagcdn.com/w160/ae.png', 'Nowa Zelandia': 'https://flagcdn.com/w160/nz.png',
        'Zjedn. Emiraty Arabskie': 'https://flagcdn.com/w160/ae.png',
        'Uzbekistan': 'https://flagcdn.com/w160/uz.png', 'Turkmenistan': 'https://flagcdn.com/w160/tm.png',
        'Tadżykistan': 'https://flagcdn.com/w160/tj.png', 'Kirgistan': 'https://flagcdn.com/w160/kg.png'
    }

    if nazwa in flagi_panstw:
        return flagi_panstw[nazwa]

    # 2. BEZPIECZNE HERBY BEZPOŚREDNIO Z BAZY (Brak blokad Wikipedii)
    herby_klubow = {
        'Lech Poznań': 'https://www.thesportsdb.com/images/media/team/badge/rqwqwq1473504958.png',
        'Bayer Leverkusen': 'https://www.thesportsdb.com/images/media/team/badge/q2v2n41639912061.png',
        'Lyon': 'https://www.thesportsdb.com/images/media/team/badge/e4u38q1692200921.png',
        'Crystal Palace': 'https://www.thesportsdb.com/images/media/team/badge/1zyeec1531733235.png',
        'RB Salzburg': 'https://www.thesportsdb.com/images/media/team/badge/qpsxyx1420668700.png',
        'AC Milan': 'https://www.thesportsdb.com/images/media/team/badge/0z2b711681594951.png',
        'Alkmaar': 'https://www.thesportsdb.com/images/media/team/badge/2d3n2b1522424075.png',
        'H. Beer Sheva': 'https://www.thesportsdb.com/images/media/team/badge/1w0g4x1634547466.png',
        'Celje': 'https://www.thesportsdb.com/images/media/team/badge/e9rhm91602441999.png',
        'Omonia': 'https://www.thesportsdb.com/images/media/team/badge/ttxruq1473449339.png',
        'Jagiellonia Białystok': 'https://www.thesportsdb.com/images/media/team/badge/stwwtu1473503144.png',
        'Royale Union SG': 'https://www.thesportsdb.com/images/media/team/badge/9d31u11663183594.png',
        'Real Sociedad': 'https://www.thesportsdb.com/images/media/team/badge/fqvtqx1471540893.png'
    }

    if nazwa in herby_klubow:
        return herby_klubow[nazwa]

    # 3. TŁUMACZ NAZW DLA API
    tlumaczenia = {
        'FC Kopenhaga': 'Copenhagen',
        'Marsylia': 'Marseille',
        'Sparta Praga': 'Sparta Prague',
        'Dinamo Zagrzeb': 'Dinamo Zagreb',
        'FC Viktoria Pilzno': 'Viktoria Plzen',
        'Żalgiris Kowno': 'Kauno Zalgiris',
        'Crvena zvezda': 'Red Star',
        'Univ. Craiova': 'Universitatea Craiova',
        'St. Truiden': 'Sint-Truiden',
        'Royale Union SG': 'Union St Gilloise',
        'TSG Hoffenheim': 'Hoffenheim',
        'Ryga FC': 'Riga FC',
        'OFI Crete': 'OFI',
        'Hearts': 'Heart of Midlothian',
        'Lincoln': 'Lincoln Red Imps',
        'Aarhus': 'AGF',
        'Levski': 'Levski Sofia',
        'Brann': 'SK Brann',
        'Gent': 'KAA Gent',
        'CSKA Sofia': 'CSKA-Sofia',
        'Monaco': 'AS Monaco'
    }

    nazwa_do_api = tlumaczenia.get(nazwa, nazwa)
    nazwa_czysta = ''.join(c for c in unicodedata.normalize('NFD', nazwa_do_api) if unicodedata.category(c) != 'Mn')
    url_nazwa = urllib.parse.quote(nazwa_czysta)

    # 4. ZEWNĘTRZNE API
    try:
        url = f"https://www.thesportsdb.com/api/v1/json/1/searchteams.php?t={url_nazwa}"
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'
        }
        response = requests.get(url, headers=headers, timeout=4)
        if response.status_code == 200:
            data = response.json()
            if data and data.get('teams'):
                return data['teams'][0].get('strBadge', '')
    except Exception as e:
        print(f"Błąd API: {e}")
        pass

    # 5. AWARYJNY GENERATOR AVATARÓW (Gdy API nie znajdzie lub jest przeciążone)
    url_awaryjny = urllib.parse.quote(nazwa)
    return f"https://ui-avatars.com/api/?name={url_awaryjny}&background=random&color=fff&bold=true&rounded=true&size=160"

# --- TWOJE BAZOWE MODELE ---

class Match(models.Model):
    PREDICTION_CHOICES = [
        ('NOPICK', 'Analiza bez typu'),
        ('WINNER', 'Poprawna wygrana'),
        ('WRONG', 'Błędna analiza'),
    ]

    home_team = models.CharField(max_length=200)
    away_team = models.CharField(max_length=200)
    league = models.CharField(max_length=200, default="Inna")
    home_logo = models.URLField(null=True, blank=True)
    away_logo = models.URLField(null=True, blank=True)
    match_date = models.DateTimeField()
    home_score = models.IntegerField(null=True, blank=True)
    away_score = models.IntegerField(null=True, blank=True)
    status = models.CharField(max_length=20, default='SCHEDULED')

    prediction_status = models.CharField(
        max_length=10,
        choices=PREDICTION_CHOICES,
        null=True,
        blank=True
    )
    slug = models.SlugField(max_length=255, null=True, blank=True)

    confidence_score = models.IntegerField(default=50)
    is_valuebet = models.BooleanField(default=False)
    value_percentage = models.FloatField(default=0.0)

    def save(self, *args, **kwargs):
       # To automatycznie przerobi "Lech Poznań vs Bayer" na "lech-poznan-vs-bayer"
       if not self.slug:
           self.slug = slugify(f"{self.home_team} vs {self.away_team}")
       if not self.home_logo:
           self.home_logo = pobierz_logo_z_api(self.home_team)
       if not self.away_logo:
           self.away_logo = pobierz_logo_z_api(self.away_team)
       super(Match, self).save(*args, **kwargs)

    def __str__(self):
        return f"{self.home_team} vs {self.away_team} ({self.league})"


class Video(models.Model):
    title = models.CharField(max_length=200, null=True, blank=True)
    video_url = models.URLField()
    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name='videos', null=True, blank=True)

    def __str__(self):
        return self.title if self.title else "Wideo"


class Analysis(models.Model):
    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name='analyses')
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    is_approved = models.BooleanField(default=False)


class ChatMessage(models.Model):
    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name='chat_messages')
    author = models.CharField(max_length=100)
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


@receiver(post_save, sender=Match)
def create_ai_analysis(sender, instance, created, **kwargs):
    if created and not instance.analyses.exists():
        try:
            nazwa_meczu = f"{instance.home_team} vs {instance.away_team} w lidze {instance.league}"

            # Model statystyczny (tylko ligi z darmowego football-data; dla reszty None)
            dane_modelu = None
            try:
                from .predict import model_for_match
                dane_modelu = model_for_match(instance)
            except Exception as e:
                print(f"Model statystyczny niedostępny: {e}")

            dane_ai = wygeneruj_analize_ai(nazwa_meczu, dane_modelu=dane_modelu)

            Analysis.objects.create(
                match=instance,
                content=dane_ai["tekst"]
            )

            Match.objects.filter(id=instance.id).update(
                confidence_score=dane_ai["pewnosc"],
                is_valuebet=dane_ai["is_valuebet"],
                value_percentage=dane_ai["value_percentage"]
            )

        except Exception as e:
            print(f"Błąd podczas automatycznego generowania analizy: {e}")
