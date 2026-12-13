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
