from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import bcrypt
from django.test import SimpleTestCase
from rest_framework.test import APIClient

from api.models import Kullanicilar


def sahte_kullanici(kullanici_id=7, rol='ogrenci', aktif=1, sifre='Yemek2026!'):
    sifre_hash = bcrypt.hashpw(sifre.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    return SimpleNamespace(
        id=kullanici_id,
        ad='Test',
        soyad='Kullanici',
        eposta='test@kampus.edu.tr',
        rol=rol,
        bakiye='100.00',
        aktif=aktif,
        sifre_hash=sifre_hash,
        is_authenticated=True,
    )


class YetkilendirmeVeGuvenlikTestleri(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    def test_tokensiz_korumali_uclar_401_doner(self):
        istekler = [
            ('get', '/api/rezervasyonlarim/', None),
            ('post', '/api/bakiye/yukle/', {'tutar': 100}),
            ('post', '/api/rezervasyon/iptal/', {'rezervasyon_id': 1}),
            ('get', '/api/yonetici/menu/', None),
            ('post', '/api/yonetici/menu/', {'yemekhane_id': 1}),
            ('get', '/api/profil/alerjenler/', None),
        ]
        for method, url, payload in istekler:
            with self.subTest(method=method, url=url):
                fn = getattr(self.client, method)
                res = fn(url, payload, format='json') if payload is not None else fn(url)
                self.assertEqual(res.status_code, 401)

    @patch('api.authentication.get_redis_connection')
    @patch('api.middleware.get_redis_connection')
    def test_gecersiz_token_401_doner(self, mock_mw_redis, mock_auth_redis):
        sahte_redis = MagicMock()
        sahte_redis.exists.return_value = False
        sahte_redis.get.return_value = None
        mock_mw_redis.return_value = sahte_redis
        mock_auth_redis.return_value = sahte_redis

        self.client.credentials(HTTP_AUTHORIZATION='Bearer gecersiz-token')
        res = self.client.get('/api/rezervasyonlarim/')
        self.assertEqual(res.status_code, 401)

    def test_ogrenci_yonetici_ucuna_erisemez_403(self):
        ogrenci = sahte_kullanici(kullanici_id=7, rol='ogrenci')
        self.client.force_authenticate(user=ogrenci, token='ogr-token')

        self.assertEqual(self.client.get('/api/yonetici/menu/').status_code, 403)
        self.assertEqual(self.client.post('/api/yonetici/menu/', {}, format='json').status_code, 403)
        self.assertEqual(self.client.put('/api/yonetici/menu/', {}, format='json').status_code, 403)

    @patch('api.views.repo.yonetici_menu_ozeti_getir', return_value=[])
    def test_yonetici_panele_erisebilir_200(self, mock_ozet):
        yonetici = sahte_kullanici(kullanici_id=1, rol='yonetici')
        self.client.force_authenticate(user=yonetici, token='yon-token')

        res = self.client.get('/api/yonetici/menu/')
        self.assertEqual(res.status_code, 200)
        mock_ozet.assert_called_once()

    @patch('api.views.repo.sp_bakiye_yukle_cagir', return_value=(10, 323.00))
    def test_bakiye_yukleme_govdedeki_kullanici_id_yerine_oturumu_kullanir(self, mock_sp):
        ogrenci = sahte_kullanici(kullanici_id=7, rol='ogrenci')
        self.client.force_authenticate(user=ogrenci, token='ogr-token')

        # İstek gövdesinde başka bir kullanici_id gönderilse bile oturumdaki 7 kullanılmalı
        res = self.client.post(
            '/api/bakiye/yukle/',
            {'kullanici_id': 99, 'tutar': 100},
            format='json',
        )
        self.assertEqual(res.status_code, 200)
        mock_sp.assert_called_once_with(7, 100)

    @patch('api.views.repo.sp_rezervasyon_iptal_cagir', return_value=(55, 40.00, 263.00))
    def test_rezervasyon_iptal_oturumdaki_kullanici_id_ile_cagrilir(self, mock_sp):
        ogrenci = sahte_kullanici(kullanici_id=7, rol='ogrenci')
        self.client.force_authenticate(user=ogrenci, token='ogr-token')

        res = self.client.post(
            '/api/rezervasyon/iptal/',
            {'kullanici_id': 99, 'rezervasyon_id': 55},
            format='json',
        )
        self.assertEqual(res.status_code, 200)
        mock_sp.assert_called_once_with(7, 55)


class IsKurallariVeHataYonetimiTestleri(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    @patch('api.views.repo.kullanici_getir_eposta', side_effect=Kullanicilar.DoesNotExist)
    def test_olmayan_kullanici_ve_yanlis_sifre_ayni_401_mesajini_doner(self, mock_get):
        res_yok = self.client.post(
            '/api/giris/',
            {'eposta': 'yok@kampus.edu.tr', 'sifre': 'Yemek2026!'},
            format='json',
        )
        self.assertEqual(res_yok.status_code, 401)
        self.assertEqual(res_yok.data['hata'], 'E-posta veya şifre hatalı.')

        mock_get.side_effect = None
        mock_get.return_value = sahte_kullanici(sifre='DogruSifre!')
        res_yanlis = self.client.post(
            '/api/giris/',
            {'eposta': 'test@kampus.edu.tr', 'sifre': 'YanlisSifre!'},
            format='json',
        )
        self.assertEqual(res_yanlis.status_code, 401)
        self.assertEqual(res_yanlis.data['hata'], res_yok.data['hata'])

    @patch('api.views.repo.menu_olustur', return_value=101)
    def test_sifir_fiyatli_menu_olusturulabilir(self, mock_olustur):
        yonetici = sahte_kullanici(kullanici_id=1, rol='yonetici')
        self.client.force_authenticate(user=yonetici, token='yon-token')

        res = self.client.post(
            '/api/yonetici/menu/',
            {
                'yemekhane_id': 1,
                'tarih': '2026-12-30',
                'ogun_id': 2,
                'ogrenci_fiyati': 0,
                'personel_fiyati': 50,
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data['menu_id'], 101)
        mock_olustur.assert_called_once_with(1, '2026-12-30', 2, 0, 50)

    @patch('api.views.repo.kullanici_alerjenlerini_guncelle', side_effect=RuntimeError('gizli_db_detayi'))
    def test_ic_hata_detayi_kullaniciya_sizmaz(self, _mock_guncelle):
        ogrenci = sahte_kullanici(kullanici_id=7, rol='ogrenci')
        self.client.force_authenticate(user=ogrenci, token='ogr-token')

        res = self.client.post(
            '/api/profil/alerjenler/',
            {'alerjen_idler': [1, 2]},
            format='json',
        )
        self.assertEqual(res.status_code, 400)
        self.assertNotIn('gizli_db_detayi', res.data['hata'])