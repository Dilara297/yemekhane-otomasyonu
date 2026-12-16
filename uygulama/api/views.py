import bcrypt
import uuid
import json
import datetime
import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db import IntegrityError, utils
from django_redis import get_redis_connection

from .models import Kullanicilar, Menuler
from .permissions import YoneticiIzni
from .serializers import KullaniciSerializer
from . import repositories as repo

logger = logging.getLogger(__name__)

class LoginView(APIView):
    # Giriş işlemi kimlik doğrulama gerektirmediği için boş bırakıyoruz
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        eposta = (request.data.get('eposta') or '').strip()
        sifre = request.data.get('sifre')

        if not eposta or not sifre:
            return Response({'hata': 'E-posta ve şifre zorunludur.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            kullanici = repo.kullanici_getir_eposta(eposta)
        except Kullanicilar.DoesNotExist:
            return Response({'hata': 'E-posta veya şifre hatalı.'}, status=status.HTTP_401_UNAUTHORIZED)

        if not kullanici.aktif or not bcrypt.checkpw(sifre.encode('utf-8'), kullanici.sifre_hash.encode('utf-8')):
            return Response({'hata': 'E-posta veya şifre hatalı.'}, status=status.HTTP_401_UNAUTHORIZED)

        # Şifre eşleşiyorsa Redis'te 30 dakikalık oturum aç
        serializer = KullaniciSerializer(kullanici)
        token = str(uuid.uuid4())

        redis_conn = get_redis_connection("default")
        redis_conn.set(f"oturum:{token}", kullanici.id, ex=1800)

        return Response({
            'mesaj': 'Giriş başarılı',
            'kullanici': serializer.data,
            'rol': kullanici.rol,
            'token': token
        })


class GununMenusuView(APIView):
    def get(self, request):
        yemekhane_id = request.query_params.get('yemekhane_id')
        tarih = request.query_params.get('tarih')
        ogun_id = request.query_params.get('ogun_id')
        kullanici_id = request.user.id

        if not all([yemekhane_id, tarih, ogun_id]):
            return Response({'hata': 'yemekhane_id, tarih ve ogun_id gerekli.'}, status=status.HTTP_400_BAD_REQUEST)

        # 1. KURAL: Redis Anahtar Formatı
        redis_anahtari = f"menu:{yemekhane_id}:{tarih}:{ogun_id}"
        redis_conn = get_redis_connection("default")
        onbellek_veri = redis_conn.get(redis_anahtari)

        if onbellek_veri:
            print(f"LOG: [{redis_anahtari}] verisi REDIS'TEN (Önbellek) getirildi.", flush=True)
            sonuc_dict = json.loads(onbellek_veri)
        else:
            print(f"LOG: [{redis_anahtari}] verisi VERITABANINDAN çekildi ve Redis'e yazılacak.", flush=True)
            try:
                sonuc_dict = repo.gunun_menusu_getir(yemekhane_id, tarih, ogun_id)
            except Menuler.DoesNotExist:
                return Response({'hata': 'Bu kriterlere uygun menü bulunamadı.'}, status=status.HTTP_404_NOT_FOUND)

            # 2. KURAL: Gün sonuna kadar (gece yarısına kadar) saniye hesabı
            suan = datetime.datetime.now()
            yarin = suan + datetime.timedelta(days=1)
            gece_yarisi = datetime.datetime(yarin.year, yarin.month, yarin.day, 0, 0, 0)
            kalan_saniye = int((gece_yarisi - suan).total_seconds())

            redis_conn.set(redis_anahtari, json.dumps(sonuc_dict), ex=kalan_saniye)

        # AŞAMA 4: Kullanıcının alerjenleriyle eşleşen yemeklere uyarı eklenir
        kullanici_alerjen_map = repo.kullanici_alerjen_haritasi_getir(kullanici_id)

        for yemek in sonuc_dict.get('yemekler', []):
            yemek_alerjen_idleri = yemek.get('alerjen_idler', [])
            eslesenler = [kullanici_alerjen_map[aid] for aid in yemek_alerjen_idleri if aid in kullanici_alerjen_map]
            yemek['alerjen_uyarisi'] = len(eslesenler) > 0
            yemek['eslesen_alerjenler'] = eslesenler

        return Response(sonuc_dict)


class RezervasyonYapView(APIView):
    def post(self, request):
        kullanici_id = request.user.id
        menu_id = request.data.get('menu_id')
        porsiyon = request.data.get('porsiyon', 'tam')

        if not menu_id:
            return Response({'hata': 'menu_id gereklidir.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            row = repo.sp_rezervasyon_yap_cagir(kullanici_id, menu_id, porsiyon)
            return Response({
                'mesaj': 'Rezervasyon başarılı.',
                'rezervasyon_id': row[0],
                'kesilen_ucret': row[1],
                'porsiyon': row[2],
                'guncel_bakiye': row[3]
            })
        except utils.OperationalError as e:
            hata_kodu = e.args[0]
            hata_mesaji = e.args[1] if len(e.args) > 1 else str(e)
            if hata_kodu == 1644:
                return Response({'hata': hata_mesaji}, status=status.HTTP_400_BAD_REQUEST)
            return Response({'hata': 'Veritabanı hatası oluştu.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class RezervasyonIptalView(APIView):
    def post(self, request):
        kullanici_id = request.user.id
        rezervasyon_id = request.data.get('rezervasyon_id')

        if not rezervasyon_id:
            return Response({'hata': 'rezervasyon_id gereklidir.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            row = repo.sp_rezervasyon_iptal_cagir(kullanici_id, rezervasyon_id)
            return Response({
                'mesaj': 'İptal başarılı.',
                'rezervasyon_id': row[0],
                'iade_edilen': row[1],
                'guncel_bakiye': row[2]
            })
        except utils.OperationalError as e:
            hata_kodu = e.args[0]
            if hata_kodu == 1644:
                return Response({'hata': e.args[1]}, status=status.HTTP_400_BAD_REQUEST)
            return Response({'hata': 'Veritabanı hatası oluştu.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class HaftalikMenuView(APIView):
    def get(self, request):
        yemekhane_id = request.query_params.get('yemekhane_id')
        baslangic = request.query_params.get('baslangic')
        bitis = request.query_params.get('bitis')

        if not all([yemekhane_id, baslangic, bitis]):
            return Response({'hata': 'yemekhane_id, baslangic ve bitis gerekli.'}, status=status.HTTP_400_BAD_REQUEST)

        return Response(repo.haftalik_menu_getir(yemekhane_id, baslangic, bitis))


class RezervasyonlarimView(APIView):
    def get(self, request):
        kullanici_id = request.user.id
        return Response(repo.kullanici_rezervasyonlari_getir(kullanici_id))


class BakiyeYukleView(APIView):
    def post(self, request):
        kullanici_id = request.user.id
        tutar = request.data.get('tutar')

        if tutar is None or tutar == '':
            return Response({'hata': 'tutar gereklidir.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            row = repo.sp_bakiye_yukle_cagir(kullanici_id, tutar)
            return Response({
                'mesaj': 'Bakiye başarıyla yüklendi.',
                'hareket_id': row[0],
                'guncel_bakiye': row[1]
            })
        except utils.OperationalError as e:
            hata_kodu = e.args[0]
            if hata_kodu == 1644:
                return Response({'hata': e.args[1]}, status=status.HTTP_400_BAD_REQUEST)
            return Response({'hata': 'Veritabanı hatası oluştu.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class BakiyeGecmisiView(APIView):
    def get(self, request):
        kullanici_id = request.user.id
        return Response(repo.bakiye_gecmisi_getir(kullanici_id))


class DegerlendirmeYapView(APIView):
    def post(self, request):
        kullanici_id = request.user.id
        menu_id = request.data.get('menu_id')
        puan = request.data.get('puan')
        yorum = request.data.get('yorum', '')

        if any(v is None or v == '' for v in [menu_id, puan]):
            return Response({'hata': 'Eksik parametre gönderildi.'}, status=status.HTTP_400_BAD_REQUEST)

        if not repo.menu_kullanildi_mi(kullanici_id, menu_id):
            return Response(
                {'hata': 'Sadece kullandığınız (tükettiğiniz) menüleri değerlendirebilirsiniz.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            repo.degerlendirme_olustur(kullanici_id, menu_id, puan, yorum)
            return Response({'mesaj': 'Değerlendirmeniz başarıyla kaydedildi.'})
        except IntegrityError:
            return Response({'hata': 'Bu menüyü daha önce değerlendirdiniz.'}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.exception('Değerlendirme kaydedilirken hata oluştu.')
            return Response({'hata': 'Değerlendirme kaydedilemedi.'}, status=status.HTTP_400_BAD_REQUEST)


class YoneticiPaneliView(APIView):
    permission_classes = [YoneticiIzni]

    def get(self, request):
        return Response(repo.yonetici_menu_ozeti_getir())

    def post(self, request):
        yemekhane_id = request.data.get('yemekhane_id')
        tarih = request.data.get('tarih')
        ogun_id = request.data.get('ogun_id')
        ogrenci_fiyati = request.data.get('ogrenci_fiyati')
        personel_fiyati = request.data.get('personel_fiyati')

        if any(v is None or v == '' for v in [yemekhane_id, tarih, ogun_id, ogrenci_fiyati, personel_fiyati]):
            return Response({'hata': 'Eksik bilgi.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            menu_id = repo.menu_olustur(yemekhane_id, tarih, ogun_id, ogrenci_fiyati, personel_fiyati)
            return Response(
                {'mesaj': 'Menü başarıyla oluşturuldu.', 'menu_id': menu_id},
                status=status.HTTP_201_CREATED
            )
        except IntegrityError:
            return Response(
                {'hata': 'Bu yemekhane, tarih ve öğün için zaten bir menü mevcut.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        except Exception:
            logger.exception('Menü oluşturulurken hata oluştu.')
            return Response(
                {'hata': 'Menü oluşturulurken beklenmeyen bir hata oluştu.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def put(self, request):
        menu_id = request.data.get('menu_id')
        ogrenci_fiyati = request.data.get('ogrenci_fiyati')
        personel_fiyati = request.data.get('personel_fiyati')

        if any(v is None or v == '' for v in [menu_id, ogrenci_fiyati, personel_fiyati]):
            return Response({'hata': 'Eksik bilgi.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            menu = repo.menu_guncelle(menu_id, ogrenci_fiyati, personel_fiyati)

            # Menü güncellendiğinde Redis önbelleğini temizle
            redis_anahtari = f"menu:{menu.yemekhane_id}:{menu.tarih}:{menu.ogun_id}"
            redis_conn = get_redis_connection("default")
            redis_conn.delete(redis_anahtari)

            return Response({'mesaj': 'Menü başarıyla güncellendi.'})
        except Menuler.DoesNotExist:
            return Response({'hata': 'Menü bulunamadı.'}, status=status.HTTP_404_NOT_FOUND)
        
class LogoutView(APIView):
    def post(self, request):
        token = request.auth
        if token:
            redis_conn = get_redis_connection("default")
            redis_conn.delete(f"oturum:{token}")

        return Response({'mesaj': 'Başarıyla çıkış yapıldı.'})


class ProfilAlerjenView(APIView):
    def get(self, request):
        kullanici_id = request.user.id

        return Response({
            'tum_alerjenler': repo.tum_alerjenleri_getir(),
            'secili_alerjenler': repo.kullanici_alerjen_idleri_getir(kullanici_id)
        })

    def post(self, request):
        kullanici_id = request.user.id
        alerjen_idler = request.data.get('alerjen_idler', [])

        try:
            repo.kullanici_alerjenlerini_guncelle(kullanici_id, alerjen_idler)
            return Response({'mesaj': 'Alerjen tercihleriniz güncellendi.'})
        except (ValueError, TypeError):
            return Response({'hata': 'Geçersiz alerjen listesi.'}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.exception('Alerjen tercihleri güncellenirken hata oluştu.')
            return Response({'hata': 'Alerjen tercihleri güncellenemedi.'}, status=status.HTTP_400_BAD_REQUEST)