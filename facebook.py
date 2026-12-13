"""Facebook Sayfasına paylaşım (Graph API, Sayfa erişim anahtarı ile).

Gerekli ortam değişkenleri (.env veya GitHub Secrets):
  FB_PAGE_ID     Facebook Sayfasının kimliği
  FB_PAGE_TOKEN  Süresiz Sayfa erişim anahtarı (aşağıdaki --anahtar-hazirla komutu üretir)

EN KOLAY YOL (önerilen): Meta işletme portföyünde bir sistem kullanıcısı anahtarı oluşturup .env dosyasında
IG_ACCESS_TOKEN= satırına yapıştırın, sonra:
  python facebook.py --sistem-kurulum
Bu komut FB_PAGE_ID, FB_PAGE_TOKEN ve IG_USER_ID değerlerini kendisi bulup .env dosyasına yazar.

ESKİ YOL: .env dosyasına geçici olarak şunları yazın:
  FB_APP_ID, FB_APP_SECRET  Meta uygulamasının kimliği ve gizli anahtarı
  FB_USER_TOKEN             Graph API Gezgini'nden alınan kısa ömürlü kullanıcı anahtarı
                            (izinler: pages_show_list, pages_read_engagement, pages_manage_posts)

Komutlar:
  python facebook.py --sistem-kurulum   # sistem kullanıcısı anahtarından Sayfa ve Instagram kimliklerini bulur
  python facebook.py --anahtar-hazirla  # süresiz Sayfa anahtarını üretip .env dosyasına yazar
  python facebook.py --kontrol          # anahtar doğru mu, hangi Sayfaya ait
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

import config

load_dotenv()

FB_HOST = f"https://graph.facebook.com/{config.GRAPH_API_VERSION}"
ENV_DOSYASI = Path(__file__).parent / ".env"


class FacebookHatasi(RuntimeError):
    pass


def aktif_mi() -> bool:
    """Facebook paylaşımı açık ve anahtarlar tanımlı mı?"""
    return bool(config.FACEBOOK_PAYLAS and os.environ.get("FB_PAGE_ID") and os.environ.get("FB_PAGE_TOKEN"))


def _env(ad: str) -> str:
    deger = os.environ.get(ad)
    if not deger:
        raise FacebookHatasi(f"{ad} tanımlı değil (.env dosyasına veya GitHub Secrets'a ekleyin).")
    return deger


def _kontrol(r: requests.Response) -> dict:
    try:
        veri = r.json()
    except ValueError:
        raise FacebookHatasi(f"HTTP {r.status_code}: {r.text[:300]}")
    if r.status_code >= 400 or "error" in veri:
        hata = veri.get("error", {})
        raise FacebookHatasi(f"HTTP {r.status_code}: {hata.get('message', veri)}")
    return veri


def paylas(gorsel_url: str, metin: str) -> str:
    """Sayfaya tek fotoğraflı gönderi atar, gönderi kimliğini döndürür."""
    veri = _kontrol(requests.post(f"{FB_HOST}/{_env('FB_PAGE_ID')}/photos",
                                  data={"url": gorsel_url, "message": metin, "published": "true",
                                        "access_token": _env("FB_PAGE_TOKEN")},
                                  timeout=90))
    return veri.get("post_id") or veri["id"]


def paylas_coklu(gorsel_urller: list[str], metin: str) -> str:
    """Sayfaya çok fotoğraflı (kaydırmalı) gönderi atar. Tek görselde normal paylaşır."""
    if len(gorsel_urller) < 2:
        return paylas(gorsel_urller[0], metin)
    sayfa, token = _env("FB_PAGE_ID"), _env("FB_PAGE_TOKEN")
    fotolar = []
    for url in gorsel_urller:  # önce yayınlanmamış fotoğraf olarak yükle
        veri = _kontrol(requests.post(f"{FB_HOST}/{sayfa}/photos",
                                      data={"url": url, "published": "false", "access_token": token},
                                      timeout=90))
        fotolar.append(veri["id"])
    data = {"message": metin, "published": "true", "access_token": token}
    for i, fid in enumerate(fotolar):
        data[f"attached_media[{i}]"] = json.dumps({"media_fbid": fid})
    veri = _kontrol(requests.post(f"{FB_HOST}/{sayfa}/feed", data=data, timeout=90))
    return veri["id"]


def paylas_video(video_url: str, metin: str) -> str:
    """Sayfaya video gönderisi atar (Facebook videoyu adresten kendisi indirir), video kimliğini döndürür."""
    veri = _kontrol(requests.post(f"https://graph-video.facebook.com/{config.GRAPH_API_VERSION}/"
                                  f"{_env('FB_PAGE_ID')}/videos",
                                  data={"file_url": video_url, "description": metin, "published": "true",
                                        "access_token": _env("FB_PAGE_TOKEN")},
                                  timeout=300))
    return veri.get("post_id") or veri["id"]


def _env_yaz(degerler: dict[str, str]) -> None:
    """.env dosyasındaki satırları günceller (yoksa ekler). Değerler ekrana yazılmaz."""
    satirlar = ENV_DOSYASI.read_text(encoding="utf-8").splitlines() if ENV_DOSYASI.exists() else []
    for ad, deger in degerler.items():
        desen = re.compile(rf"^\s*#?\s*{ad}=")
        for i, s in enumerate(satirlar):
            if desen.match(s):
                satirlar[i] = f"{ad}={deger}"
                break
        else:
            satirlar.append(f"{ad}={deger}")
    ENV_DOSYASI.write_text("\n".join(satirlar) + "\n", encoding="utf-8")


def anahtar_hazirla() -> None:
    """Kısa ömürlü kullanıcı anahtarını uzun ömürlüye çevirir, ondan süresiz Sayfa anahtarı alır."""
    uzun = _kontrol(requests.get(f"{FB_HOST}/oauth/access_token", params={
        "grant_type": "fb_exchange_token",
        "client_id": _env("FB_APP_ID"),
        "client_secret": _env("FB_APP_SECRET"),
        "fb_exchange_token": _env("FB_USER_TOKEN"),
    }, timeout=30))["access_token"]

    sayfalar = _kontrol(requests.get(f"{FB_HOST}/me/accounts",
                                     params={"fields": "id,name,access_token,tasks", "access_token": uzun},
                                     timeout=30)).get("data", [])
    if not sayfalar:
        raise FacebookHatasi("Bu hesapla yönetilen Sayfa bulunamadı. Anahtarı alırken Sayfayı seçtiğinizden "
                             "ve pages_show_list iznini verdiğinizden emin olun.")

    istenen = os.environ.get("FB_PAGE_ID")
    if istenen:
        sayfalar = [s for s in sayfalar if s["id"] == istenen] or sayfalar
    if len(sayfalar) > 1 and not istenen:
        print("Birden fazla Sayfa bulundu. Doğru olanın kimliğini .env dosyasında FB_PAGE_ID= satırına "
              "yazıp komutu tekrar çalıştırın:")
        for s in sayfalar:
            print(f"  {s['id']}  {s['name']}")
        return

    sayfa = sayfalar[0]
    if "CREATE_CONTENT" not in sayfa.get("tasks", ["CREATE_CONTENT"]):
        print(f"Uyarı: '{sayfa['name']}' Sayfasında içerik paylaşma yetkiniz görünmüyor.")
    _env_yaz({"FB_PAGE_ID": sayfa["id"], "FB_PAGE_TOKEN": sayfa["access_token"], "FB_USER_TOKEN": ""})
    print(f"Tamam: '{sayfa['name']}' Sayfasının süresiz anahtarı .env dosyasına yazıldı. "
          f"(FB_USER_TOKEN satırı temizlendi.)")


def sistem_kurulum() -> None:
    """Sistem kullanıcısı anahtarıyla (IG_ACCESS_TOKEN) atanmış Sayfaları listeler; Sayfanın süresiz anahtarını ve
    bağlı Instagram hesabının kimliğini .env dosyasına yazar."""
    token = _env("IG_ACCESS_TOKEN")
    if token.startswith("IG"):
        raise FacebookHatasi("IG_ACCESS_TOKEN bir Instagram Login anahtarı; bu komut sistem kullanıcısı anahtarı (EAA...) ister.")
    sayfalar = _kontrol(requests.get(
        f"{FB_HOST}/me/accounts",
        params={"fields": "id,name,access_token,tasks,instagram_business_account{id,username}", "access_token": token},
        timeout=30)).get("data", [])
    if not sayfalar:
        raise FacebookHatasi("Anahtar hiçbir Sayfaya erişemiyor. Sistem kullanıcısına Sayfayı (tam yetkiyle) atadığınızdan "
                             "ve anahtarı pages_show_list izniyle oluşturduğunuzdan emin olun.")
    istenen = os.environ.get("FB_PAGE_ID")
    if istenen:
        sayfalar = [s for s in sayfalar if s["id"] == istenen] or sayfalar
    if len(sayfalar) > 1 and not istenen:
        print("Birden fazla Sayfa bulundu. Doğru olanın kimliğini .env dosyasında FB_PAGE_ID= satırına yazıp tekrar çalıştırın:")
        for s in sayfalar:
            print(f"  {s['id']}  {s['name']}")
        return
    sayfa = sayfalar[0]
    yeni = {"FB_PAGE_ID": sayfa["id"], "FB_PAGE_TOKEN": sayfa["access_token"]}
    ig = sayfa.get("instagram_business_account")
    if ig:
        yeni["IG_USER_ID"] = ig["id"]
    _env_yaz(yeni)
    print(f"Facebook Sayfası: {sayfa['name']} -> FB_PAGE_ID ve FB_PAGE_TOKEN yazıldı.")
    if ig:
        print(f"Instagram: @{ig.get('username', '?')} -> IG_USER_ID yazıldı.")
    else:
        print("Uyarı: Bu Sayfaya bağlı Instagram hesabı görünmüyor. Sistem kullanıcısına Instagram hesabını da atayın "
              "ve anahtarı instagram_basic izniyle oluşturun.")


def kontrol() -> None:
    veri = _kontrol(requests.get(f"{FB_HOST}/{_env('FB_PAGE_ID')}",
                                 params={"fields": "name,link", "access_token": _env("FB_PAGE_TOKEN")},
                                 timeout=30))
    print(f"Anahtar çalışıyor. Sayfa: {veri.get('name')} ({veri.get('link', '')})")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if "--sistem-kurulum" in sys.argv:
            sistem_kurulum()
        elif "--anahtar-hazirla" in sys.argv:
            anahtar_hazirla()
        elif "--kontrol" in sys.argv:
            kontrol()
        else:
            print(__doc__)
    except FacebookHatasi as e:
        sys.exit(f"Hata: {e}")
