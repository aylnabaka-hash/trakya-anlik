"""Trakya Anlık haber kartı üreticisi (Instagram 4:5, 1080x1350)."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import config

W, H = 1080, 1350
S = 2  # 2 kat büyük çizip küçültüyoruz -> pürüzsüz kenarlar

MARKA_KIRMIZI = (227, 30, 36)
ARKA_UST = (9, 20, 38)
ARKA_ALT = (18, 38, 70)
GRI = (159, 179, 200)

KATEGORI_RENK = {
    "asayiş": ((229, 57, 53), (255, 255, 255)),
    "kaza": ((251, 140, 0), (255, 255, 255)),
    "belediye": ((30, 136, 229), (255, 255, 255)),
    "eğitim": ((67, 160, 71), (255, 255, 255)),
    "sağlık": ((0, 172, 193), (255, 255, 255)),
    "ekonomi": ((244, 180, 0), (20, 20, 20)),
    "kültür-sanat": ((142, 36, 170), (255, 255, 255)),
    "spor": ((0, 137, 123), (255, 255, 255)),
    "hava-afet": ((92, 107, 192), (255, 255, 255)),
    "ulaşım": ((84, 110, 122), (255, 255, 255)),
    "duyuru": ((216, 27, 96), (255, 255, 255)),
    "diğer": ((96, 125, 139), (255, 255, 255)),
}

AYLAR = ["OCAK", "ŞUBAT", "MART", "NİSAN", "MAYIS", "HAZİRAN", "TEMMUZ",
         "AĞUSTOS", "EYLÜL", "EKİM", "KASIM", "ARALIK"]

LOGO_YOLU = Path(__file__).parent / "assets" / "logo_koyu.png"  # logo_hazirla.py üretir
_FONT_DIR = Path(__file__).parent / "fonts"
_FONTLAR = {
    # ağırlık: aday dosyalar (önce proje içi fonts/, sonra Windows, sonra Linux)
    "black": ["Black.ttf", "C:/Windows/Fonts/seguibl.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "bold": ["Bold.ttf", "C:/Windows/Fonts/segoeuib.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "semibold": ["SemiBold.ttf", "C:/Windows/Fonts/seguisb.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
}


def font(agirlik: str, boyut: int) -> ImageFont.FreeTypeFont:
    for aday in _FONTLAR[agirlik]:
        p = Path(aday) if Path(aday).is_absolute() else _FONT_DIR / aday
        if p.exists():
            return ImageFont.truetype(str(p), boyut * S)
    raise FileNotFoundError(f"'{agirlik}' için font bulunamadı; fonts/ klasörüne {_FONTLAR[agirlik][0]} koyun.")


def tr_upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


def _wrap(metin: str, f: ImageFont.FreeTypeFont, genislik: int) -> list[str]:
    satirlar, satir = [], ""
    for kelime in metin.split():
        deneme = f"{satir} {kelime}".strip()
        if f.getlength(deneme) <= genislik * S:
            satir = deneme
        else:
            if satir:
                satirlar.append(satir)
            satir = kelime
    if satir:
        satirlar.append(satir)
    return satirlar


def _gradient() -> Image.Image:
    img = Image.new("RGB", (W * S, H * S))
    d = ImageDraw.Draw(img)
    for y in range(H * S):
        t = y / (H * S)
        renk = tuple(int(a + (b - a) * t) for a, b in zip(ARKA_UST, ARKA_ALT))
        d.line([(0, y), (W * S, y)], fill=renk)
    return img


def _glow(img: Image.Image, renk, merkez, yaricap, guc) -> None:
    katman = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(katman)
    x, y, r = merkez[0] * S, merkez[1] * S, yaricap * S
    d.ellipse([x - r, y - r, x + r, y + r], fill=(*renk, guc))
    katman = katman.filter(ImageFilter.GaussianBlur(yaricap * S // 2))
    img.paste(katman, (0, 0), katman)


def _cizgiler(img: Image.Image) -> None:
    katman = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(katman)
    for x in range(-H * S, W * S, 46 * S):
        d.line([(x, H * S), (x + H * S, 0)], fill=(255, 255, 255, 9), width=2 * S)
    img.paste(katman, (0, 0), katman)


def _pin(d: ImageDraw.ImageDraw, x: int, y: int, boy: int, renk) -> None:
    """Konum işareti: (x, y) sol üst, boy = yükseklik (1x birimde)."""
    r = boy * 0.36
    cx, cy = (x + r) * S, (y + r) * S
    d.ellipse([cx - r * S, cy - r * S, cx + r * S, cy + r * S], fill=renk)
    d.polygon([(cx - r * 0.82 * S, cy + r * 0.45 * S), (cx + r * 0.82 * S, cy + r * 0.45 * S),
               (cx, (y + boy) * S)], fill=renk)
    ic = r * 0.42
    d.ellipse([cx - ic * S, cy - ic * S, cx + ic * S, cy + ic * S], fill=ARKA_UST)


def kart_uret(baslik: str, kategori: str, konum: str, il: str, cikti: Path,
              tarih: datetime | None = None, alt_yazi: str = "Haberin detayı açıklamada") -> Path:
    tarih = tarih or datetime.now()
    vurgu, vurgu_yazi = KATEGORI_RENK.get(kategori, KATEGORI_RENK["diğer"])

    img = _gradient()
    _cizgiler(img)
    _glow(img, vurgu, (W - 80, 260), 330, 110)
    _glow(img, MARKA_KIRMIZI, (80, H - 120), 260, 60)
    img = img.convert("RGBA")

    # Arka planda dev, soluk il adı
    if il:
        yazi = tr_upper(il)
        boy = 230
        while font("black", boy).getlength(yazi) > (W - 60) * S and boy > 100:
            boy -= 10
        f_il = font("black", boy)
        katman = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(katman).text((W * S // 2, 330 * S), yazi, font=f_il, anchor="mm",
                                    fill=(255, 255, 255, 14))
        img = Image.alpha_composite(img, katman)

    d = ImageDraw.Draw(img)

    # --- Üst bar: logo + tarih
    logo_h = 128
    if LOGO_YOLU.exists():
        logo = Image.open(LOGO_YOLU).convert("RGBA")
        logo = logo.resize((int(logo.width * logo_h * S / logo.height), logo_h * S), Image.LANCZOS)
        img.alpha_composite(logo, (56 * S, 40 * S))
    else:  # logo dosyası yoksa yazıyla
        d.text((64 * S, 104 * S), config.SAYFA_ADI.upper(), font=font("black", 50), fill="white", anchor="lm")

    f_tarih = font("semibold", 28)
    d.text(((W - 64) * S, 104 * S), f"{tarih.day} {AYLAR[tarih.month - 1]} {tarih.year}",
           font=f_tarih, fill=GRI, anchor="rm")
    d.line([(64 * S, 196 * S), ((W - 64) * S, 196 * S)], fill=(58, 74, 98), width=2 * S)

    # --- Başlık: sığana kadar küçült
    baslik_tr = tr_upper(baslik.strip())
    for boyut in range(96, 54, -4):
        f_b = font("black", boyut)
        satirlar = _wrap(baslik_tr, f_b, W - 64 - 110)
        if len(satirlar) <= 5:
            break
    satir_h = int(boyut * 1.13)
    baslik_h = satir_h * len(satirlar)

    f_kat = font("bold", 28)
    f_konum = font("semibold", 34)
    chip_h, bosluk1, konum_h, bosluk2 = 56, 34, 44, 40
    blok_h = chip_h + bosluk1 + baslik_h + bosluk2 + (konum_h if konum else 0)

    ust, alt = 220, H - 170
    y0 = ust + (alt - ust - blok_h) // 2 + 40  # biraz aşağıda dursun

    # Kategori etiketi
    kat_yazi = tr_upper(kategori.replace("-", " & "))
    chip_w = f_kat.getlength(kat_yazi) / S + 48
    d.rounded_rectangle([64 * S, y0 * S, (64 + chip_w) * S, (y0 + chip_h) * S], radius=10 * S, fill=vurgu)
    d.text(((64 + 24) * S, (y0 + chip_h / 2) * S), kat_yazi, font=f_kat, fill=vurgu_yazi, anchor="lm")

    # Başlık + soldaki vurgu çubuğu
    yb = y0 + chip_h + bosluk1
    d.rounded_rectangle([64 * S, (yb + 6) * S, 74 * S, (yb + baslik_h - 10) * S], radius=5 * S, fill=vurgu)
    for i, satir in enumerate(satirlar):
        d.text((100 * S, (yb + i * satir_h) * S), satir, font=f_b, fill="white")

    # Konum
    if konum:
        yk = yb + baslik_h + bosluk2
        _pin(d, 100, yk + 2, 40, vurgu)
        d.text((150 * S, (yk + konum_h / 2) * S), konum, font=f_konum, fill=(230, 236, 243), anchor="lm")

    # --- Alt bant
    d.rectangle([0, (H - 120) * S, W * S, H * S], fill=(5, 12, 24))
    d.rectangle([0, (H - 8) * S, W * S, H * S], fill=MARKA_KIRMIZI)
    f_alt = font("semibold", 30)
    d.text((64 * S, (H - 64) * S), alt_yazi, font=f_alt, fill=GRI, anchor="lm")
    ok_x = 64 + f_alt.getlength(alt_yazi) / S + 18
    if alt_yazi.startswith("Kaydır"):
        _sag_ok(d, ok_x, H - 64)
    else:
        d.polygon([(ok_x * S, (H - 74) * S), ((ok_x + 22) * S, (H - 74) * S), ((ok_x + 11) * S, (H - 54) * S)],
                  fill=MARKA_KIRMIZI)
    d.text(((W - 64) * S, (H - 64) * S), config.INSTAGRAM_KULLANICI, font=font("bold", 30),
           fill="white", anchor="rm")

    return _kaydet(img, cikti)


def _kaydet(img: Image.Image, cikti: Path, saydam: bool = False) -> Path:
    """saydam=True: video üstüne konacak katman, saydamlığı korunarak PNG kaydedilir."""
    cikti.parent.mkdir(parents=True, exist_ok=True)
    if saydam:
        img.resize((W, H), Image.LANCZOS).save(cikti.with_suffix(".png"), "PNG")
        return cikti.with_suffix(".png")
    img.convert("RGB").resize((W, H), Image.LANCZOS).save(cikti, "JPEG", quality=92)
    return cikti


def _sag_ok(d: ImageDraw.ImageDraw, x: float, y: float) -> None:
    """(x, y-ortası) noktasından başlayan sağa bakan kırmızı ok."""
    d.polygon([(x * S, (y - 11) * S), ((x + 20) * S, y * S), (x * S, (y + 11) * S)], fill=MARKA_KIRMIZI)


# ---------------------------------------------------------------------------
# Karusel metin sayfaları
# ---------------------------------------------------------------------------
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\u2B00-\u2BFF]+")
_CUMLE = re.compile(r"(?<=[.!?…])\s+(?=[A-ZÇĞİÖŞÜ0-9\"“'‘(])")


def _metni_hazirla(aciklama: str) -> tuple[list[str], str]:
    """Açıklamadan emojileri ve 'Kaynak:' satırını ayıklar; uzun paragrafları cümle gruplarına böler."""
    metin = _EMOJI.sub("", aciklama)
    kaynak = ""
    m = re.search(r"^(.*)\bKaynak\s*:\s*([^\n]+?)\s*$", metin, re.S)  # en sondaki kaynak satırı
    if m:
        kaynak = " ".join(m.group(2).split())
        metin = m.group(1)
    paragraflar = []
    for par in metin.split("\n"):
        par = " ".join(par.split())
        if not par:
            continue
        if len(par) <= 280:
            paragraflar.append(par)
            continue
        grup = ""
        for cumle in _CUMLE.split(par):
            if grup and len(grup) + len(cumle) > 240:
                paragraflar.append(grup)
                grup = cumle
            else:
                grup = f"{grup} {cumle}".strip()
        if grup:
            paragraflar.append(grup)
    return paragraflar, kaynak


def _arka_plan(vurgu) -> Image.Image:
    img = _gradient()
    _cizgiler(img)
    _glow(img, vurgu, (W - 60, 120), 260, 70)
    _glow(img, MARKA_KIRMIZI, (60, H - 120), 220, 45)
    return img.convert("RGBA")


def _foto_arka_plan(foto: Path) -> Image.Image:
    """Fotoğrafı bulanıklaştırıp koyu lacivertle örter: metin sayfalarında kapakla bütünlük için."""
    ph = _kapla(Image.open(foto).convert("RGB"), W * S // 4, H * S // 4)
    ph = ph.filter(ImageFilter.GaussianBlur(14)).resize((W * S, H * S), Image.LANCZOS).convert("RGBA")
    return Image.alpha_composite(ph, Image.new("RGBA", ph.size, (*ARKA_UST, 215)))


def metin_sayfalari(baslik: str, aciklama: str, kategori: str, cikti_kok: Path,
                    max_sayfa: int | None = None, arka_foto: Path | None = None,
                    saydam: bool = False) -> list[Path]:
    """Haber metnini 1080x1350 sayfalara dizer. Dosyalar: <cikti_kok>_2.jpg, _3.jpg ...
    Metin yoksa boş liste döner."""
    max_sayfa = max_sayfa or config.KARUSEL_MAX_METIN_SAYFA
    paragraflar, kaynak = _metni_hazirla(aciklama)
    if not paragraflar:
        return []
    vurgu, _ = KATEGORI_RENK.get(kategori, KATEGORI_RENK["diğer"])

    f_metin = font("semibold", 42)
    satir_h, par_bosluk = 62, 30
    f_ust = font("bold", 32)
    sol, sag = 104, W - 72
    ust_y, alt_y = 230, H - 178

    # Satır listesi: (metin, paragrafın ilk satırı mı)
    satirlar: list[tuple[str, bool]] = []
    for par in paragraflar:
        for i, s in enumerate(_wrap(par, f_metin, sag - sol)):
            satirlar.append((s, i == 0))

    # İlk sayfanın üstünde başlık tekrarı (en fazla 2 satır)
    baslik_satir = _wrap(baslik.strip(), f_ust, sag - 64)[:2]
    baslik_h = len(baslik_satir) * 44 + 34 if baslik_satir else 0
    kaynak_h = 70 if kaynak else 0

    def yukseklik(parca: list[tuple[str, bool]]) -> int:
        return sum(satir_h + (par_bosluk if ilk and j else 0) for j, (_, ilk) in enumerate(parca))

    # Satırları sayfalara dağıt. Paragraf mümkünse bölünmez: kalan yere sığmıyor ama boş sayfaya
    # sığıyorsa yeni sayfaya geçer; boş sayfaya da sığmıyorsa satır satır bölünür.
    paragraf_satirlari: list[list[tuple[str, bool]]] = []
    for satir in satirlar:
        if satir[1]:
            paragraf_satirlari.append([])
        paragraf_satirlari[-1].append(satir)
    sayfalar: list[list[tuple[str, bool]]] = [[]]

    def alan_(i: int) -> int:
        return alt_y - ust_y - (baslik_h if i == 0 else 0)

    for par in paragraf_satirlari:
        mevcut = sayfalar[-1]
        if yukseklik(mevcut + par) <= alan_(len(sayfalar) - 1):
            mevcut.extend(par)
            continue
        if mevcut and yukseklik(par) <= alan_(len(sayfalar)):
            sayfalar.append(list(par))
            continue
        for satir in par:
            if yukseklik(sayfalar[-1] + [satir]) > alan_(len(sayfalar) - 1) and sayfalar[-1]:
                sayfalar.append([])
            sayfalar[-1].append(satir)
    # Son sayfada kaynak satırına yer yoksa yeni sayfa aç
    son_alan = alt_y - ust_y - (baslik_h if len(sayfalar) == 1 else 0)
    if kaynak and yukseklik(sayfalar[-1]) + kaynak_h > son_alan:
        sayfalar.append([])
    kesildi = len(sayfalar) > max_sayfa
    if kesildi:
        sayfalar = sayfalar[:max_sayfa]
        son = sayfalar[-1]
        alan = alt_y - ust_y - (baslik_h if len(sayfalar) == 1 else 0) - kaynak_h
        devam = ("Devamı açıklamada…", True)
        while son and yukseklik(son + [devam]) > alan:
            son.pop()
        son.append(devam)
    toplam = len(sayfalar) + 1  # +1: başlık kartı

    yollar = []
    for no, parca in enumerate(sayfalar, start=2):
        if saydam:  # video üstü: yarı saydam lacivert zemin
            img = Image.new("RGBA", (W * S, H * S), (*ARKA_UST, 200))
        else:
            img = _foto_arka_plan(arka_foto) if arka_foto else _arka_plan(vurgu)
        d = ImageDraw.Draw(img)

        # Üst bar: küçük logo + sayfa numarası
        if LOGO_YOLU.exists():
            logo = Image.open(LOGO_YOLU).convert("RGBA")
            lh = 96
            logo = logo.resize((int(logo.width * lh * S / logo.height), lh * S), Image.LANCZOS)
            img.alpha_composite(logo, (52 * S, 46 * S))
        else:
            d.text((64 * S, 94 * S), config.SAYFA_ADI.upper(), font=font("black", 40), fill="white", anchor="lm")
        d.text(((W - 64) * S, 94 * S), f"{no} / {toplam}", font=font("bold", 30), fill=GRI, anchor="rm")
        d.line([(64 * S, 176 * S), ((W - 64) * S, 176 * S)], fill=(58, 74, 98), width=2 * S)

        y = ust_y
        if no == 2 and baslik_satir:
            for s in baslik_satir:
                d.text((64 * S, y * S), s, font=f_ust, fill=vurgu)
                y += 44
            y += 34

        # Metin + soldaki ince vurgu çubuğu
        blok_bas = y
        for j, (s, ilk) in enumerate(parca):
            if ilk and j:
                y += par_bosluk
            renk = GRI if s == "Devamı açıklamada…" else (236, 241, 247)
            d.text((sol * S, y * S), s, font=f_metin, fill=renk)
            y += satir_h
        if parca:
            d.rounded_rectangle([64 * S, (blok_bas + 8) * S, 72 * S, (y - 14) * S], radius=4 * S, fill=vurgu)

        son_sayfa = no == toplam
        if son_sayfa and kaynak:
            d.text((64 * S, (y + 30) * S), f"Kaynak: {kaynak}", font=font("semibold", 28), fill=GRI)

        # Alt bant
        d.rectangle([0, (H - 120) * S, W * S, H * S], fill=(5, 12, 24))
        d.rectangle([0, (H - 8) * S, W * S, H * S], fill=MARKA_KIRMIZI)
        f_alt = font("semibold", 30)
        alt = "Kaydır" if not son_sayfa else "Trakya'dan anlık haberler için takip et"
        d.text((64 * S, (H - 64) * S), alt, font=f_alt, fill=GRI, anchor="lm")
        if not son_sayfa:
            _sag_ok(d, 64 + f_alt.getlength(alt) / S + 16, H - 64)
        d.text(((W - 64) * S, (H - 64) * S), config.INSTAGRAM_KULLANICI, font=font("bold", 30),
               fill="white", anchor="rm")

        yollar.append(_kaydet(img, cikti_kok.with_name(f"{cikti_kok.name}_{no}.jpg"), saydam=saydam))
    return yollar


# ---------------------------------------------------------------------------
# Fotoğraflı kapak kartı (telifsiz "temsili görsel" ile)
# ---------------------------------------------------------------------------
def _kapla(foto: Image.Image, w: int, h: int, odak_y: float = 0.4) -> Image.Image:
    """Fotoğrafı w x h alanı tamamen kaplayacak şekilde ölçekleyip kırpar."""
    oran = max(w / foto.width, h / foto.height)
    yeni = foto.resize((int(foto.width * oran) + 1, int(foto.height * oran) + 1), Image.LANCZOS)
    x = (yeni.width - w) // 2
    y = int((yeni.height - h) * odak_y)
    return yeni.crop((x, y, x + w, y + h))


def _dikey_gecis(w: int, h: int, duraklar: list[tuple[float, int]], renk) -> Image.Image:
    """Yukarıdan aşağı saydamlık geçişi; duraklar = [(konum 0-1, alfa 0-255), ...]."""
    katman = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(katman)
    for y in range(h):
        t = y / h
        for (t0, a0), (t1, a1) in zip(duraklar, duraklar[1:]):
            if t0 <= t <= t1:
                a = a0 + (a1 - a0) * ((t - t0) / (t1 - t0) if t1 > t0 else 0)
                d.line([(0, y), (w, y)], fill=(*renk, int(a)))
                break
    return katman


def fotolu_kart_uret(baslik: str, kategori: str, konum: str, il: str, foto: Path | None, cikti: Path,
                     tarih: datetime | None = None, alt_yazi: str = "Haberin detayı açıklamada",
                     temsili: bool = True, kredi: str = "", guvenli_alt: int = 0) -> Path:
    """Tam ekran fotoğraf + alttan koyu geçiş + soldaki dikey marka şeridi + büyük başlık.
    foto=None: fotoğrafsız, saydam PNG katman üretir (Reels'te stok videonun üstüne konur).
    guvenli_alt: altta boş bırakılacak pay (Reels'te Instagram'ın yazı/düğme alanı için)."""
    from PIL import ImageEnhance

    tarih = tarih or datetime.now()
    vurgu, vurgu_yazi = KATEGORI_RENK.get(kategori, KATEGORI_RENK["diğer"])

    if foto:
        ph = Image.open(foto).convert("RGB")
        ph = _kapla(ph, W * S, H * S)
        ph = ImageEnhance.Brightness(ph).enhance(0.9)
        img = ph.convert("RGBA")
    else:
        img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    # Üstte hafif, altta güçlü koyulaştırma (yazılar okunsun)
    img = Image.alpha_composite(img, _dikey_gecis(W * S, H * S, [(0, 150), (0.16, 40), (0.34, 0),
                                                                  (0.5, 120), (0.66, 225), (1, 248)], ARKA_UST))
    d = ImageDraw.Draw(img, "RGBA")

    # --- Üst: logo + tarih
    logo_h = 112
    if LOGO_YOLU.exists():
        logo = Image.open(LOGO_YOLU).convert("RGBA")
        logo = logo.resize((int(logo.width * logo_h * S / logo.height), logo_h * S), Image.LANCZOS)
        img.alpha_composite(logo, (40 * S, 34 * S))
    f_tarih = font("bold", 26)
    tarih_yazi = f"{tarih.day} {AYLAR[tarih.month - 1]} {tarih.year}"
    tw = f_tarih.getlength(tarih_yazi) / S
    d.rounded_rectangle([(W - 64 - tw - 40) * S, 68 * S, (W - 64) * S, 120 * S], radius=26 * S,
                        fill=(9, 20, 38, 190))
    d.text(((W - 64 - 20) * S, 94 * S), tarih_yazi, font=f_tarih, fill="white", anchor="rm")
    if temsili:
        d.text(((W - 64) * S, 140 * S), "TEMSİLİ GÖRSEL" + (f" · {kredi.upper()}" if kredi else ""),
               font=font("semibold", 18),
               fill=(255, 255, 255, 170), anchor="rt")
    elif kredi:  # haberin kendi fotoğrafı: kaynağı yaz (ör. "Fotoğraf: corluhaber.com.tr")
        d.text(((W - 64) * S, 140 * S), kredi, font=font("semibold", 20),
               fill=(255, 255, 255, 200), anchor="rt")

    # --- Başlık bloğu (alttan yukarı yerleşir)
    x0 = 136
    baslik_tr = tr_upper(baslik.strip())
    for boyut in range(88, 50, -4):
        f_b = font("black", boyut)
        satirlar = _wrap(baslik_tr, f_b, W - x0 - 64)
        if len(satirlar) <= 4:
            break
    satir_h = int(boyut * 1.12)
    baslik_h = satir_h * len(satirlar)
    f_kat, f_konum = font("bold", 26), font("semibold", 32)
    chip_h, bosluk1, bosluk2, konum_h = 52, 28, 30, 42
    alt_sinir = H - 130 - guvenli_alt
    yk = alt_sinir - (konum_h if konum else 0)
    yb = yk - bosluk2 - baslik_h
    yc = yb - bosluk1 - chip_h

    kat_yazi = tr_upper(kategori.replace("-", " & "))
    chip_w = f_kat.getlength(kat_yazi) / S + 44
    d.rounded_rectangle([x0 * S, yc * S, (x0 + chip_w) * S, (yc + chip_h) * S], radius=10 * S, fill=vurgu)
    d.text(((x0 + 22) * S, (yc + chip_h / 2) * S), kat_yazi, font=f_kat, fill=vurgu_yazi, anchor="lm")
    for i, satir in enumerate(satirlar):
        d.text((x0 * S, (yb + i * satir_h) * S), satir, font=f_b, fill="white")
    if konum:
        _pin(d, x0, yk + 2, 38, vurgu)
        d.text(((x0 + 48) * S, (yk + konum_h / 2) * S), konum, font=f_konum, fill=(230, 236, 243), anchor="lm")

    # --- Soldaki beyaz dikey marka şeridi (dönük yazı)
    serit_x0, serit_x1, serit_y0, serit_y1 = 48, 100, 190, alt_sinir
    d.rounded_rectangle([serit_x0 * S, serit_y0 * S, serit_x1 * S, serit_y1 * S],
                        radius=26 * S, fill=(255, 255, 255, 240))
    serit_h = serit_y1 - serit_y0
    yazi = "TRAKYA ANLIK" + (f"  •  {tr_upper(il)}" if il else "")
    f_s = font("black", 24)
    yazi_kat = Image.new("RGBA", (serit_h * S, (serit_x1 - serit_x0) * S), (0, 0, 0, 0))
    dy = ImageDraw.Draw(yazi_kat)
    dy.text((serit_h * S // 2, (serit_x1 - serit_x0) * S // 2), yazi, font=f_s, fill=ARKA_UST, anchor="mm")
    yazi_kat = yazi_kat.rotate(90, expand=True)
    img.alpha_composite(yazi_kat, (serit_x0 * S, serit_y0 * S))
    d = ImageDraw.Draw(img, "RGBA")
    # Şeridin üstünde kırmızı nokta
    d.ellipse([(74 - 9) * S, (serit_y0 + 30 - 9) * S, (74 + 9) * S, (serit_y0 + 30 + 9) * S], fill=MARKA_KIRMIZI)

    # --- Alt satır
    d.rectangle([0, (H - 8) * S, W * S, H * S], fill=MARKA_KIRMIZI)
    f_alt = font("semibold", 28)
    ya = H - 62 - guvenli_alt
    if alt_yazi:
        d.text((x0 * S, ya * S), alt_yazi, font=f_alt, fill=(205, 216, 228), anchor="lm")
        ok_x = x0 + f_alt.getlength(alt_yazi) / S + 16
        if alt_yazi.startswith("Kaydır"):
            _sag_ok(d, ok_x, ya)
        else:
            d.polygon([(ok_x * S, (ya - 10) * S), ((ok_x + 22) * S, (ya - 10) * S), ((ok_x + 11) * S, (ya + 10) * S)],
                      fill=MARKA_KIRMIZI)
    d.text(((W - 64) * S, ya * S), config.INSTAGRAM_KULLANICI, font=font("bold", 28),
           fill="white", anchor="rm")
    return _kaydet(img, cikti, saydam=foto is None)


if __name__ == "__main__":
    ornekler = [
        ("Uzunköprü'de film gibi kovalamaca: 12 kaçak göçmen yakalandı", "asayiş", "Uzunköprü, Edirne", "Edirne"),
        ("Lüleburgaz Belediyesi'nden 586 aileye bebek desteği", "belediye", "Lüleburgaz, Kırklareli", "Kırklareli"),
        ("Kızılpınar'da korkutan bina yangını", "hava-afet", "Çerkezköy, Tekirdağ", "Tekirdağ"),
        ("Motosikletin çarptığı banka personeli yaralandı", "kaza", "Tekirdağ", "Tekirdağ"),
    ]
    klasor = Path(__file__).parent / "onizleme" / "kartlar"
    for i, (b, k, kn, il) in enumerate(ornekler, 1):
        print(kart_uret(b, k, kn, il, klasor / f"ornek_{i}.jpg"))
