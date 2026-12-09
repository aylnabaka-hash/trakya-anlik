"""Trakya Anlık haber kartı üreticisi (Instagram 4:5, 1080x1350)."""
from __future__ import annotations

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
              tarih: datetime | None = None) -> Path:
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
    d.text((64 * S, (H - 64) * S), "Haberin detayı açıklamada", font=f_alt, fill=GRI, anchor="lm")
    ok_x = 64 + f_alt.getlength("Haberin detayı açıklamada") / S + 18
    d.polygon([(ok_x * S, (H - 74) * S), ((ok_x + 22) * S, (H - 74) * S), ((ok_x + 11) * S, (H - 54) * S)],
              fill=MARKA_KIRMIZI)
    d.text(((W - 64) * S, (H - 64) * S), config.INSTAGRAM_KULLANICI, font=font("bold", 30),
           fill="white", anchor="rm")

    out = img.convert("RGB").resize((W, H), Image.LANCZOS)
    cikti.parent.mkdir(parents=True, exist_ok=True)
    out.save(cikti, "JPEG", quality=92)
    return cikti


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
