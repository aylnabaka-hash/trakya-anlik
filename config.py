"""Trakya Haber botu ayarları. Burayı değiştirerek sistemi yönetebilirsiniz."""

# ---------------------------------------------------------------------------
# BÖLGE
# ---------------------------------------------------------------------------
# İl -> ilçeler. Filtre, yapay zekâ talimatı ve hashtagler buradan üretilir.
BOLGE_ADI = "Trakya"
BOLGE = {
    "Edirne": ["Edirne", "Enez", "Havsa", "İpsala", "Keşan", "Lalapaşa", "Meriç", "Süloğlu", "Uzunköprü"],
    "Kırklareli": ["Kırklareli", "Babaeski", "Demirköy", "Kofçaz", "Lüleburgaz", "Pehlivanköy", "Pınarhisar", "Vize"],
    "Tekirdağ": ["Tekirdağ", "Süleymanpaşa", "Çorlu", "Çerkezköy", "Kapaklı", "Ergene", "Malkara",
                 "Hayrabolu", "Şarköy", "Marmaraereğlisi", "Muratlı", "Saray"],
}

# Bir ilin haberleri sayfayı doldurmasın diye bir çalışmadaki üst sınır (ör. {"Tekirdağ": 5}).
# Boş = sınır yok (MAX_POSTS_PER_RUN geçerli).
IL_KOTASI = {}

# ---------------------------------------------------------------------------
# HABER KAYNAKLARI
# ---------------------------------------------------------------------------
# Google News aramaları (son 24 saat). Belirsiz ilçe adlarına il adı eklendi.
GOOGLE_NEWS_QUERIES = [
    "Trakya",
    # Edirne
    "Edirne", "Keşan", "Uzunköprü", "İpsala", "Enez", "Havsa", "Lalapaşa", "Meriç Edirne", "Süloğlu",
    # Kırklareli
    "Kırklareli", "Lüleburgaz", "Babaeski", "Demirköy", "Pınarhisar", "Vize Kırklareli", "Kofçaz", "Pehlivanköy",
    # Tekirdağ
    "Tekirdağ", "Çorlu", "Çerkezköy", "Süleymanpaşa", "Kapaklı", "Ergene Tekirdağ", "Malkara",
    "Hayrabolu", "Şarköy", "Marmaraereğlisi", "Muratlı", "Saray Tekirdağ",
]

# Yerel sitelerin kendi RSS akışları (linkler doğrudan haber sayfasına gider).
RSS_FEEDS = [
    "https://www.corluhaber.com.tr/rss",
]

# ---------------------------------------------------------------------------
# BÖLGE FİLTRESİ
# ---------------------------------------------------------------------------
# Haber başlığında veya metninde bunlardan biri geçmeli.
# "Vize", "Meriç", "Saray" gibi başka anlamı olan kelimeler bilerek yok;
# o ilçelerin haberlerinde il adı da geçtiği için yine yakalanırlar.
_BELIRSIZ = {"Vize", "Meriç", "Saray"}
STRONG_KEYWORDS = [
    ilce.replace("İ", "i").replace("I", "ı").lower() for ilceler in BOLGE.values() for ilce in ilceler if ilce not in _BELIRSIZ
] + ["trakya", "namık kemal üniversitesi", "nkü", "kırklareli üniversitesi"]

# Bölge kelimesi içerse de bölge sayılmayacak ifadeler (Yunanistan'daki Batı Trakya vb.).
EXCLUDE_PHRASES = ["batı trakya"]

# Bu kelimeler başlıkta geçerse haber atlanır (reklam, ilan, alakasız içerik).
BLOCK_KEYWORDS = [
    "burç", "fal ", "namaz vakti", "iftar vakti", "hava durumu", "nöbetçi eczane",
    "canlı izle", "maç özeti", "ilan", "vefat ilanı", "ihale dergisi", "ihale bülteni", "ihale sonuçları",
]

# Paylaşılmadan önce haberin kaç saatten yeni olması gerektiği.
MAX_AGE_HOURS = 24

# ---------------------------------------------------------------------------
# YAPAY ZEKÂ
# ---------------------------------------------------------------------------
# "gemini" (ücretsiz katman) veya "claude"
AI_PROVIDER = "gemini"

GEMINI_MODEL = "gemini-3.5-flash"
# Claude seçeneği: claude-opus-5-5 (en kaliteli), claude-sonnet-5-5, claude-haiku-5-5 (en ucuz)
CLAUDE_MODEL = "claude-opus-5-5"

# Sayfanın adı ve yazım tarzı. Burayı istediğiniz gibi değiştirebilirsiniz.
SAYFA_ADI = "Trakya Anlık"
MARKA_HASHTAG = "#trakyaanlık"
INSTAGRAM_KULLANICI = "@trakyanlik"
YAZIM_TARZI = """
- Samimi ama ciddi, yerel bir haber sayfası dili.
- Kısa paragraflar, mobilde rahat okunur.
- Clickbait yok, abartı yok, "ŞOK", "SON DAKİKA" gibi ifadeler sadece gerçekten acil durumlarda.
- Uygun yerlerde 1-3 emoji (📍 konum, 🚨 acil durum, 🏛️ belediye vb.), aşırıya kaçma.
"""

# Bir çalışmada en fazla kaç aday haberin metni çekilsin.
MAX_POSTS_PER_RUN = 10

# ---------------------------------------------------------------------------
# INSTAGRAM PAYLAŞIMI
# ---------------------------------------------------------------------------
GRAPH_API_VERSION = "v27.0"
CALISMA_BASINA_PAYLASIM = 1   # bot her çalıştığında en fazla kaç gönderi atsın (15 dk'da bir çalışır)
GUNLUK_PAYLASIM_LIMITI = 15   # 24 saatte en fazla (Instagram'ın sınırı 100; spam görünmemek için düşük)
PAYLASIM_ARALIGI_DK = 60      # iki normal gönderi arasında en az bu kadar dakika olsun
# Acil/önemli haberler (deprem, can kayıplı kaza, okul tatili, yol kapanması...) için istisna:
# 60 dk aralığı, günlük sınırı ve gece saatlerini beklemeden paylaşılır, ama 24 saatte en fazla bu kadar ek gönderi.
ACIL_GUNLUK_EK = 4
ACIL_MODU_ADET = 3              # acil modunda bir çalışmada en fazla kaç haber yapay zekâya sorulsun
# Limit dolduğunda veya gece, yapay zekâ kotasını harcamamak için sadece başlığında bu kelimelerden biri
# geçen haberler "acil mi?" diye yapay zekâya sorulur. Son kararı yapay zekâ verir.
ACIL_ON_KELIMELER = [
    "deprem", "sarsıntı", "yangın", "alev", "patlama", "sel ", "sel,", "su baskını", "taşkın", "heyelan",
    "fırtına", "hortum", "kar yağışı", "tipi", "buzlanma", "turuncu uyarı", "kırmızı uyarı", "meteorolojik uyarı",
    "hayatını kaybetti", "öldü", "can verdi", "ölü", "yaralı", "zincirleme", "devrildi", "çarpıştı",
    "tatil edildi", "okullar tatil", "eğitime ara", "kapandı", "kapatıldı", "ulaşıma kapa", "trafiğe kapa",
    "kayıp", "kayboldu", "aranıyor", "tahliye", "zehirlen", "son dakika", "acil",
]
PAYLASIM_SAATLERI = (7, 24)   # sadece bu saatler arasında paylaş (07:00-24:00, Türkiye saati)
GORSEL_DALI = "main"          # kart görsellerinin yükleneceği GitHub dalı
FACEBOOK_PAYLAS = True        # Facebook Sayfasına da paylaş (FB_PAGE_ID ve FB_PAGE_TOKEN tanımlıysa)
KARUSEL = True                # gönderiyi kaydırmalı paylaş: 1. görsel başlık kartı, sonrakiler haber metni
KARUSEL_MAX_METIN_SAYFA = 3   # başlık kartından sonra en fazla kaç metin sayfası (fazlası açıklamada kalır)
FOTOLU_KAPAK = True           # kapakta telifsiz temsili fotoğraf (Pixabay, yoksa assets/sehir); bulunamazsa düz kart
REELS = True                  # bazı haberleri kaydırmalı gönderi yerine stok videolu Reels olarak paylaş
REELS_GUNLUK = 15             # 24 saatte en fazla kaç Reels (normal gönderilerin hepsi Reels olabilir)
REELS_ARALIGI_SAAT = 0        # iki Reels arasında en az bu kadar saat (0 = sınır yok)
REELS_SAATLERI = (7, 24)      # Reels paylaşılabilecek saatler (normal paylaşım saatleriyle aynı)

# Haberin kendi fotoğrafını ve videosunu kullanmak için izin veren yerel siteler (alan adı -> kaynak satırında yazacak ad).
# Bu sitelerdeki haberde video varsa stok video yerine o kullanılır, Reels'te "Görüntü: ..." yazılır.
# Videoda haber ajansı logosu (İHA, DHA, AA...) varsa kullanılmaz: o görüntünün hakkı ajansındır.
IZINLI_SITELER = {
    "tekirdagyenihaber.com": "tekirdagyenihaber.com",
    "corluhaber.com.tr": "corluhaber.com.tr",
    "cerkezkoyhaber.com.tr": "cerkezkoyhaber.com.tr",
    "babaeskisozgazetesi.com": "babaeskisozgazetesi.com",
    "muratlihizmetgazetesi.com": "muratlihizmetgazetesi.com",
    "tekirdagkenthaber.com": "tekirdagkenthaber.com",
    # 2026-12-20: kullanıcının izin aldığını bildirdiği diğer Trakya yerel siteleri
    "edirneahval.com": "edirneahval.com",
    "edirnesonhaber.com": "edirnesonhaber.com",
    "edirnehaber.org": "edirnehaber.org",
    "edirnetv.com": "edirnetv.com",
    "kesanpostasi.com": "kesanpostasi.com",
    "alternatifgazetesi.com": "alternatifgazetesi.com",
    "yesilyurtgazete.com": "yesilyurtgazete.com",
    "ehamedya.com.tr": "ehamedya.com.tr",
    "saraymedya.com": "saraymedya.com",
    "kapakligazetesi.com.tr": "kapakligazetesi.com.tr",
    "corludahaber.com": "corludahaber.com",
    "cerkezkoy.com.tr": "cerkezkoy.com.tr",
    "trakyagazetesi.com.tr": "trakyagazetesi.com.tr",
    "batiekspres.com": "batiekspres.com",
}
VIDEO_IZINLI_SITELER = IZINLI_SITELER  # eski ad
HABER_FOTOGRAFI = True        # izinli sitelerde haberin kendi fotoğrafını kapakta kullan
KAYNAK_VIDEO_MAX_SN = 60      # haber videosunun en fazla bu kadar saniyesi kullanılır

# "Trakya'yı Keşfet" serisi (assets/kesfet.json): bölgenin tarihi/doğal güzellikleri, Reels
KESFET = True
KESFET_GUNLERI = (2, 5)       # haftanın hangi günleri (0=Pazartesi ... 6=Pazar): Çarşamba ve Cumartesi
KESFET_SAATLERI = (12, 20)    # bu saatler arasında, o gün bir kez
