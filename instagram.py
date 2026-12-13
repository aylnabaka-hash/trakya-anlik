"""Instagram'a paylaşım.

İki tür anahtarla çalışır:
  - Meta işletme portföyündeki sistem kullanıcısı anahtarı (EAA...): süresiz, graph.facebook.com.
    Yeni uygulamalar için tek yol bu. Kurulum: python facebook.py --sistem-kurulum
  - Instagram Login anahtarı (IG...): 60 gün geçerli, graph.instagram.com (eski uygulamalar).

Gerekli ortam değişkenleri (.env veya GitHub Secrets):
  IG_USER_ID       Instagram profesyonel hesabın kimliği
  IG_ACCESS_TOKEN  Sistem kullanıcısı anahtarı (süresiz) veya Instagram Login anahtarı (60 gün)
  GITHUB_TOKEN     Kart görselini herkese açık depoya yüklemek için
  GITHUB_REPO      "kullanici/depo" (GitHub Actions'ta otomatik: GITHUB_REPOSITORY)

Komutlar:
  python instagram.py --hesap         # anahtar doğru mu, IG_USER_ID nedir
  python instagram.py --kota          # son 24 saatte kaç paylaşım yapıldı
  python instagram.py --token-yenile  # erişim anahtarını 60 gün uzatır, yenisini yazdırır
"""
from __future__ import annotations

import base64
import calendar
import os
import re
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

import config

load_dotenv()

IG_HOST_INSTAGRAM = f"https://graph.instagram.com/{config.GRAPH_API_VERSION}"
IG_HOST_FACEBOOK = f"https://graph.facebook.com/{config.GRAPH_API_VERSION}"


def _host() -> str:
    """Instagram Login anahtarları "IG" ile başlar ve graph.instagram.com'a gider.
    Meta işletme portföyündeki sistem kullanıcısı anahtarları ("EAA...") graph.facebook.com'a gider;
    yeni uygulamalarda Instagram Login kapalı olduğu için varsayılan yol budur."""
    return IG_HOST_INSTAGRAM if os.environ.get("IG_ACCESS_TOKEN", "").startswith("IG") else IG_HOST_FACEBOOK
CAPTION_MAX = 2200
HASHTAG_MAX = 30


class InstagramHatasi(RuntimeError):
    pass


class YayinBelirsiz(InstagramHatasi):
    """Yayınla isteği hata döndü ama gönderi çıkmış olabilir: tekrar denenmemeli (çift gönderi olur)."""
    yayinlanmis_olabilir = True


def _env(ad: str) -> str:
    deger = os.environ.get(ad)
    if not deger:
        raise InstagramHatasi(f"{ad} tanımlı değil (.env dosyasına veya GitHub Secrets'a ekleyin).")
    return deger


def _kontrol(r: requests.Response) -> dict:
    try:
        veri = r.json()
    except ValueError:
        raise InstagramHatasi(f"HTTP {r.status_code}: {r.text[:300]}")
    if r.status_code >= 400 or "error" in veri:
        hata = veri.get("error", {})
        raise InstagramHatasi(f"HTTP {r.status_code}: {hata.get('message', veri)}")
    return veri


# ---------------------------------------------------------------------------
# Görseli herkese açık bir adrese koy (Instagram görseli bu adresten indirir)
# ---------------------------------------------------------------------------
def gorsel_yukle(dosya: Path) -> str:
    """Kartı GitHub deposuna yükler, herkese açık ham (raw) adresini döndürür.
    Depo herkese açık (public) olmalı."""
    token = _env("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPO") or _env("GITHUB_REPOSITORY")
    dal = config.GORSEL_DALI
    yol = f"kartlar/{dosya.name}"
    r = requests.put(
        f"https://api.github.com/repos/{repo}/contents/{yol}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        json={
            "message": f"kart: {dosya.name}",
            "content": base64.b64encode(dosya.read_bytes()).decode(),
            "branch": dal,
        },
        timeout=60,
    )
    if r.status_code not in (200, 201):
        raise InstagramHatasi(f"GitHub yükleme hatası {r.status_code}: {r.text[:300]}")
    return f"https://raw.githubusercontent.com/{repo}/{dal}/{yol}"


VIDEO_SURUM = "reels-gecici"  # Reels videoları bu GitHub sürümüne (release) dosya olarak konur


def _gh() -> tuple[str, dict]:
    repo = os.environ.get("GITHUB_REPO") or _env("GITHUB_REPOSITORY")
    return repo, {"Authorization": f"Bearer {_env('GITHUB_TOKEN')}", "Accept": "application/vnd.github+json"}


def _video_surumu(repo: str, bas: dict) -> dict:
    r = requests.get(f"https://api.github.com/repos/{repo}/releases/tags/{VIDEO_SURUM}", headers=bas, timeout=30)
    if r.status_code == 200:
        return r.json()
    r = requests.post(f"https://api.github.com/repos/{repo}/releases", headers=bas, timeout=30,
                      json={"tag_name": VIDEO_SURUM, "name": "Reels geçici dosyaları", "prerelease": True,
                            "body": "Bot, Reels videolarını Instagram/Facebook indirsin diye buraya koyar; "
                                    "2 günden eskiler otomatik silinir."})
    if r.status_code not in (200, 201):
        raise InstagramHatasi(f"GitHub sürüm oluşturma hatası {r.status_code}: {r.text[:300]}")
    return r.json()


def video_yukle(dosya: Path) -> str:
    """Videoyu herkese açık adrese koyar. Git geçmişini şişirmesin diye depoya değil,
    bir GitHub sürümüne (release) dosya olarak yüklenir; eskiler eski_videolari_sil ile silinir."""
    repo, bas = _gh()
    surum = _video_surumu(repo, bas)
    r = requests.post(f"https://uploads.github.com/repos/{repo}/releases/{surum['id']}/assets",
                      params={"name": dosya.name}, headers={**bas, "Content-Type": "video/mp4"},
                      data=dosya.read_bytes(), timeout=180)
    if r.status_code not in (200, 201):
        raise InstagramHatasi(f"Video yükleme hatası {r.status_code}: {r.text[:300]}")
    return r.json()["browser_download_url"]


def eski_videolari_sil(gun: int = 2) -> None:
    """Instagram/Facebook videoyu kendi sunucusuna kopyaladıktan sonra gerek kalmaz."""
    try:
        repo, bas = _gh()
        r = requests.get(f"https://api.github.com/repos/{repo}/releases/tags/{VIDEO_SURUM}", headers=bas, timeout=30)
        if r.status_code != 200:
            return
        sinir = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - gun * 86400))
        for a in r.json().get("assets", []):
            if a.get("created_at", "") < sinir:
                requests.delete(a["url"], headers=bas, timeout=30)
    except (InstagramHatasi, requests.RequestException) as e:
        print(f"    ! eski videolar silinemedi: {e}")


# ---------------------------------------------------------------------------
# Paylaşım
# ---------------------------------------------------------------------------
def caption_olustur(aciklama: str, hashtagler: list[str]) -> str:
    etiketler = []
    for ham in hashtagler + [config.MARKA_HASHTAG]:
        # Model bazen "#etiket fazla kelime" gibi bozuk öğe döndürüyor:
        # yalnızca ilk sözcüğü al, harf/rakam/_ dışını at.
        parcalar = ham.replace(",", " ").strip().lstrip("#").split()
        if not parcalar:
            continue
        govde = re.sub(r"[^\w]", "", parcalar[0].lstrip("#"))
        if not govde:
            continue
        h = "#" + govde
        if h.lower() not in (e.lower() for e in etiketler):
            etiketler.append(h)
    etiket_satiri = " ".join(etiketler[:HASHTAG_MAX])
    metin = aciklama.strip()
    alan = CAPTION_MAX - len(etiket_satiri) - 2
    if len(metin) > alan:
        metin = metin[: alan - 1].rstrip() + "…"
    return f"{metin}\n\n{etiket_satiri}"


def _hazir_bekle(kapsayici: str, token: str, deneme: int = 30) -> None:
    """Kapsayıcının işlenmesini bekler (görselde en fazla 5 dk; video için deneme artırılır)."""
    time.sleep(3)
    for _ in range(deneme):
        durum = _kontrol(requests.get(f"{_host()}/{kapsayici}",
                                      params={"fields": "status_code", "access_token": token},
                                      timeout=30)).get("status_code")
        if durum == "FINISHED":
            return
        if durum in ("ERROR", "EXPIRED"):
            raise InstagramHatasi(f"Kapsayıcı durumu: {durum}")
        time.sleep(10)
    raise InstagramHatasi(f"Kapsayıcı {deneme * 10 // 60} dakikada hazır olmadı.")


def _son_gonderi_ayni_mi(ig_id: str, token: str, caption: str) -> str | None:
    """Son birkaç gönderide aynı açıklamayla 15 dk içinde çıkmış olan varsa kimliğini döndürür."""
    veri = _kontrol(requests.get(f"{_host()}/{ig_id}/media",
                                 params={"fields": "caption,timestamp", "limit": 5, "access_token": token},
                                 timeout=30))
    sinir = time.time() - 15 * 60
    bas = caption.strip()[:120]
    for m in veri.get("data", []):
        try:
            zaman = calendar.timegm(time.strptime(m["timestamp"][:19], "%Y-%m-%dT%H:%M:%S"))  # UTC
        except (KeyError, ValueError):
            continue
        if zaman >= sinir and (m.get("caption") or "").strip()[:120] == bas:
            return m["id"]
    return None


def _yayinla(kapsayici: str, ig_id: str, token: str, caption: str) -> str:
    try:
        veri = _kontrol(requests.post(f"{_host()}/{ig_id}/media_publish",
                                      data={"creation_id": kapsayici, "access_token": token}, timeout=60))
        return veri["id"]
    except (InstagramHatasi, requests.RequestException) as e:
        # Meta bazen gönderiyi yayınlayıp yine de hata döndürüyor ("Application request limit reached").
        # Çıkmış mı bak; bakamazsak çıkmış say ki aynı haber iki kez paylaşılmasın.
        time.sleep(10)
        try:
            mevcut = _son_gonderi_ayni_mi(ig_id, token, caption)
        except (InstagramHatasi, requests.RequestException):
            raise YayinBelirsiz(f"yayınla isteği hata verdi, gönderi çıkmış olabilir: {e}") from e
        if mevcut:
            print(f"    (Instagram hata döndürdü ama gönderi yayınlanmış: {mevcut})")
            return mevcut
        raise


def paylas(gorsel_url: str, caption: str) -> str:
    """Tek görselli gönderi paylaşır, Instagram medya kimliğini döndürür."""
    ig_id, token = _env("IG_USER_ID"), _env("IG_ACCESS_TOKEN")
    veri = _kontrol(requests.post(f"{_host()}/{ig_id}/media",
                                  data={"image_url": gorsel_url, "caption": caption, "access_token": token},
                                  timeout=60))
    _hazir_bekle(veri["id"], token)
    return _yayinla(veri["id"], ig_id, token, caption)


def paylas_karusel(gorsel_urller: list[str], caption: str) -> str:
    """Kaydırmalı gönderi (2-10 görsel) paylaşır, medya kimliğini döndürür. Tek görselde normal paylaşır."""
    if len(gorsel_urller) < 2:
        return paylas(gorsel_urller[0], caption)
    ig_id, token = _env("IG_USER_ID"), _env("IG_ACCESS_TOKEN")
    cocuklar = []
    for url in gorsel_urller[:10]:
        veri = _kontrol(requests.post(f"{_host()}/{ig_id}/media",
                                      data={"image_url": url, "is_carousel_item": "true", "access_token": token},
                                      timeout=60))
        cocuklar.append(veri["id"])
    for c in cocuklar:
        _hazir_bekle(c, token)
    veri = _kontrol(requests.post(f"{_host()}/{ig_id}/media",
                                  data={"media_type": "CAROUSEL", "children": ",".join(cocuklar),
                                        "caption": caption, "access_token": token}, timeout=60))
    _hazir_bekle(veri["id"], token)
    return _yayinla(veri["id"], ig_id, token, caption)


def paylas_reels(video_url: str, caption: str) -> str:
    """Reels paylaşır (ana akışta da görünür), medya kimliğini döndürür."""
    ig_id, token = _env("IG_USER_ID"), _env("IG_ACCESS_TOKEN")
    veri = _kontrol(requests.post(f"{_host()}/{ig_id}/media",
                                  data={"media_type": "REELS", "video_url": video_url, "caption": caption,
                                        "share_to_feed": "true", "access_token": token}, timeout=60))
    _hazir_bekle(veri["id"], token, deneme=60)  # video işleme 10 dakikaya kadar sürebilir
    return _yayinla(veri["id"], ig_id, token, caption)


def kota() -> dict:
    ig_id, token = _env("IG_USER_ID"), _env("IG_ACCESS_TOKEN")
    return _kontrol(requests.get(f"{_host()}/{ig_id}/content_publishing_limit",
                                 params={"fields": "quota_usage,config", "access_token": token}, timeout=30))


def token_yenile() -> dict:
    """Uzun ömürlü anahtarı 60 gün uzatır (anahtar en az 24 saatlik olmalı)."""
    return _kontrol(requests.get("https://graph.instagram.com/refresh_access_token",
                                 params={"grant_type": "ig_refresh_token",
                                         "access_token": _env("IG_ACCESS_TOKEN")}, timeout=30))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sistem = _host() == IG_HOST_FACEBOOK
    if "--hesap" in sys.argv:  # anahtarın hangi hesaba ait olduğunu ve IG_USER_ID'yi gösterir
        if sistem:
            ig_id = _env("IG_USER_ID")
            print(_kontrol(requests.get(f"{_host()}/{ig_id}", params={"fields": "id,username,name",
                                                                      "access_token": _env("IG_ACCESS_TOKEN")},
                                        timeout=30)))
        else:
            print(_kontrol(requests.get(f"{_host()}/me", params={"fields": "user_id,username,account_type",
                                                                  "access_token": _env("IG_ACCESS_TOKEN")},
                                        timeout=30)))
    elif "--kota" in sys.argv:
        print(kota())
    elif "--token-yenile" in sys.argv and sistem:
        print("Sistem kullanıcısı anahtarının süresi dolmaz, yenilemeye gerek yok.")
    elif "--token-yenile" in sys.argv:
        v = token_yenile()
        print(f"Yeni anahtar ({v.get('expires_in', 0) // 86400} gün geçerli). "
              f".env dosyasındaki / GitHub Secrets'taki IG_ACCESS_TOKEN değerini bununla değiştirin:\n"
              f"{v['access_token']}")
    else:
        print(__doc__)
