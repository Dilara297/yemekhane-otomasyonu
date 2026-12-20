# Yemekhane Otomasyonu
 
Üniversite yemekhanesi için menü görüntüleme, rezervasyon, bakiye yönetimi ve değerlendirme işlemlerini sağlayan web uygulaması. Konya Teknik Üniversitesi **Web Teknolojileri** dersi dönem ödevi olarak geliştirildi.
 
Ödevle birlikte hazır bir başlangıç paketi verildi: veritabanı şeması (12 tablo, 3 view, 4 stored procedure), örnek veri, MySQL kaynak–replika kurulumu, Redis, Apache ve `docker-compose.yml`. Bu repodaki uygulama katmanı bu altyapının üzerine yazıldı.
 
## Bu projede geliştirdiklerim
 
- `uygulama/` altındaki **Django REST Framework API'si** (12 uç nokta)
- `views → repositories → stored procedure` katmanlı yapı
- **Redis ile oturum yönetimi:** bcrypt ile giriş, Redis'te tutulan token, 30 dakikalık kayan süre (her istekte yenilenir)
- **Redis ile menü önbellekleme:** anahtar `menu:{yemekhane_id}:{tarih}:{ogun_id}`, süre gece yarısına kadar, yönetici menüyü güncelleyince önbellek silinir
- **Okuma/yazma ayrımı:** `core/db_router.py` okuma sorgularını replikaya, yazmaları kaynak veritabanına yönlendirir
- Rol tabanlı yetkilendirme, IDOR koruması ve birim testleri (`uygulama/api/tests.py`)
- `frontend/` altında saf HTML, CSS ve JavaScript ile mobil uyumlu arayüz (8 sayfa)
- **4. aşama değişikliği** (`db/init/04_degisiklik.sql`): yarım porsiyon rezervasyonu, alerjen tercihi ve uyarısı
 
## Mimari
 
```
Tarayıcı ──► frontend (Apache, :8080) ──► uygulama (Django/DRF)
                                             │        │
                                  yazma      │        │   oturum + menü önbelleği
                                             ▼        ▼
                                     mysql-primary   redis
                                             │
                                  replikasyon│  okuma
                                             ▼
                                      mysql-replica
```
 
Docker Compose servisleri: `mysql-primary`, `mysql-replica`, `replica-setup`, `redis`, `frontend`, `uygulama`.
 
## Kurulum
 
Gereksinim: Docker ve Docker Compose.
 
1. Repoyu klonla ve ortam değişkenleri için örnek dosyayı kopyala:
 
   ```bash
   git clone https://github.com/Dilara297/yemekhane-otomasyonu.git
   cd yemekhane-otomasyonu
   cp .env.example .env   # İsteğe bağlı: kendi DJANGO_SECRET_KEY değerini yazabilirsin
   ```
 
   `.env` içinde `DJANGO_SECRET_KEY`, `DJANGO_DEBUG` ve `DJANGO_ALLOWED_HOSTS` bulunur. `.env` Git'e eklenmez. Dosya yoksa geliştirme için güvenli olmayan varsayılan bir anahtar kullanılır ve `DEBUG` kapalı gelir.
 
2. Servisleri başlat:
 
   ```bash
   docker compose up -d --build
   ```
 
Uygulama `http://localhost:8080` adresinde açılır. İlk açılışta veritabanı şeması ve örnek veri otomatik yüklenir, replika bağlantısı `replica-setup` servisiyle kurulur.
 
Başka bir cihazdan (telefon vb.) bilgisayarının IP adresiyle açacaksan, IP adresini `.env` içindeki `DJANGO_ALLOWED_HOSTS` listesine ekle.
 
Port eşlemeleri: frontend `8080`, MySQL kaynak `3307`, MySQL replika `3308`, Redis `6379`.
 
### Örnek hesaplar
 
Tüm örnek kullanıcıların şifresi `Yemek2026!` (başlangıç paketindeki örnek veri).
 
| E-posta | Rol | Not |
|---|---|---|
| leyla.arslan@kampus.edu.tr | yönetici | Yönetici paneli için |
| murat.kaya@kampus.edu.tr | personel | Personel fiyatı |
| ayse.demir@ogr.kampus.edu.tr | öğrenci | Bakiye 12,50 TL, "Bakiye yetersiz." hatasını denemek için |
| mehmet.yildiz@ogr.kampus.edu.tr | öğrenci | Normal bakiye |
 
## API
 
Giriş hariç tüm uçlar `Authorization: Bearer <token>` başlığı ister. Token yoksa veya geçersizse `401`, yetkisi yetmeyen rol için `403` döner. İşlemi yapan kullanıcı her zaman token'dan (`request.user.id`) alınır, istek gövdesindeki kullanıcı bilgisi dikkate alınmaz.
 
| Uç nokta | Açıklama | Yetki |
|---|---|---|
| `POST /api/giris/` | E-posta ve şifre ile giriş, token döner | Herkes |
| `POST /api/cikis/` | Oturumu sonlandırır | Giriş yapmış kullanıcı |
| `GET /api/menu/` | Günün menüsü | Giriş yapmış kullanıcı |
| `GET /api/menu/haftalik/` | Haftalık menü | Giriş yapmış kullanıcı |
| `POST /api/rezervasyon/yap/` | Rezervasyon yapar (tam veya yarım porsiyon) | Giriş yapmış kullanıcı |
| `POST /api/rezervasyon/iptal/` | Kendi rezervasyonunu iptal eder | Giriş yapmış kullanıcı |
| `GET /api/rezervasyonlarim/` | Kullanıcının rezervasyonları | Giriş yapmış kullanıcı |
| `POST /api/bakiye/yukle/` | Bakiye yükler | Giriş yapmış kullanıcı |
| `GET /api/bakiye/gecmis/` | Bakiye hareketleri | Giriş yapmış kullanıcı |
| `POST /api/degerlendirme/` | Yemek değerlendirmesi | Giriş yapmış kullanıcı |
| `GET/POST/PUT /api/yonetici/menu/` | Menü yönetimi | Yalnızca yönetici |
| `GET/POST /api/profil/alerjenler/` | Alerjen tercihleri | Giriş yapmış kullanıcı |
 
## Güvenlik modeli
 
- `SECRET_KEY`, `DEBUG` ve `ALLOWED_HOSTS` ortam değişkenlerinden okunur; `DEBUG` varsayılan olarak kapalıdır.
- Giriş hatasında kullanıcı yok, şifre yanlış ve pasif hesap durumları aynı mesajı döner. İç hata detayları istemciye gönderilmez, sunucu loguna yazılır.
- `REST_FRAMEWORK` varsayılan izin sınıfı `IsAuthenticated`; açık olan tek uç giriştir.
- Yönetici uçları `YoneticiIzni` sınıfıyla `rol == 'yonetici'` kontrolü yapar.
- Şifreler bcrypt ile saklanır. Token'lar Redis'te tutulur, hesap `aktif` değilse reddedilir.
 
## Testler
 
`uygulama/api/tests.py` içinde 9 DRF testi bulunur. Kapsadıkları: token olmadan 401, geçersiz token 401, öğrencinin yönetici ucuna erişememesi (403), yöneticinin erişebilmesi, istek gövdesindeki `kullanici_id`'nin yok sayılması, aynı giriş hata mesajı, sıfır fiyatlı menü ve iç hata detaylarının istemciye sızmaması. Testler veritabanı ve Redis'i taklit eder; canlı veritabanına dokunmadan hızlıca çalışır.
 
```bash
docker compose exec uygulama python manage.py test api -v 2
```
 
## Replikasyon gecikmesi
 
Okuma sorguları replikaya gittiği için, yazma ile replikaya yansıma arasında kısa bir gecikme olabilir. Bu yüzden rezervasyondan hemen sonra gösterilen güncel bakiye kaynak veritabanından okunur.
 
## 4. aşama: yarım porsiyon ve alerjen
 
`db/init/04_degisiklik.sql` şunları ekler:
 
- `rezervasyonlar.porsiyon` alanı (`ENUM('tam','yarim')`)
- `kullanici_alerjenleri` tablosu
- Güncellenen `sp_rezervasyon_yap`: yarım porsiyon fiyatı tam fiyatın %60'ı, kahvaltıda yarım porsiyon seçilemez
- Günün menüsü uç noktası, kullanıcının alerjenleriyle eşleşen yemekleri `alerjen_uyarisi` alanıyla işaretler
 
Değişiklik kaynakta çalıştırılır ve replikaya otomatik aktarılır.
 
## Proje yapısı
 
```
├── apache/            Apache yapılandırması
├── db/init/           Şema, örnek veri, 4. aşama değişikliği
├── frontend/          HTML, CSS ve JavaScript sayfaları
├── rapor/rapor.pdf    Dönem ödevi raporu
├── uygulama/          Django REST Framework API'si (testler: api/tests.py)
├── .env.example       Ortam değişkenleri örneği
└── docker-compose.yml
```
 
Teslim aşamaları `asama-1` … `asama-4` etiketleriyle işaretlidir.
 
## Bilinen sınırlar
 
- Testler birim düzeyindedir (veritabanı ve Redis taklit edilir). MySQL replikasyonu ve Redis ile uçtan uca otomatik test yoktur.
- Uygulama sunucusu hâlâ Django `runserver` ile çalışır; üretim ortamında Gunicorn ve HTTPS ile çalıştırılmalıdır.
- `docker-compose.yml` içindeki örnek veritabanı şifreleri yalnızca yerel ders ve test ortamı içindir.
- Ödev kapsamında geliştirildi, üretim ortamı için hazırlanmadı.