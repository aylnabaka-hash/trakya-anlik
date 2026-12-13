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


def uret(h: dict, p: dict, kok: Path, kullanilan: set[int] | None = None) -> Path:
    """Haber için Reels videosu üretir, mp4 yolunu döndürür. Hata olursa istisna fırlatır."""
    kok.parent.mkdir(parents=True, exist_ok=True)
    baslik = p["gorsel_basligi"]
    kategori = p.get("kategori") or "diğer"
    konum = p.get("konum") or h["il"]
    sorgu = p.get("gorsel_arama", "")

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

    k1 = baslik_katmani(baslik, kategori, konum, h["il"], kredi, kok.with_name(kok.name + "_k1.png"))
    k2 = metin_katmani(baslik, p.get("aciklama", ""), kategori, h["il"], kok.with_name(kok.name + "_k2.png"))
    ses = muzik.uret(kok.with_name(kok.name + "_muzik.wav"), sure=SURE, tohum=_secim(h["id"], 10_000))
    return birlestir(arka, video_mu, k1, k2, ses, kok.with_suffix(".mp4"))
