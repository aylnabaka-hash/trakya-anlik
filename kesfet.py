"""Trakya'yı Keşfet serisi: haftada 1-2 kez bölgenin tarihi/doğal güzelliklerini tanıtan Reels.

Görüntüler: resmi kurumların yayınladığı tanıtım videoları (kaynak yazılır) ve CC0 şehir fotoğrafları.
Kütüphane: assets/kesfet.json. Bilgiler yalnızca Türkçe Vikipedi makalesinden alınır (Gemini kaynak dışı bilgi eklemez). Tanıtım filmlerinin müziği telif sorunu çıkarmasın diye
orijinal ses kullanılmaz, kodla üretilen müzik konur.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from PIL import Image, ImageDraw
from pydantic import BaseModel, Field

import card
import config
import muzik
import reels
from card import ARKA_UST, LOGO_YOLU, MARKA_KIRMIZI, S, _wrap, font, tr_upper

KOK = Path(__file__).parent
KUTUPHANE = KOK / "assets" / "kesfet.json"
W, H = reels.W, reels.H
SURE = 19.0
MADDE_ZAMAN = (3.0, 8.0, 13.0)       # maddelerin ekrana geldiği saniyeler
KUTU_Y0, KUTU_H = 540, 560            # video/fotoğraf kutusu (üstünde başlık, altında konum ve maddeler)


class Icerik(BaseModel):
    baslik: str = Field(description="Kısa, merak uyandıran başlık (en fazla 45 karakter), ör. 'Selimiye'nin bilinmeyen 3 sırrı'")
    maddeler: list[str] = Field(description="Tam 3 kısa ve doğrulanmış bilgi; her biri en fazla 90 karakter")
    aciklama: str = Field(description="Instagram açıklaması: 3-5 cümle, samimi ve bilgilendirici, sonunda takipçiye bir soru")
    hashtagler: list[str] = Field(description="5-8 hashtag (# ile)")


def kutuphane() -> list[dict]:
    return json.loads(KUTUPHANE.read_text(encoding="utf-8"))


def sec(kullanilan: list[str]) -> dict:
    """Son kullanılanlardan uzak, sıradaki konu. kullanilan: eskiden yeniye konu id'leri."""
    konular = kutuphane()
    for k in konular:
        if k["id"] not in kullanilan:
            return k
    sira = {kid: i for i, kid in enumerate(kullanilan)}  # hepsi kullanıldıysa en eski kullanılanı seç
    return min(konular, key=lambda k: sira.get(k["id"], -1))


# ---------------------------------------------------------------------------
# Metin: Türkçe Vikipedi makalesi kaynak, Gemini sadece oradaki bilgileri kullanır
# ---------------------------------------------------------------------------
VIKI = "https://tr.wikipedia.org/w/api.php"
UA = {"User-Agent": "TrakyaAnlikBot/1.0 (yerel haber sayfasi)"}


def viki_metni(konu: dict) -> tuple[str, str]:
    """(makale başlığı, düz metin). Bulunamazsa ("", "")."""
    import requests
    baslik = konu.get("viki")
    if not baslik:
        r = requests.get(VIKI, params={"action": "query", "list": "search", "srsearch": f"{konu['konu']} {konu['il']}",
                                       "srlimit": 1, "format": "json"}, headers=UA, timeout=20).json()
        sonuc = r.get("query", {}).get("search", [])
        if not sonuc:
            return "", ""
        baslik = sonuc[0]["title"]
    r = requests.get(VIKI, params={"action": "query", "prop": "extracts", "explaintext": 1, "titles": baslik,
                                   "redirects": 1, "format": "json"}, headers=UA, timeout=20).json()
    for sayfa in r.get("query", {}).get("pages", {}).values():
        metin = sayfa.get("extract") or ""
        if len(metin) > 300:
            return sayfa.get("title", baslik), metin[:12000]
    return "", ""


class _Kontrol(Icerik):
    konuyla_ilgili: bool = Field(description="Verilen kaynak metin gerçekten bu konu hakkında mı")


class _Dogrulama(BaseModel):
    maddeler: list[str] = Field(description="Her ifadenin kaynağa sadık hâli (en fazla 90 karakter); "
                                            "kaynakta yoksa boş metin; sıra korunur")
    aciklama: str = Field(description="Kaynağa sadık, düzeltilmiş açıklama (sondaki soru korunur)")


def icerik_yaz(konu: dict) -> Icerik:
    from rewriter import _gemini

    makale, metin = viki_metni(konu)
    if not metin:
        raise RuntimeError(f"Vikipedi'de kaynak bulunamadı: {konu['konu']}")
    sistem = (
        "Trakya'da yerel bir haber sayfasının 'Trakya'yı Keşfet' Reels serisi için kısa metin yazıyorsun. "
        "YALNIZCA sana verilen kaynak metindeki bilgileri kullan; kaynakta olmayan hiçbir tarih, sayı, isim veya "
        "iddia ekleme. Kaynakta 'rivayete göre/söylenir' denen bilgileri kesin bilgi gibi yazma. Abartı ve süslü "
        "dil yok; ilginç, az bilinen ama kaynakta açıkça geçen bilgileri seç. Türkçe yaz.")
    istem = (f"Konu: {konu['konu']} ({konu['yer']})\nKaynak (Vikipedi: {makale}):\n{metin}\n\n"
             "baslik en fazla 45 karakter; tam 3 madde, her biri en fazla 90 karakter; aciklama 3-5 cümle ve sonunda "
             "takipçiye bir soru (ör. 'Siz hiç gittiniz mi?'); 5-8 Türkçe hashtag. Kaynak metin bu konu hakkında "
             "değilse konuyla_ilgili=false ver.")
    ic = _gemini(sistem, istem, _Kontrol, 0.4)
    if not ic.konuyla_ilgili or len(ic.maddeler) < 3:
        raise RuntimeError(f"uygun kaynak metin yok: {konu['konu']} ({makale})")

    # İkinci tur: her ifade kaynakla birebir karşılaştırılır; abartılı/yanlış özetler düzeltilir ya da atılır
    dogru = _gemini(
        "Bir doğruluk denetçisisin. Sana bir kaynak metin ve ondan yazılmış kısa ifadeler veriliyor. Her ifadeyi "
        "kaynakla karşılaştır: kaynak ifadeyi tam olarak destekliyorsa aynen bırak; anlamı kaydırılmış, abartılmış "
        "veya eksik aktarılmışsa kaynağa sadık kalacak şekilde düzelt (aynı uzunluk sınırında); kaynakta yoksa boş "
        "bırak. Açıklama metninde kaynakta olmayan veya yanlış aktarılan bilgi varsa onu çıkararak düzelt.",
        f"Kaynak (Vikipedi: {makale}):\n{metin}\n\nİfadeler:\n" +
        "\n".join(f"{i}. {m}" for i, m in enumerate(ic.maddeler[:3], 1)) +
        f"\n\nAçıklama:\n{ic.aciklama}", _Dogrulama, 0.0)
    maddeler = [m.strip() for m in dogru.maddeler if m and m.strip()]
    if len(maddeler) < 3:
        raise RuntimeError(f"doğrulanan bilgi yetersiz: {konu['konu']}")
    return Icerik(baslik=ic.baslik.strip(), maddeler=maddeler[:3],
                  aciklama=(dogru.aciklama or ic.aciklama).strip(), hashtagler=ic.hashtagler)


# ---------------------------------------------------------------------------
# Görsel katmanlar
# ---------------------------------------------------------------------------
def _ust_katman(baslik: str, kutu_y1: int, kaynak: str, yer: str, cikti: Path) -> Path:
    img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, W * S, KUTU_Y0 * S], fill=(*ARKA_UST, 205))
    d.rectangle([0, kutu_y1 * S, W * S, H * S], fill=(*ARKA_UST, 215))
    sol, sag = 56, W - 56

    logo_h = 84
    if LOGO_YOLU.exists():
        logo = Image.open(LOGO_YOLU).convert("RGBA")
        logo = logo.resize((int(logo.width * logo_h * S / logo.height), logo_h * S), Image.LANCZOS)
        img.alpha_composite(logo, ((sol - 8) * S, reels.GUVENLI_UST * S))
    # Seri etiketi
    f_seri = font("black", 30)
    seri = "TRAKYA'YI KEŞFET"
    sw = f_seri.getlength(seri) / S + 44
    y_seri = reels.GUVENLI_UST + logo_h // 2 - 26
    d.rounded_rectangle([(sag - sw) * S, y_seri * S, sag * S, (y_seri + 52) * S], radius=26 * S, fill=MARKA_KIRMIZI)
    d.text(((sag - sw / 2) * S, (y_seri + 26) * S), seri, font=f_seri, fill="white", anchor="mm")

    # Başlık: beyaz kutu, solda kırmızı şerit
    alan_ust, alan_alt = reels.GUVENLI_UST + logo_h + 36, KUTU_Y0 - 30
    boyut = 62
    while True:
        f = font("black", boyut)
        satirlar = _wrap(tr_upper(baslik), f, sag - sol - 60)
        satir_h = int(boyut * 1.18)
        yuk = len(satirlar) * satir_h + 40
        if (yuk <= alan_alt - alan_ust and len(satirlar) <= 3) or boyut <= 40:
            break
        boyut -= 4
    yk = alan_alt - yuk
    d.rounded_rectangle([sol * S, yk * S, sag * S, (yk + yuk) * S], radius=12 * S, fill=(255, 255, 255, 245))
    d.rectangle([sol * S, yk * S, (sol + 14) * S, (yk + yuk) * S], fill=MARKA_KIRMIZI)
    for i, st in enumerate(satirlar[:3]):
        d.text(((sol + 36) * S, (yk + 20 + i * satir_h) * S), st, font=f, fill=(12, 16, 24))

    # Kutunun hemen altı: konum (sol), kaynak (sağ)
    y = kutu_y1 + 34
    card._pin(d, sol, y - 16, 32, MARKA_KIRMIZI)
    d.text(((sol + 40) * S, y * S), yer, font=font("semibold", 28), fill="white", anchor="lm")
    d.text((sag * S, y * S), f"Görüntü: {kaynak}" if kaynak else config.INSTAGRAM_KULLANICI,
           font=font("semibold", 24), fill=(190, 202, 216), anchor="rm")
    cikti.parent.mkdir(parents=True, exist_ok=True)
    img.resize((W, H), Image.LANCZOS).save(cikti, "PNG")
    return cikti


def _madde_katmani(madde: str, no: int, y: int, cikti: Path) -> tuple[Path, int]:
    """Tek bir numaralı madde (saydam PNG). (yol, kapladığı yükseklik) döndürür."""
    img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    sol, sag = 56, W - 56
    f = font("semibold", 32)
    satirlar = _wrap(madde, f, sag - sol - 74)[:2]
    yuk = len(satirlar) * 42
    d.ellipse([sol * S, y * S, (sol + 48) * S, (y + 48) * S], fill=MARKA_KIRMIZI)
    d.text(((sol + 24) * S, (y + 24) * S), str(no), font=font("black", 28), fill="white", anchor="mm")
    for i, st in enumerate(satirlar):
        d.text(((sol + 70) * S, (y + 4 + i * 42) * S), st, font=f, fill="white")
    img.resize((W, H), Image.LANCZOS).save(cikti, "PNG")
    return cikti, max(yuk, 50)


# ---------------------------------------------------------------------------
# Video
# ---------------------------------------------------------------------------
def uret(konu: dict, ic: Icerik, kok: Path) -> Path:
    kok.parent.mkdir(parents=True, exist_ok=True)
    ff = reels.ffmpeg()
    bw, bh = W, KUTU_H
    kutu_y1 = KUTU_Y0 + bh

    if konu.get("video"):
        ham = reels.kaynak_video_indir(konu["video"], kok.with_name(kok.name + "_ham.mp4"))
        if not ham:
            raise RuntimeError(f"tanıtım videosu indirilemedi: {konu['video']}")
        sure_v, _, _, _ = reels.video_bilgi(ham)
        bas = max(0.0, min(sure_v * 0.2, sure_v - SURE - 0.5))   # başlangıçtaki logo/jenerik kısmını atla
        giris = ["-ss", f"{bas:.2f}", "-stream_loop", "-1", "-i", str(ham)]
        taban = [
            "[0:v]split[a][b]",
            f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:2,eq=brightness=-0.15,setsar=1[bg]",
            f"[b]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},setsar=1[fg]",
            f"[bg][fg]overlay=0:{KUTU_Y0},fps={reels.FPS},trim=duration={SURE},setpts=PTS-STARTPTS[taban]",
        ]
    else:  # fotoğraflar: her biri yavaş yakınlaşan sahneler
        fotolar = [KOK / f for f in konu["fotolar"]]
        her = SURE / len(fotolar)
        giris, parcalar = [], []
        for i, f in enumerate(fotolar):
            giris += ["-i", str(f)]
            kare = int(her * reels.FPS) + 1
            parcalar.append(
                f"[{i}:v]scale={bw * 2}:{bh * 2}:force_original_aspect_ratio=increase,crop={bw * 2}:{bh * 2},"
                f"zoompan=z='min(zoom+0.0007,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={kare}:"
                f"s={bw}x{bh}:fps={reels.FPS},setsar=1[p{i}]")
        n = len(fotolar)
        taban = parcalar + [
            "".join(f"[p{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,trim=duration={SURE},setpts=PTS-STARTPTS[fg0]",
            f"[fg0]split[fa][fb]",
            f"[fa]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:2,eq=brightness=-0.15,setsar=1[bg]",
            f"[bg][fb]overlay=0:{KUTU_Y0}[taban]",
        ]

    # Katmanlar
    ust = _ust_katman(ic.baslik, kutu_y1, konu.get("kaynak", ""), konu["yer"], kok.with_name(kok.name + "_ust.png"))
    maddeler, y = [], kutu_y1 + 80
    for i, m in enumerate(ic.maddeler[:3], 1):
        yol, yuk = _madde_katmani(m, i, y, kok.with_name(kok.name + f"_m{i}.png"))
        maddeler.append(yol)
        y += yuk + 20
    if y > H - reels.GUVENLI_ALT + 4:
        raise RuntimeError("maddeler güvenli alana sığmadı")

    n0 = giris.count("-i")
    girisler = giris + ["-loop", "1", "-t", str(SURE), "-i", str(ust)]
    for m in maddeler:
        girisler += ["-loop", "1", "-t", str(SURE), "-i", str(m)]
    ses = muzik.uret(kok.with_name(kok.name + "_muzik.wav"), sure=SURE, tohum=reels._secim(konu["id"], 10_000))
    girisler += ["-i", str(ses)]

    filtre = taban + [f"[taban][{n0}:v]overlay=0:0[k0]"]
    onceki = "k0"
    for i, t in enumerate(MADDE_ZAMAN[:len(maddeler)]):
        filtre.append(f"[{n0 + 1 + i}:v]format=rgba,fade=in:st={t}:d=0.6:alpha=1[mm{i}]")
        filtre.append(f"[{onceki}][mm{i}]overlay=0:0[k{i + 1}]")
        onceki = f"k{i + 1}"
    filtre.append(f"[{onceki}]format=yuv420p[v]")
    filtre.append(f"[{n0 + 1 + len(maddeler)}:a]afade=in:d=0.5,afade=out:st={SURE - 1.5}:d=1.5[s]")
    cikti = kok.with_suffix(".mp4")
    reels._calistir([ff, "-y", "-loglevel", "error", *girisler, "-filter_complex", ";".join(filtre),
                     "-map", "[v]", "-map", "[s]", "-t", str(SURE), "-r", str(reels.FPS),
                     "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-profile:v", "high",
                     "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
                     "-movflags", "+faststart", str(cikti)])
    return cikti


def caption(konu: dict, ic: Icerik) -> str:
    from instagram import caption_olustur
    metin = f"📍 {ic.baslik}\n\n{ic.aciklama.strip()}"
    if konu.get("kaynak"):
        metin += f"\n\n📹 Görüntü: {konu['kaynak']}"
    return caption_olustur(metin, ic.hashtagler + ["#trakyayıkeşfet", "#" + konu["il"].lower()])
