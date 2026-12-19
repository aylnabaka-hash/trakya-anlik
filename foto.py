"""Kapak kartı için telifsiz "temsili görsel" bulur.

Sıra:
  1. Pixabay (ücretsiz, telifsiz stok fotoğraf; PIXABAY_API_KEY gerekir) - Gemini'nin verdiği İngilizce arama ifadesiyle.
     Pixabay lisansı ticari kullanıma izin verir, atıf istemez; biz yine de kartta "Pixabay" yazıyoruz.
  2. assets/sehir/ altındaki CC0 şehir fotoğrafları (haberin geçtiği ile göre).
  3. Hiçbiri yoksa None: eski düz kart kullanılır.

Haber sitelerinin fotoğrafları KULLANILMAZ (telif).
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import requests

SEHIR_DIR = Path(__file__).parent / "assets" / "sehir"
_IL_DOSYA = {"edirne": "edirne", "kırklareli": "kirklareli", "kirklareli": "kirklareli",
             "tekirdağ": "tekirdag", "tekirdag": "tekirdag"}


def _secim(anahtar: str, adet: int) -> int:
    """Aynı haber hep aynı fotoğrafı, farklı haberler farklı fotoğrafları alsın."""
    return int(hashlib.md5(anahtar.encode()).hexdigest(), 16) % max(adet, 1)


def pixabay(sorgu: str, anahtar: str, hedef: Path) -> Path | None:
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key or not sorgu.strip():
        return None
    r = requests.get("https://pixabay.com/api/",
                     params={"key": key, "q": sorgu[:100], "image_type": "photo", "orientation": "vertical",
                             "safesearch": "true", "min_width": 1000, "per_page": 10, "order": "popular"},
                     timeout=20)
    if r.status_code != 200:
        print(f"    ! Pixabay hatası {r.status_code}")
        return None
    fotolar = [f for f in r.json().get("hits", []) if f.get("largeImageURL")]
    if not fotolar:
        return None
    f = fotolar[_secim(anahtar, min(len(fotolar), 5))]
    resim = requests.get(f["largeImageURL"], timeout=30)
    if resim.status_code != 200 or not resim.headers.get("content-type", "").startswith("image/"):
        return None
    hedef.parent.mkdir(parents=True, exist_ok=True)
    hedef.write_bytes(resim.content)
    return hedef


def sehir(il: str, anahtar: str) -> Path | None:
    on_ek = _IL_DOSYA.get((il or "").strip().lower())
    if not on_ek:
        return None
    adaylar = sorted(SEHIR_DIR.glob(f"{on_ek}_*.jpg"))
    return adaylar[_secim(anahtar, len(adaylar))] if adaylar else None


def bul(sorgu: str, il: str, anahtar: str, hedef: Path) -> tuple[Path | None, str]:
    """(fotoğraf yolu, kaynak adı) döndürür; bulunamazsa (None, "")."""
    try:
        p = pixabay(sorgu, anahtar, hedef)
        if p:
            return p, "pixabay"
    except (requests.RequestException, ValueError) as e:
        print(f"    ! Pixabay'e ulaşılamadı: {e}")
    p = sehir(il, anahtar)
    return (p, "sehir") if p else (None, "")


# ---------------------------------------------------------------------------
# Haberin kendi fotoğrafı (sadece izin veren yerel siteler: config.IZINLI_SITELER)
# ---------------------------------------------------------------------------
def logo_kontrol(resimler: list[bytes], kaynak: str, tur: str = "fotoğraf") -> tuple[bool, str]:
    """(kullanılabilir mi, gerekçe). Ajans/TV/başka sayfa logosu, hassas görüntü veya haber fotoğrafı
    olmayan grafik varsa kullanılmaz. Kontrol yapılamazsa da kullanılmaz."""
    if not resimler or not os.environ.get("GEMINI_API_KEY"):
        return False, "kontrol yapılamadı"
    try:
        from google.genai import types
        from pydantic import BaseModel, Field

        from rewriter import _gemini

        class Kontrol(BaseModel):
            baska_logo_var: bool = Field(description="Haber ajansı, TV kanalı, başka bir haber sitesi, resmi kurum "
                                                     "veya sosyal medya sayfasına ait logo/filigran var mı")
            hangisi: str = Field(description="Varsa logonun sahibi (ör. İHA, DHA, AA, Show TV, @sayfa); yoksa boş")
            uygunsuz: bool = Field(description="Kan, ceset, açıkça seçilen yaralı ya da şiddet anı var mı")
            haber_fotografi_degil: bool = Field(description="Görselin ana konusu bir logo, amblem, arma, rozet, "
                                                            "afiş, yazılı grafik, ikon, harita, şablon/varsayılan "
                                                            "görsel veya ekran görüntüsü mü (yani olay yerinde çekilmiş "
                                                            "gerçek bir fotoğraf değil mi)")

        icerik: list = [f"Bu {tur} {kaynak} sitesindeki bir haberden. {kaynak} sitesinin kendi logosu sorun değil; "
                        "başka kurumların logosunu/filigranını ara."]
        for r in resimler:
            icerik.append(types.Part.from_bytes(data=r, mime_type="image/jpeg"))
        sistem = ("Görselin köşelerindeki logo ve filigranları dikkatle incele. İHA, DHA, AA, ANKA, "
                  "TV kanalı logoları, 'foto:' yazıları, başka haber siteleri ya da @kullanıcı filigranları "
                  "'başka logo' sayılır. Görselin büyük kısmını bir kurum amblemi/arması (ör. polis, jandarma, "
                  "belediye logosu) kaplıyorsa bu bir haber fotoğrafı değildir.")
        r = _gemini(sistem, icerik, Kontrol, 0.0)
        if r.baska_logo_var:
            return False, f"başka kurum logosu var ({r.hangisi or 'belirsiz'})"
        if r.uygunsuz:
            return False, "hassas/uygunsuz görüntü"
        if r.haber_fotografi_degil:
            return False, "gerçek haber fotoğrafı değil"
        return True, "logo yok"
    except Exception as e:
        return False, f"kontrol yapılamadı: {e}"


def haber_fotografi_indir(adres: str, sayfa_url: str, hedef: Path) -> tuple[Path | None, str]:
    """İzinli sitenin haber fotoğrafını indirir ve kontrol eder. (yol, kaynak adı) ya da (None, "")."""
    import io
    from urllib.parse import urlparse

    from PIL import Image

    import config
    alan = urlparse(sayfa_url or "").netloc.lower().removeprefix("www.")
    kaynak = config.IZINLI_SITELER.get(alan)
    if not (getattr(config, "HABER_FOTOGRAFI", False) and adres and kaynak):
        return None, ""
    try:
        r = requests.get(adres, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    except requests.RequestException as e:
        print(f"    ! haber fotoğrafı indirilemedi: {e}")
        return None, ""
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
        return None, ""
    try:
        img = Image.open(io.BytesIO(r.content)).convert("RGB")
    except Exception:
        return None, ""
    if img.width < 700 or img.height < 400:
        print(f"    (haber fotoğrafı çok küçük: {img.width}x{img.height})")
        return None, ""
    kucuk = io.BytesIO()
    img.copy().resize((min(1024, img.width), int(min(1024, img.width) * img.height / img.width))).save(kucuk, "JPEG", quality=85)
    uygun, neden = logo_kontrol([kucuk.getvalue()], kaynak)
    print(f"    (haber fotoğrafı kontrolü: {neden})")
    if not uygun:
        return None, ""
    hedef.parent.mkdir(parents=True, exist_ok=True)
    img.save(hedef, "JPEG", quality=92)
    return hedef, kaynak
