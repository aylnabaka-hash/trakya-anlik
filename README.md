# Trakya Haber Botu

Trakya bölgesinin (Edirne, Kırklareli, Tekirdağ) haberlerini toplar, yapay zekâyla yeniden yazar ve Instagram'a hazır hale getirir.

## Kurulum (bir kez)
1. Ücretsiz Gemini anahtarı alın: https://aistudio.google.com/apikey
2. `.env.example` dosyasının adını `.env` yapın, `GEMINI_API_KEY=` satırına anahtarı yapıştırın.

## Çalıştırma
```
.venv\Scripts\python run.py --adet 5
```
Sonuç `onizleme/` klasörüne `.md` (okunabilir) ve `.json` olarak kaydedilir.

Anahtarsız deneme (sadece haber toplar):
```
.venv\Scripts\python run.py --sadece-topla
```

## Ayarlar — `config.py`
- `BOLGE`: iller ve ilçeler (filtre ve hashtagler buradan)
- `IL_KOTASI`: bir çalışmada bir ilden en fazla kaç haber (boş = sınır yok)
- `GOOGLE_NEWS_QUERIES`, `RSS_FEEDS`: haber kaynakları
- `BLOCK_KEYWORDS`: başlığında bunlar geçen haberler atlanır
- `YAZIM_TARZI`: sayfanın dili/tonu
- `AI_PROVIDER`: `"gemini"` (ücretsiz) veya `"claude"`
- `GUNLUK_PAYLASIM_LIMITI`, `PAYLASIM_ARALIGI_DK`, `PAYLASIM_SAATLERI`: günde en fazla 15, arada en az 60 dk, 07:00-24:00
- `KARUSEL`, `KARUSEL_MAX_METIN_SAYFA`: gönderi kaydırmalı paylaşılır (1. görsel başlık kartı, sonraki en fazla 3 görsel haber metni). `False` yapılırsa tek görsel.
- Gemini ücretsiz kotası model başına günde ~20 istek; bir modelin kotası dolunca sistem kendiliğinden diğer Flash / Flash-Lite modellerine geçer.
- `ACIL_GUNLUK_EK`: acil haberler (deprem, can kayıplı kaza, okul tatili...) bu sınırları beklemeden, günde en fazla 4 ek gönderi

## Dosyalar
- `collector.py` — haber toplama, bölge filtresi, tekrar eleme, tam metin
- `rewriter.py` — yapay zekâ talimatı, yeniden yazma ve kaynağa göre doğruluk kontrolü
- `card.py` — haber kartı görseli (1080x1350); örnekler için `python card.py`
- `logo_hazirla.py` — `assets/logo_orijinal.webp` dosyasından kartta kullanılan şeffaf logoyu üretir (logo değişirse bir kez çalıştırın)
- `instagram.py` — görseli GitHub'a yükleme ve Instagram'a paylaşım
- `facebook.py` — Facebook Sayfasına paylaşım ve Meta sistem kullanıcısı kurulumu
- `run.py` — ana çalıştırma (`--paylas` ile Instagram ve Facebook'a gönderir)
- `.github/workflows/paylas.yml` — GitHub Actions: 15 dakikada bir otomatik çalışma
- `data/` — daha önce işlenen haberler ve paylaşım kaydı (otomatik çalışma her seferinde depoya kaydeder)
- `fonts/` — Montserrat yazı tipi (OFL lisansı, `fonts/OFL.txt`)

Kurulum adımları: `KURULUM.md`

## Otomatik çalışma
GitHub Actions her 15 dakikada bir `python run.py --paylas` çalıştırır. Gereken gizli anahtarlar (depo → Settings →
Secrets and variables → Actions): `GEMINI_API_KEY`, `IG_ACCESS_TOKEN`, `FB_PAGE_TOKEN`.
Otomatik çalışma açıkken bilgisayardan `--paylas` çalıştırmayın (iki ayrı paylaşım kaydı oluşur);
denemeler için `python run.py` (paylaşmaz) yeterli.
