# Trakya Anlık — Kurulum Rehberi

Bu adımları bir kez yapacaksınız. Her adımda aldığınız değeri `.env` dosyasına yazın.
(`.env.example` dosyasının bir kopyasını oluşturup adını `.env` yapın.)

> ⚠️ Anahtarları (token) kimseyle paylaşmayın, sohbete veya mesaja yapıştırmayın. Sadece `.env` dosyasına yazın.

---

## 1. Gemini anahtarı (yapay zekâ, ücretsiz)
1. https://aistudio.google.com/apikey adresine Google hesabınızla girin.
2. **Create API key** → anahtarı kopyalayın.
3. `.env` içinde `GEMINI_API_KEY=` satırına yapıştırın.

---

## 2. Instagram hesabını profesyonel hesaba çevirin
1. Instagram uygulaması → profil → ☰ menü → **Ayarlar ve gizlilik**.
2. **Hesap türü ve araçlar** → **Profesyonel hesaba geç**.
3. Kategori olarak **Haber ve Medya Sitesi** (veya benzeri) seçin, **İşletme** ya da **İçerik Üreticisi** fark etmez.

Instagram için Facebook Sayfası şart değil. Facebook'ta da paylaşım istiyorsanız Sayfanızın olması ve
Instagram hesabıyla bağlı olması yeterli (3B adımı).

---

## 3. Meta uygulaması ve sistem kullanıcısı anahtarı (Instagram + Facebook, süresiz)
Meta yeni uygulamalarda "Instagram ile giriş" yöntemini kapattı; bunun yerine işletme portföyündeki bir
**sistem kullanıcısı** kullanılır. Tek anahtar hem Instagram'a hem Facebook Sayfasına paylaşım yapar ve süresi dolmaz.

1. https://developers.facebook.com → **Uygulamalarım → Uygulama oluştur**.
   - Kullanım durumları: **Manage messaging & content on Instagram** ve **Manage everything on your Page**.
   - İşletme portföyü: Sayfanın ve Instagram hesabının bulunduğu portföy (bizde "Trakya Anlık").
2. https://business.facebook.com → **Ayarlar → Kullanıcılar → Sistem kullanıcıları → Ekle** (görev: Employee).
3. **Varlıklar Atayın**: Facebook Sayfası (İçerik), Instagram hesabı (İçerik), uygulama (Uygulama geliştirir).
4. **Jeton oluştur**: uygulamayı seçin, süre **Asla**, izinler:
   `instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`.
5. Anahtarı **Kopyala** → `.env` içinde `IG_ACCESS_TOKEN=` satırına yapıştırın (Meta anahtarı bir kez gösterir).
6. Kalan değerleri komut kendisi bulur ve yazar:
   ```
   .venv\Scripts\python facebook.py --sistem-kurulum
   .venv\Scripts\python instagram.py --hesap
   .venv\Scripts\python facebook.py --kontrol
   ```

---

## 4. GitHub (kart görsellerini Instagram'a ulaştırmak için)
Instagram görseli bir internet adresinden indirir. Kartları ücretsiz olarak GitHub'a koyuyoruz.

1. https://github.com adresinde hesap açın.
2. **New repository** → adı `trakya-anlik`, **Public** (herkese açık) seçin → oluşturun.
   (Depoda sadece kod ve haber kartları olacak; anahtarlarınız asla yüklenmez.)
3. `.env` içinde `GITHUB_REPO=kullaniciadiniz/trakya-anlik` yazın.
4. Sağ üst profil → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
   - Repository access: **Only select repositories** → `trakya-anlik`
   - Permissions → **Contents: Read and write**
5. Oluşan anahtarı `GITHUB_TOKEN=` satırına yapıştırın.

---

## 5. İlk test
```
.venv\Scripts\python instagram.py --kota
.venv\Scripts\python run.py --adet 5
```
İkinci komut paylaşım yapmaz, sadece `onizleme/` klasörüne metin + kart üretir. Beğenirseniz:
```
.venv\Scripts\python run.py --paylas
```
Bu komut 1 haberi gerçekten @trakyanlik hesabında (ve anahtarı varsa Facebook Sayfasında) yayınlar.

---

## 6. Bakım
Sistem kullanıcısı anahtarının ve Sayfa anahtarının süresi dolmaz. Anahtar iptal edilirse (Sistem kullanıcıları →
Jetonları geri çek) 3. adımın 4-6. maddelerini tekrarlayın.
