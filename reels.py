"""Stok videolu Reels üretici (1080x1920, 9:16, ~15 sn).

Akış:
  1. Pixabay'den habere uygun telifsiz stok video (Gemini'nin verdiği İngilizce "gorsel_arama" ifadesiyle).
     Video bulunamazsa telifsiz fotoğraf (Pixabay ya da assets/sehir) yavaşça yakınlaşarak kullanılır.
  2. Üstüne iki katman: önce başlık (kapak kartıyla aynı tasarım), sonra haberin kısa metni.
  3. Arka planda kodla üretilen telifsiz müzik (muzik.py).

Instagram'ın altta açıklama/düğme, üstte sekme alanı yazıları örtmesin diye
yazılar GUVENLI_UST ile H - GUVENLI_ALT arasında tutulur.
Haber sitelerinin fotoğraf/videoları KULLANILMAZ (telif).
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

import requests
from PIL import Image, ImageDraw

import card
import config
import muzik
from card import (ARKA_UST, KATEGORI_RENK, LOGO_YOLU, MARKA_KIRMIZI, S, _metni_hazirla, _wrap, font,
                  tr_upper)
from foto import bul as foto_bul

W, H = 1080, 1920
FPS = 30
SURE = 15.0            # saniye
BASLIK_BITIS = 6.2     # başlık katmanı bu saniyede kaybolur, metin katmanı gelir
GUVENLI_UST = 210
GUVENLI_ALT = 400


def _secim(anahtar: str, adet: int) -> int:
    return int(hashlib.md5(anahtar.encode()).hexdigest(), 16) % max(adet, 1)


def ffmpeg() -> str:
    yol = shutil.which("ffmpeg")
    if yol:
        return yol
    import imageio_ffmpeg  # sistemde ffmpeg yoksa pip paketiyle gelen sürüm
    return imageio_ffmpeg.get_ffmpeg_exe()


# ---------------------------------------------------------------------------
# Stok video
# ---------------------------------------------------------------------------
son_video_id: int | None = None  # son seçilen Pixabay videosunun kimliği (aynı video sık tekrarlanmasın)


def _kucuk_resim(v: dict) -> str | None:
    for ad in ("medium", "small", "large", "tiny"):
        t = (v.get("videos", {}).get(ad) or {}).get("thumbnail")
        if t:
            return t
    if v.get("picture_id"):
        return f"https://i.vimeocdn.com/video/{v['picture_id']}_640x360.jpg"
    return None


def _gemini_sec(adaylar: list[dict], haber: dict) -> int | None:
    """Adayların küçük resimlerini Gemini'ye gösterir. Uygun olanın sırasını (0'dan) döndürür;
    hiçbiri uygun değilse -1. Kontrol yapılamazsa (kota, ağ) None."""
    if not os.environ.get("GEMINI_API_KEY"):
        return None
    try:
        from google.genai import types
        from pydantic import BaseModel, Field

        from rewriter import _gemini

        class Secim(BaseModel):
            secim: int = Field(description="En uygun videonun numarası (1'den başlar); hiçbiri uygun değilse 0")
            neden: str = Field(description="Kısa gerekçe (Türkçe, tek cümle)")

        icerik: list = [
            f"Haber başlığı: {haber.get('baslik', '')}\nKategori: {haber.get('kategori', '')}\n"
            f"Yer: {haber.get('konum', '')} (Trakya, Türkiye)\nAy: {haber.get('ay', '')}\n"
            f"Haber özeti: {haber.get('ozet', '')[:400]}\n\nAday stok videoların birer karesi:"]
        for i, a in enumerate(adaylar, 1):
            icerik.append(f"Video {i}:")
            icerik.append(types.Part.from_bytes(data=a["resim"], mime_type="image/jpeg"))
        sistem = (
            "Bir yerel haber sayfasının Reels videosu için 'temsili görsel' olarak arka plan stok videosu seçiyorsun. "
            "Videonun haberdeki sahneyle mantıklı biçimde örtüşmesi gerekir; izleyici videoyu görünce "
            "konuyu yadırgamamalı. Şunları REDDET: konuyla ilgisiz sahneler; mevsime aykırı görüntü "
            "(ör. aralıkta yazlık plaj); belirgin yabancı yazı, tabela, bayrak veya Türkiye'de olmayacak manzara "
            "(palmiye ormanı, gökdelenler, çöl vb.); kaza, ölüm, şiddet gibi hassas haberlerde yüzü seçilen kişiler, "
            "kan, yaralı ya da gerçek olayı canlandırıyormuş gibi duran sahneler (bunlarda nötr görüntü seç: "
            "ambulans ışığı, gece yolu, şerit vb.); uygunsuz veya reklam gibi duran görüntüler. "
            "Uygun olanlar arasından en iyisini seç; hiçbiri uygun değilse 0 ver.")
        sonuc = _gemini(sistem, icerik, Secim, 0.2)
        print(f"    (video kontrolü: {sonuc.secim or 'hiçbiri uygun değil'} — {sonuc.neden})")
        return sonuc.secim - 1 if 1 <= sonuc.secim <= len(adaylar) else -1
    except Exception as e:  # kontrol yapılamadıysa paylaşım aksamasın
        print(f"    ! video kontrolü yapılamadı: {e}")
        return None


def video_bul(sorgu: str, anahtar: str, hedef: Path, haber: dict | None = None,
              kullanilan: set[int] | None = None) -> Path | None:
    """Pixabay'den stok video indirir (lisans: ticari kullanım serbest, atıf gerekmez).
    En popüler 5 aday Gemini'ye küçük resimleriyle gösterilir; haberle örtüşmüyorsa None döner
    (o zaman fotoğrafa geçilir)."""
    global son_video_id
    son_video_id = None
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key or not sorgu.strip():
        return None
    r = requests.get("https://pixabay.com/api/videos/",
                     params={"key": key, "q": sorgu[:100], "video_type": "film", "safesearch": "true",
                             "per_page": 30, "order": "popular"}, timeout=20)
    if r.status_code != 200:
        print(f"    ! Pixabay video hatası {r.status_code}")
        return None
    adaylar = []
    for v in r.json().get("hits", []):
        if (v.get("duration") or 0) < 6 or v.get("id") in (kullanilan or set()):
            continue
        surumler = v.get("videos", {})
        # 1080x1920'ye kırpılınca bulanık olmasın: dikeyse en az 1080 genişlik, yataysa en az 1080 yükseklik
        for ad in ("large", "medium"):
            s = surumler.get(ad) or {}
            w, h, url, boyut = s.get("width", 0), s.get("height", 0), s.get("url"), s.get("size", 0)
            if not url or boyut > 80_000_000:
                continue
            dikey = h > w
            if (dikey and w >= 1080) or (not dikey and h >= 1080):
                adaylar.append({"oncelik": 0 if dikey else 1, "url": url, "id": v.get("id"),
                                "kucuk": _kucuk_resim(v)})
                break
    if not adaylar:
        return None
    adaylar.sort(key=lambda a: a["oncelik"])
    adaylar = adaylar[:5]

    # Küçük resimleri indir ve Gemini'ye sor
    gosterilen = []
    for a in adaylar:
        try:
            k = requests.get(a["kucuk"], timeout=15) if a["kucuk"] else None
            if k is not None and k.status_code == 200 and k.headers.get("content-type", "").startswith("image/"):
                a["resim"] = k.content
                gosterilen.append(a)
        except requests.RequestException:
            pass
    secim = _gemini_sec(gosterilen, haber or {}) if gosterilen else None
    if secim == -1:
        print("    (stok videolar habere uymadı, fotoğraf kullanılacak)")
        return None
    secilen = gosterilen[secim] if secim is not None else adaylar[_secim(anahtar, len(adaylar))]

    hedef.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(secilen["url"], timeout=120, stream=True) as v:
        if v.status_code != 200 or not v.headers.get("content-type", "").startswith("video/"):
            return None
        with open(hedef, "wb") as f:
            for parca in v.iter_content(1 << 20):
                f.write(parca)
    son_video_id = secilen["id"]
    return hedef


# ---------------------------------------------------------------------------
# Katmanlar (saydam PNG)
# ---------------------------------------------------------------------------
def baslik_katmani(baslik: str, kategori: str, konum: str, il: str, kredi: str, cikti: Path) -> Path:
    """Kapak kartının 9:16, saydam, fotoğrafsız hâli (videonun üstüne konur)."""
    eski = card.H
    card.H = H
    try:
        return card.fotolu_kart_uret(baslik, kategori, konum, il, None, cikti, alt_yazi="",
                                     kredi=kredi, guvenli_alt=GUVENLI_ALT - 60)
    finally:
        card.H = eski


def metin_katmani(baslik: str, aciklama: str, kategori: str, il: str, cikti: Path) -> Path:
    """Videonun ikinci yarısı: yarı saydam zemin üstünde haberin kısa metni, güvenli alanda ortalı."""
    vurgu, vurgu_yazi = KATEGORI_RENK.get(kategori, KATEGORI_RENK["diğer"])
    img = Image.new("RGBA", (W * S, H * S), (*ARKA_UST, 185))
    d = ImageDraw.Draw(img, "RGBA")
    sol, sag = 80, W - 80
    genislik = sag - sol

    f_baslik, f_metin = font("black", 52), font("semibold", 44)
    baslik_satir = _wrap(baslik.strip(), f_baslik, genislik)[:3]
    paragraflar, _ = _metni_hazirla(aciklama)
    satirlar: list[tuple[str, bool]] = []
    for par in paragraflar:
        for i, s in enumerate(_wrap(par, f_metin, genislik)):
            satirlar.append((s, i == 0))

    logo_h, chip_h = 92, 52
    ust_blok = logo_h + 44 + chip_h + 30 + len(baslik_satir) * 64 + 34 + 6 + 40  # logo, çip, başlık, çizgi
    alt_blok = 40 + 50                                                          # "devamı" satırı
    alan = (H - GUVENLI_ALT) - GUVENLI_UST - ust_blok - alt_blok
    satir_h, par_bosluk = 64, 26
    secilen: list[tuple[str, bool]] = []
    yuk = 0
    for s in satirlar:
        ek = satir_h + (par_bosluk if s[1] and secilen else 0)
        if yuk + ek > alan:
            break
        secilen.append(s)
        yuk += ek
    if len(secilen) < len(satirlar) and secilen:
        # Kesildiyse mümkünse son tam cümlede bitir, değilse son satırı "…" ile kapat
        tam = max((i for i, (s, _) in enumerate(secilen) if s.rstrip().endswith((".", "!", "?", "…", '"'))),
                  default=-1)
        if tam >= 3:
            secilen = secilen[:tam + 1]
            yuk = sum(satir_h + (par_bosluk if ilk and j else 0) for j, (_, ilk) in enumerate(secilen))
    if len(secilen) < len(satirlar) and secilen and not secilen[-1][0].rstrip().endswith((".", "!", "?", "…")):
        son, ilk = secilen[-1]
        while son and f_metin.getlength(son + " …") > genislik * S:
            son = son.rsplit(" ", 1)[0]
        secilen[-1] = (son.rstrip(",;:") + " …", ilk)

    toplam = ust_blok + yuk + alt_blok
    y = GUVENLI_UST + max(0, ((H - GUVENLI_ALT) - GUVENLI_UST - toplam) // 2)

    if LOGO_YOLU.exists():
        logo = Image.open(LOGO_YOLU).convert("RGBA")
        logo = logo.resize((int(logo.width * logo_h * S / logo.height), logo_h * S), Image.LANCZOS)
        img.alpha_composite(logo, (sol * S - 8 * S, y * S))
    else:
        d.text((sol * S, (y + logo_h // 2) * S), config.SAYFA_ADI.upper(), font=font("black", 44),
               fill="white", anchor="lm")
    f_il = font("bold", 28)
    d.text((sag * S, (y + logo_h // 2) * S), tr_upper(il or config.BOLGE_ADI), font=f_il,
           fill=(205, 216, 228), anchor="rm")
    y += logo_h + 44

    f_kat = font("bold", 26)
    etiket = tr_upper(kategori.replace("-", " & "))
    cw = f_kat.getlength(etiket) / S + 40
    d.rounded_rectangle([sol * S, y * S, (sol + cw) * S, (y + chip_h) * S], radius=10 * S, fill=vurgu)
    d.text(((sol + cw / 2) * S, (y + chip_h / 2) * S), etiket, font=f_kat, fill=vurgu_yazi, anchor="mm")
    y += chip_h + 30

    for s in baslik_satir:
        d.text((sol * S, y * S), s, font=f_baslik, fill="white")
        y += 64
    y += 34
    d.rectangle([sol * S, y * S, (sol + 120) * S, (y + 6) * S], fill=MARKA_KIRMIZI)
    y += 6 + 40

    for i, (s, ilk) in enumerate(secilen):
        if ilk and i:
            y += par_bosluk
        d.text((sol * S, y * S), s, font=f_metin, fill=(232, 238, 245))
        y += satir_h

    y += 40
    f_alt = font("semibold", 30)
    d.text((sol * S, (y + 20) * S), "Haberin tamamı açıklamada", font=f_alt, fill=(205, 216, 228), anchor="lm")
    d.text((sag * S, (y + 20) * S), config.INSTAGRAM_KULLANICI, font=font("bold", 30), fill="white", anchor="rm")

    cikti.parent.mkdir(parents=True, exist_ok=True)
    img.resize((W, H), Image.LANCZOS).save(cikti, "PNG")
    return cikti


# ---------------------------------------------------------------------------
# Birleştirme
# ---------------------------------------------------------------------------
def _calistir(komut: list[str]) -> None:
    r = subprocess.run(komut, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError("ffmpeg hatası: " + r.stderr.strip()[-600:])


def birlestir(arka: Path, video_mu: bool, katman1: Path, katman2: Path, ses: Path, cikti: Path) -> Path:
    if video_mu:
        giris = ["-stream_loop", "-1", "-i", str(arka)]
        taban = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                 f"fps={FPS},trim=duration={SURE},setpts=PTS-STARTPTS,setsar=1[bg]")
    else:  # fotoğraf: yavaş yakınlaşma
        kare = int(SURE * FPS)
        giris = ["-i", str(arka)]
        taban = (f"[0:v]scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},"
                 f"zoompan=z='min(zoom+0.0005,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                 f":d={kare}:s={W}x{H}:fps={FPS},setsar=1[bg]")
    filtre = ";".join([
        taban,
        f"[1:v]format=rgba,fade=in:st=0.2:d=0.5:alpha=1,fade=out:st={BASLIK_BITIS - 0.5}:d=0.5:alpha=1[k1]",
        f"[2:v]format=rgba,fade=in:st={BASLIK_BITIS}:d=0.5:alpha=1[k2]",
        "[bg][k1]overlay=0:0[a]",
        "[a][k2]overlay=0:0,format=yuv420p[v]",
        f"[3:a]afade=in:d=0.5,afade=out:st={SURE - 1.5}:d=1.5[s]",
    ])
    komut = [ffmpeg(), "-y", "-loglevel", "error", *giris,
             "-loop", "1", "-t", str(SURE), "-i", str(katman1),
             "-loop", "1", "-t", str(SURE), "-i", str(katman2),
             "-i", str(ses),
             "-filter_complex", filtre, "-map", "[v]", "-map", "[s]",
             "-t", str(SURE), "-r", str(FPS),
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-profile:v", "high", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart", str(cikti)]
    _calistir(komut)
    return cikti


# ---------------------------------------------------------------------------
# Haberin kendi videosu (izinli yerel sitelerden)
# ---------------------------------------------------------------------------
son_kaynak: str | None = None  # haberin kendi videosu kullanıldıysa kaynak adı (açıklamaya da yazılır)
KUTU_Y0, KUTU_MAX_H = 700, 700   # videonun duracağı kutu (üstünde başlık, altında kaynak)


def video_bilgi(dosya: Path) -> tuple[float, bool, int, int]:
    """(süre sn, ses var mı, genişlik, yükseklik) - ffprobe olmadan ffmpeg çıktısından."""
    r = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(dosya)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    sure = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    b = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", r.stderr)
    w, h = (int(b.group(1)), int(b.group(2))) if b else (0, 0)
    d = re.search(r"rotate\s*:\s*(-?\d+)|displaymatrix: rotation of (-?\d+)", r.stderr)
    if d and abs(int(d.group(1) or d.group(2))) in (90, 270):
        w, h = h, w
    return sure, "Audio:" in r.stderr, w, h


def kaynak_video_indir(url: str, hedef: Path) -> Path | None:
    hedef.parent.mkdir(parents=True, exist_ok=True)
    if ".m3u8" in url.lower():
        _calistir([ffmpeg(), "-y", "-loglevel", "error", "-i", url, "-t", str(config.KAYNAK_VIDEO_MAX_SN + 5),
                   "-c", "copy", str(hedef)])
        return hedef if hedef.exists() and hedef.stat().st_size > 50_000 else None
    with requests.get(url, timeout=120, stream=True, headers={"User-Agent": "Mozilla/5.0"}) as v:
        tur = v.headers.get("content-type", "")
        if v.status_code != 200 or not (tur.startswith("video/") or "octet-stream" in tur):
            return None
        toplam = 0
        with open(hedef, "wb") as f:
            for parca in v.iter_content(1 << 20):
                toplam += len(parca)
                if toplam > 250_000_000:
                    return None
                f.write(parca)
    return hedef if hedef.stat().st_size > 50_000 else None


def _kareler(dosya: Path, sure: float, adet: int = 3) -> list[bytes]:
    kareler = []
    for i in range(adet):
        t = max(0.5, sure * (i + 0.5) / adet)
        r = subprocess.run([ffmpeg(), "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(dosya), "-frames:v", "1",
                            "-vf", "scale=720:-2", "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True)
        if r.returncode == 0 and r.stdout:
            kareler.append(r.stdout)
    return kareler


def ajans_kontrol(kareler: list[bytes], kaynak: str) -> tuple[bool, str]:
    """(kullanılabilir mi, gerekçe). Haber ajansı / TV kanalı / başka sayfa logosu varsa kullanılmaz.
    Kontrol yapılamazsa da kullanılmaz (emin olmadan başkasının görüntüsünü yayınlamayalım)."""
    if not kareler or not os.environ.get("GEMINI_API_KEY"):
        return False, "kontrol yapılamadı"
    try:
        from google.genai import types
        from pydantic import BaseModel, Field

        from rewriter import _gemini

        class Logo(BaseModel):
            baska_logo_var: bool = Field(description="Görüntüde haber ajansı, TV kanalı, başka bir haber sitesi "
                                                     "veya sosyal medya sayfasına ait logo/filigran var mı")
            hangisi: str = Field(description="Varsa logonun sahibi (ör. İHA, DHA, AA, Show TV, @sayfa); yoksa boş")
            uygunsuz: bool = Field(description="Kan, ceset, açıkça seçilen yaralı ya da şiddet anı var mı")

        icerik: list = [f"Bu kareler {kaynak} sitesindeki bir haber videosundan. {kaynak} sitesinin kendi logosu "
                        "sorun değil; başka kurumların logosunu/filigranını ara."]
        for k in kareler:
            icerik.append(types.Part.from_bytes(data=k, mime_type="image/jpeg"))
        sistem = ("Video karelerinde köşelerdeki logo ve filigranları dikkatle incele. İHA, DHA, AA, ANKA, "
                  "TV kanalı logoları, 'muhabir', başka haber siteleri ya da @kullanıcı filigranları "
                  "'başka logo' sayılır. Belediye/valilik gibi resmi kurum logoları da başka logo sayılır.")
        r = _gemini(sistem, icerik, Logo, 0.0)
        if r.baska_logo_var:
            return False, f"başka kurum logosu var ({r.hangisi or 'belirsiz'})"
        if r.uygunsuz:
            return False, "hassas/uygunsuz görüntü"
        return True, "logo yok"
    except Exception as e:
        return False, f"kontrol yapılamadı: {e}"


def kaynak_katmani(baslik: str, kategori: str, konum: str, kaynak: str, kutu: tuple[int, int, int, int],
                   cikti: Path) -> Path:
    """Üstte logo + başlık kutusu, ortada video için boşluk, altta konum ve 'Görüntü: kaynak'."""
    from datetime import datetime
    x0, y0, x1, y1 = kutu
    vurgu, vurgu_yazi = KATEGORI_RENK.get(kategori, KATEGORI_RENK["diğer"])
    img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, W * S, y0 * S], fill=(*ARKA_UST, 200))           # üst bant
    d.rectangle([0, y1 * S, W * S, H * S], fill=(*ARKA_UST, 200))       # alt bant

    sol, sag = 56, W - 56
    logo_h = 84
    if LOGO_YOLU.exists():
        logo = Image.open(LOGO_YOLU).convert("RGBA")
        logo = logo.resize((int(logo.width * logo_h * S / logo.height), logo_h * S), Image.LANCZOS)
        img.alpha_composite(logo, ((sol - 8) * S, GUVENLI_UST * S))
    now = datetime.now()
    tarih = f"{now.day} {card.AYLAR[now.month - 1]} {now.year}"
    d.text((sag * S, (GUVENLI_UST + logo_h // 2) * S), tarih, font=font("bold", 28), fill=(205, 216, 228),
           anchor="rm")

    # Başlık: beyaz kutu, solda kırmızı şerit, siyah kalın yazı
    alan_ust, alan_alt = GUVENLI_UST + logo_h + 30, y0 - 28
    boyut = 64
    while True:
        f = font("black", boyut)
        satirlar = _wrap(tr_upper(baslik), f, sag - sol - 60)
        satir_h = int(boyut * 1.18)
        yuk = len(satirlar) * satir_h + 40
        if (yuk <= alan_alt - alan_ust and len(satirlar) <= 4) or boyut <= 40:
            break
        boyut -= 4
    satirlar = satirlar[:4]
    yk = alan_alt - yuk
    d.rounded_rectangle([sol * S, yk * S, sag * S, (yk + yuk) * S], radius=12 * S, fill=(255, 255, 255, 245))
    d.rectangle([sol * S, yk * S, (sol + 14) * S, (yk + yuk) * S], fill=MARKA_KIRMIZI)
    for i, st in enumerate(satirlar):
        d.text(((sol + 36) * S, (yk + 20 + i * satir_h) * S), st, font=f, fill=(12, 16, 24))
    # Kategori çipi başlık kutusunun hemen üstünde
    f_kat = font("bold", 26)
    etiket = tr_upper(kategori.replace("-", " & "))
    cw = f_kat.getlength(etiket) / S + 36
    d.rounded_rectangle([sol * S, (yk - 62) * S, (sol + cw) * S, (yk - 14) * S], radius=10 * S, fill=vurgu)
    d.text(((sol + cw / 2) * S, (yk - 38) * S), etiket, font=f_kat, fill=vurgu_yazi, anchor="mm")

    # Alt: konum, kaynak, hesap adı
    y = y1 + 36
    if konum:
        card._pin(d, sol, y + 2, 36, vurgu)
        d.text(((sol + 44) * S, (y + 20) * S), konum, font=font("semibold", 34), fill="white", anchor="lm")
        y += 60
    d.text((sol * S, (y + 18) * S), f"Görüntü: {kaynak}", font=font("semibold", 28), fill=(205, 216, 228),
           anchor="lm")
    d.text((sag * S, (y + 18) * S), config.INSTAGRAM_KULLANICI, font=font("bold", 30), fill="white", anchor="rm")

    cikti.parent.mkdir(parents=True, exist_ok=True)
    img.resize((W, H), Image.LANCZOS).save(cikti, "PNG")
    return cikti


def kaynak_videodan_uret(h: dict, p: dict, kok: Path) -> Path | None:
    """Haberin kendi videosuyla Reels. Uygun değilse None (stok videoya geçilir)."""
    global son_kaynak
    from urllib.parse import urlparse
    alan = urlparse(h.get("url", "")).netloc.lower().removeprefix("www.")
    kaynak = config.VIDEO_IZINLI_SITELER.get(alan)
    if not (h.get("video") and kaynak):
        return None
    try:
        ham = kaynak_video_indir(h["video"], kok.with_name(kok.name + "_kaynak.mp4"))
    except (requests.RequestException, RuntimeError) as e:
        print(f"    ! haber videosu indirilemedi: {e}")
        return None
    if not ham:
        print("    ! haber videosu indirilemedi")
        return None
    sure, ses_var, vw, vh = video_bilgi(ham)
    if sure < 4 or not vw:
        print(f"    ! haber videosu kullanılamaz (süre {sure:.0f} sn)")
        return None
    uygun, neden = ajans_kontrol(_kareler(ham, sure), kaynak)
    print(f"    (haber videosu kontrolü: {neden})")
    if not uygun:
        return None

    sure = min(sure, float(config.KAYNAK_VIDEO_MAX_SN))
    # Video kutusu: tam genişlik, en fazla KUTU_MAX_H yükseklik
    bw = W
    bh = int(round(W * vh / vw))
    if bh > KUTU_MAX_H:
        bh = KUTU_MAX_H
        bw = int(round(bh * vw / vh)) // 2 * 2
    bh = bh // 2 * 2
    x0 = (W - bw) // 2
    kutu = (x0, KUTU_Y0, x0 + bw, KUTU_Y0 + bh)
    katman = kaynak_katmani(p["gorsel_basligi"], p.get("kategori") or "diğer", p.get("konum") or h["il"],
                            kaynak, kutu, kok.with_name(kok.name + "_kaynak.png"))
    girisler = ["-i", str(ham), "-loop", "1", "-t", f"{sure:.2f}", "-i", str(katman)]
    filtre = [
        f"[0:v]split[a][b]",
        f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:2,"
        f"eq=brightness=-0.12,setsar=1[bg]",
        f"[b]scale={bw}:{bh},setsar=1[fg]",
        f"[bg][fg]overlay={x0}:{KUTU_Y0}[v1]",
        f"[v1][1:v]overlay=0:0,fps={FPS},format=yuv420p[v]",
    ]
    if ses_var:
        filtre.append(f"[0:a]afade=out:st={max(0, sure - 1):.2f}:d=1[s]")
    else:
        ses = muzik.uret(kok.with_name(kok.name + "_muzik.wav"), sure=sure, tohum=_secim(h["id"], 10_000))
        girisler += ["-i", str(ses)]
        filtre.append(f"[2:a]afade=out:st={max(0, sure - 1.5):.2f}:d=1.5[s]")
    cikti = kok.with_suffix(".mp4")
    _calistir([ffmpeg(), "-y", "-loglevel", "error", *girisler, "-filter_complex", ";".join(filtre),
               "-map", "[v]", "-map", "[s]", "-t", f"{sure:.2f}", "-r", str(FPS),
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-profile:v", "high", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart", str(cikti)])
    son_kaynak = kaynak
    print(f"    (Reels arka planı: haberin kendi videosu · {kaynak})")
    return cikti


def uret(h: dict, p: dict, kok: Path, kullanilan: set[int] | None = None, stok_serbest: bool = True) -> Path:
    """Haber için Reels videosu üretir, mp4 yolunu döndürür. Hata olursa istisna fırlatır."""
    kok.parent.mkdir(parents=True, exist_ok=True)
    baslik = p["gorsel_basligi"]
    kategori = p.get("kategori") or "diğer"
    konum = p.get("konum") or h["il"]
    sorgu = p.get("gorsel_arama", "")
    global son_kaynak
    son_kaynak = None
    try:
        kendi = kaynak_videodan_uret(h, p, kok)
        if kendi:
            return kendi
    except Exception as e:  # haber videosu olmazsa stok videoyla devam
        print(f"    ! haber videosuyla Reels yapılamadı: {e}")
    son_kaynak = None
    if not stok_serbest:  # günlük stok Reels hakkı yoksa normal gönderiye dönülür
        raise RuntimeError("haber videosu kullanılamadı ve stok Reels sırası değil")

    arka, video_mu, kredi = None, False, ""
    try:
        from datetime import datetime
        haber = {"baslik": baslik, "kategori": kategori, "konum": konum, "ozet": p.get("aciklama", ""),
                 "ay": card.AYLAR[datetime.now().month - 1].capitalize()}
        arka = video_bul(sorgu, h["id"], kok.with_name(kok.name + "_stok.mp4"), haber, kullanilan)
    except (requests.RequestException, ValueError) as e:
        print(f"    ! Pixabay videoya ulaşılamadı: {e}")
    if arka:
        video_mu, kredi = True, "Pixabay"
    else:
        arka, kaynak = foto_bul(sorgu, h["il"], h["id"], kok.with_name(kok.name + "_foto.jpg"))
        if not arka:
            raise RuntimeError("ne stok video ne fotoğraf bulundu")
        kredi = "Pixabay" if kaynak == "pixabay" else ""
    print(f"    (Reels arka planı: {'stok video' if video_mu else 'fotoğraf'}{' · ' + kredi if kredi else ''})")

    k1 = baslik_katmani(baslik, kategori, konum, h["il"], "", kok.with_name(kok.name + "_k1.png"))
    k2 = metin_katmani(baslik, p.get("aciklama", ""), kategori, h["il"], kok.with_name(kok.name + "_k2.png"))
    ses = muzik.uret(kok.with_name(kok.name + "_muzik.wav"), sure=SURE, tohum=_secim(h["id"], 10_000))
    return birlestir(arka, video_mu, k1, k2, ses, kok.with_suffix(".mp4"))
