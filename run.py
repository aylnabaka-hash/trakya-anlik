"""Trakya Anlık haber botu - ana çalıştırma dosyası.

Kullanım:
  python run.py                 # topla + yaz + doğrula + kart üret, önizleme dosyası oluştur (paylaşmaz)
  python run.py --paylas        # aynısı + Instagram ve Facebook'a paylaş (otomatik çalışmada bu kullanılır)
  python run.py --adet 5        # en fazla 5 aday haber işle
  python run.py --sadece-topla  # yapay zekâ olmadan sadece haberleri topla (API anahtarı gerekmez)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

import config
from card import fotolu_kart_uret, kart_uret, metin_sayfalari
from foto import bul as foto_bul, haber_fotografi_indir
from collector import DATA_DIR, collect, mark_seen

OUT_DIR = Path(__file__).parent / "onizleme"
PAYLASIM_LOG = DATA_DIR / "paylasilanlar.json"
TR = timezone(timedelta(hours=3))  # Türkiye saati (yaz/kış saati uygulaması yok)


def _log_oku() -> list[dict]:
    if PAYLASIM_LOG.exists():
        return json.loads(PAYLASIM_LOG.read_text(encoding="utf-8"))
    return []


def _log_yaz(kayitlar: list[dict]) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    sinir = (datetime.now(TR) - timedelta(days=30)).isoformat()
    kayitlar = [k for k in kayitlar if k["at"] >= sinir]
    PAYLASIM_LOG.write_text(json.dumps(kayitlar, ensure_ascii=False, indent=1), encoding="utf-8")


def son_24_saat(ek: bool | None = None) -> int:
    """Son 24 saatteki gönderi sayısı. ek=False: normal hak, ek=True: acil ek hak, None: hepsi."""
    sinir = (datetime.now(TR) - timedelta(hours=24)).isoformat()
    return sum(1 for k in _log_oku() if k["at"] >= sinir and (ek is None or bool(k.get("ek")) == ek))


def son_gonderiden_beri_dk() -> float:
    kayitlar = _log_oku()
    if not kayitlar:
        return float("inf")
    son = max(datetime.fromisoformat(k["at"]) for k in kayitlar)
    return (datetime.now(TR) - son).total_seconds() / 60


ACIL_KONTROL = DATA_DIR / "acil_kontrol.json"  # acil modunda "acil değil" denen haberler (tekrar sorulmasın)


def _acil_kontrol_oku() -> dict:
    if not ACIL_KONTROL.exists():
        return {}
    sinir = (datetime.now(TR) - timedelta(hours=24)).isoformat()
    try:
        veri = json.loads(ACIL_KONTROL.read_text(encoding="utf-8"))
    except ValueError:
        print("  ! acil_kontrol.json bozuk, sıfırdan başlanıyor.")
        return {}
    return {k: v for k, v in veri.items() if v >= sinir}


def _acil_kontrol_ekle(haber_id: str) -> None:
    d = _acil_kontrol_oku()
    d[haber_id] = datetime.now(TR).isoformat()
    DATA_DIR.mkdir(exist_ok=True)
    ACIL_KONTROL.write_text(json.dumps(d), encoding="utf-8")


def acil_aday(metin: str) -> bool:
    t = metin.replace("İ", "i").replace("I", "ı").lower()
    return any(k in t for k in config.ACIL_ON_KELIMELER)


def paylasim_modu() -> tuple[str, str]:
    """('normal' | 'acil' | 'yok', açıklama). Normal hak yoksa sadece acil haber paylaşılabilir."""
    saat = datetime.now(TR).hour
    bas, bit = config.PAYLASIM_SAATLERI
    engel = None
    if not (bas <= saat < bit):
        engel = f"paylaşım saatleri dışında ({bas:02d}:00-{bit:02d}:00)"
    elif son_24_saat(ek=False) >= config.GUNLUK_PAYLASIM_LIMITI:
        engel = f"günlük {config.GUNLUK_PAYLASIM_LIMITI} gönderi sınırı doldu"
    elif (dk := son_gonderiden_beri_dk()) < config.PAYLASIM_ARALIGI_DK:
        engel = f"son gönderiden bu yana {dk:.0f} dk geçti ({config.PAYLASIM_ARALIGI_DK} dk beklenmeli)"
    if engel is None:
        return "normal", ""
    if son_24_saat(ek=True) >= config.ACIL_GUNLUK_EK:
        return "yok", engel + "; acil ek hak da doldu"
    return "acil", engel + "; sadece acil haberlere bakılacak"


def reels_sirasi(mod: str) -> bool:
    """Bu gönderi Reels olsun mu? Günde birkaç tane, aralıklı ve gündüz saatlerinde."""
    if not config.REELS or mod != "normal":
        return False
    simdi = datetime.now(TR)
    bas, bit = config.REELS_SAATLERI
    if not (bas <= simdi.hour < bit):
        return False
    reels = [datetime.fromisoformat(k["at"]) for k in _log_oku() if k.get("reels")]
    if sum(1 for t in reels if t >= simdi - timedelta(hours=24)) >= config.REELS_GUNLUK:
        return False
    return not reels or (simdi - max(reels)) >= timedelta(hours=config.REELS_ARALIGI_SAAT)


def kesfet_sirasi() -> bool:
    """Bugün Keşfet günü mü, saat uygun mu, bugün daha önce paylaşılmamış mı?"""
    if not getattr(config, "KESFET", False):
        return False
    simdi = datetime.now(TR)
    bas, bit = config.KESFET_SAATLERI
    if simdi.weekday() not in config.KESFET_GUNLERI or not (bas <= simdi.hour < bit):
        return False
    bugun = simdi.date().isoformat()
    return not any(k.get("kesfet") and k["at"][:10] == bugun for k in _log_oku())


def kesfet_paylas(stamp: str, ig_acik: bool, fb_acik: bool) -> bool:
    """Trakya'yı Keşfet Reels'ini hazırlayıp paylaşır. Paylaşıldıysa True."""
    import facebook
    import instagram
    import kesfet
    log = _log_oku()
    kullanilan = [k["kesfet"] for k in sorted(log, key=lambda k: k["at"]) if k.get("kesfet")]
    denenen: list[str] = []
    for _ in range(3):  # bir konu olmazsa (kaynak/video sorunu) sıradakini dene
        konu = kesfet.sec(kullanilan + denenen)
        if konu["id"] in denenen:
            break
        denenen.append(konu["id"])
        print(f"\nTrakya'yı Keşfet: {konu['konu']}")
        try:
            ic = kesfet.icerik_yaz(konu)
            video = kesfet.uret(konu, ic, OUT_DIR / "kesfet" / f"{stamp}_{konu['id']}")
            url = instagram.video_yukle(video)
        except Exception as e:
            print(f"  ! hazırlanamadı: {e}")
            continue
        caption = kesfet.caption(konu, ic)
        kayit = {"at": datetime.now(TR).isoformat(), "id": f"kesfet-{konu['id']}", "baslik": ic.baslik,
                 "acil": False, "ek": False, "kesfet": konu["id"], "reels": True}
        if ig_acik:
            try:
                kayit["medya"] = instagram.paylas_reels(url, caption)
                print(f"  → Instagram'da yayınlandı (medya {kayit['medya']})")
            except Exception as e:
                print(f"  ! Instagram hatası: {e}")
                if getattr(e, "yayinlanmis_olabilir", False):
                    kayit["medya"] = "belirsiz"
        if fb_acik:
            try:
                kayit["fb_post"] = facebook.paylas_video(url, caption)
                print(f"  → Facebook'ta yayınlandı (gönderi {kayit['fb_post']})")
            except Exception as e:
                print(f"  ! Facebook hatası: {e}")
        if "medya" in kayit or "fb_post" in kayit:
            log.append(kayit)
            _log_yaz(log)
            return True
        return False  # video hazırdı ama paylaşılamadı: aynı çalışmada tekrar deneme
    return False


def kart_yap(h: dict, p: dict | None, stamp: str) -> list[Path]:
    """Başlık kartı + (karusel açıksa) haber metni sayfaları. İlk öğe her zaman başlık kartıdır."""
    baslik = p["gorsel_basligi"] if p else h["title"]
    kategori = p["kategori"] if p else "diğer"
    konum = (p["konum"] if p else "") or h["il"]
    kok = OUT_DIR / "kartlar" / f"{stamp}_{h['id']}"
    foto, kaynak = None, ""
    if config.FOTOLU_KAPAK and p and h.get("foto"):  # izinli yerel sitenin kendi fotoğrafı
        try:
            hf, site = haber_fotografi_indir(h["foto"], h.get("url", ""), OUT_DIR / "foto" / f"{stamp}_{h['id']}_haber.jpg")
            if hf:
                foto, kaynak = hf, "haber"
                h["foto_yerel"], h["foto_kaynak"] = str(hf), site
        except Exception as e:
            print(f"    ! haber fotoğrafı alınamadı: {e}")
    if config.FOTOLU_KAPAK and p and not foto:
        try:
            foto, kaynak = foto_bul(p.get("gorsel_arama", ""), h["il"], h["id"],
                                    OUT_DIR / "foto" / f"{stamp}_{h['id']}.jpg")
        except Exception as e:  # fotoğraf bulunamazsa düz kartla devam
            print(f"    ! fotoğraf alınamadı: {e}")
    sayfalar: list[Path] = []
    if config.KARUSEL and p and p.get("aciklama"):
        try:
            sayfalar = metin_sayfalari(baslik, p["aciklama"], kategori, kok, arka_foto=foto)
        except Exception as e:  # metin sayfası üretilemezse tek görselle devam
            print(f"    ! metin sayfası üretilemedi: {e}")
    alt = "Kaydır, haberin detayını oku" if sayfalar else "Haberin detayı açıklamada"
    if foto:
        try:
            if kaynak == "haber":
                kapak = fotolu_kart_uret(baslik, kategori, konum, h["il"], foto, kok.with_suffix(".jpg"),
                                         alt_yazi=alt, temsili=False, kredi=f"Fotoğraf: {h['foto_kaynak']}")
            else:
                kapak = fotolu_kart_uret(baslik, kategori, konum, h["il"], foto, kok.with_suffix(".jpg"),
                                         alt_yazi=alt)  # görselde sadece "Temsili görsel" yazar
            print(f"    (kapak fotoğrafı: {kaynak})")
            return [kapak, *sayfalar]
        except Exception as e:
            print(f"    ! fotoğraflı kapak üretilemedi, düz kart kullanılıyor: {e}")
    kapak = kart_uret(baslik, kategori, konum, h["il"], kok.with_suffix(".jpg"), alt_yazi=alt)
    return [kapak, *sayfalar]


def _tek_ya_da_karusel(karusel_fn, tek_fn, urller: list[str], caption: str, ad: str) -> str:
    """Kaydırmalı paylaşmayı dener; olmazsa yalnızca başlık kartıyla paylaşır (haber kaybolmasın)."""
    if len(urller) > 1:
        try:
            return karusel_fn(urller, caption)
        except Exception as e:
            if getattr(e, "yayinlanmis_olabilir", False):
                raise  # gönderi büyük ihtimalle çıktı; tek görselle tekrar paylaşıp çift gönderi yapma
            print(f"    ! {ad} kaydırmalı paylaşım hatası, tek görselle deneniyor: {e}")
    return tek_fn(urller[0], caption)


def _video_ya_da_gorsel(video_fn, video_url: str | None, gorsel_fn, caption: str, ad: str) -> str:
    """Video varsa Reels/video olarak paylaşır; hata olursa (çıkmış olma ihtimali yoksa) görsellerle paylaşır."""
    if video_url:
        try:
            sonuc = video_fn(video_url, caption)
            print(f"    (video olarak paylaşıldı: {ad})")
            return sonuc
        except Exception as e:
            if getattr(e, "yayinlanmis_olabilir", False):
                raise  # video büyük ihtimalle çıktı; görsellerle tekrar paylaşıp çift gönderi yapma
            print(f"    ! {ad} video paylaşım hatası, görsellerle deneniyor: {e}")
    return gorsel_fn()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adet", type=int, default=config.MAX_POSTS_PER_RUN)
    ap.add_argument("--sadece-topla", action="store_true")
    ap.add_argument("--paylas", action="store_true")
    args = ap.parse_args()

    stamp = datetime.now(TR).strftime("%Y%m%d_%H%M")
    hedef = 0
    mod = "normal"
    on_filtre = None
    if args.paylas:
        mod, aciklama = paylasim_modu()
        if mod == "yok":
            print(f"Paylaşım yapılmayacak: {aciklama}.")
            return
        if mod == "acil":
            print(f"Normal paylaşım yok: {aciklama}.")
            kontrol_edilen = _acil_kontrol_oku()
            on_filtre = lambda h: h.id not in kontrol_edilen and acil_aday(f"{h.title} {h.summary}")
        hedef = config.CALISMA_BASINA_PAYLASIM

    if args.paylas and mod == "normal" and not args.sadece_topla and kesfet_sirasi():
        import facebook
        import instagram  # .env dosyasını da yükler
        ig_k = bool(os.environ.get("IG_USER_ID") and os.environ.get("IG_ACCESS_TOKEN"))
        fb_k = facebook.aktif_mi()
        if (ig_k or fb_k) and os.environ.get("GEMINI_API_KEY") and kesfet_paylas(stamp, ig_k, fb_k):
            print("Bu çalışmada Trakya'yı Keşfet paylaşıldı; haberler sonraki çalışmaya kaldı.")
            return

    print("Haberler toplanıyor...")
    adet = min(args.adet, config.ACIL_MODU_ADET) if mod == "acil" else args.adet
    haberler = collect(limit=adet, on_filtre=on_filtre)
    if not haberler:
        print("Yeni haber bulunamadı.")
        return

    sonuc: list[dict] = []
    if args.sadece_topla:
        for h in haberler:
            s = {"haber": asdict(h), "paylasim": None}
            s["kartlar"] = [str(k) for k in kart_yap(s["haber"], None, stamp)]
            s["kart"] = s["kartlar"][0]
            sonuc.append(s)
    else:
        from rewriter import yaz_ve_dogrula  # .env dosyasını da yükler
        if config.AI_PROVIDER == "gemini" and not os.environ.get("GEMINI_API_KEY"):
            sys.exit("GEMINI_API_KEY bulunamadı. .env dosyasına ekleyin (bkz. .env.example) "
                     "veya --sadece-topla ile çalıştırın.")
        if args.paylas:
            import facebook
            import instagram
            from instagram import caption_olustur, gorsel_yukle
            ig_acik = bool(os.environ.get("IG_USER_ID") and os.environ.get("IG_ACCESS_TOKEN"))
            fb_acik = facebook.aktif_mi()
            if not (ig_acik or fb_acik):
                sys.exit("Ne Instagram ne Facebook anahtarı tanımlı. .env dosyasını doldurun (bkz. KURULUM.md).")
            print("Paylaşılacak yerler: " + ", ".join(
                ad for ad, acik in (("Instagram", ig_acik), ("Facebook", fb_acik)) if acik))
            if config.REELS:
                instagram.eski_videolari_sil()

        print(f"\nYapay zekâ ile yazılıp doğrulanıyor ({config.AI_PROVIDER})...")
        paylasilan = 0
        log = _log_oku()
        for h in haberler:
            if args.paylas and paylasilan >= hedef:
                break  # kalan haberler işlenmeden bekler, sonraki çalışmada değerlendirilir
            try:
                p, dog = yaz_ve_dogrula(h)
            except Exception as e:  # tek haber hatası tüm çalışmayı durdurmasın
                if type(e).__name__ == "KotaDoldu":
                    print(f"  ! {e} Kalan haberler sonraki çalışmaya kaldı.")
                    break
                print(f"  ! yapay zekâ hatası: {h.title[:60]} -> {e}")
                continue
            s = {"haber": asdict(h), "paylasim": p.model_dump(),
                 "dogrulama": dog.model_dump() if dog else None}
            if p.uygun:
                s["kartlar"] = [str(k) for k in kart_yap(s["haber"], s["paylasim"], stamp)]
                s["kart"] = s["kartlar"][0]
                print(f"  ✓ {p.gorsel_basligi}")
            else:
                print(f"  ✗ {h.title[:60]} ({p.neden})")

            if args.paylas and mod == "acil" and not (p.uygun and p.acil):
                # Acil değil: normal hak açılınca değerlendirilsin diye "görüldü" sayılmaz,
                # ama acil modunda tekrar yapay zekâya sorulmasın.
                _acil_kontrol_ekle(h.id)
                print("    (acil değil, normal sıraya bırakıldı)")
                sonuc.append(s)
                continue
            if args.paylas:
                video_url = None
                kendi_video = bool(s["haber"].get("video")) and mod in ("normal", "acil")
                if p.uygun and (reels_sirasi(mod) or kendi_video):
                    try:
                        import reels
                        kullanilan = {k["video_id"] for k in log if k.get("video_id")}  # son 30 günde kullanılanlar
                        video = reels.uret(s["haber"], s["paylasim"], OUT_DIR / "reels" / f"{stamp}_{h.id}",
                                           kullanilan, stok_serbest=reels_sirasi(mod))
                        video_url = instagram.video_yukle(video)
                        print(f"    (Reels videosu hazır: {video.name})")
                    except Exception as e:  # video olmazsa normal kaydırmalı gönderiyle devam
                        print(f"    ! Reels üretilemedi, kaydırmalı gönderi paylaşılacak: {e}")
                if p.uygun:
                    urller: list[str] = []
                    for i, k in enumerate(s["kartlar"]):
                        try:
                            urller.append(gorsel_yukle(Path(k)))
                        except Exception as e:
                            print(f"    ! görsel yükleme hatası ({Path(k).name}): {e}")
                            if i == 0:  # başlık kartı yüklenemezse paylaşım yapılmaz
                                s["hata"] = f"görsel yükleme: {e}"
                            break  # metin sayfası yüklenemezse eldekilerle devam
                    url = urller[0] if urller else None
                    if url:
                        aciklama = p.aciklama
                        if video_url and reels.son_kaynak:  # haberin kendi videosu: kaynağı yaz
                            aciklama = aciklama.rstrip() + f"\n\n📹 Görüntü: {reels.son_kaynak}"
                        elif s["haber"].get("foto_kaynak"):  # haberin kendi fotoğrafı: kaynağı yaz
                            aciklama = aciklama.rstrip() + f"\n\n📷 Fotoğraf: {s['haber']['foto_kaynak']}"
                        caption = caption_olustur(aciklama, p.hashtagler)
                        kayit = {"at": datetime.now(TR).isoformat(), "id": h.id, "baslik": p.gorsel_basligi,
                                 "acil": p.acil, "ek": mod == "acil"}
                        hatalar = []
                        if video_url:
                            kayit["reels"] = s["reels"] = True
                            if reels.son_video_id:
                                kayit["video_id"] = reels.son_video_id
                            if reels.son_kaynak:
                                kayit["video_kaynak"] = s["haber"].get("video")
                        if ig_acik:
                            try:
                                kayit["medya"] = s["instagram_id"] = _video_ya_da_gorsel(
                                    instagram.paylas_reels, video_url,
                                    lambda: _tek_ya_da_karusel(instagram.paylas_karusel, instagram.paylas,
                                                               urller, caption, "Instagram"),
                                    caption, "Instagram")
                                print(f"    → Instagram'da yayınlandı (medya {kayit['medya']})")
                            except Exception as e:
                                hatalar.append(f"Instagram: {e}")
                                print(f"    ! Instagram hatası: {e}")
                        if fb_acik:
                            try:
                                kayit["fb_post"] = s["facebook_id"] = _video_ya_da_gorsel(
                                    facebook.paylas_video, video_url,
                                    lambda: _tek_ya_da_karusel(facebook.paylas_coklu, facebook.paylas,
                                                               urller, caption, "Facebook"),
                                    caption, "Facebook")
                                print(f"    → Facebook'ta yayınlandı (gönderi {kayit['fb_post']})")
                            except Exception as e:
                                hatalar.append(f"Facebook: {e}")
                                print(f"    ! Facebook hatası: {e}")
                        if hatalar:
                            s["hata"] = " | ".join(hatalar)
                        if "medya" in kayit or "fb_post" in kayit:
                            paylasilan += 1
                            log.append(kayit)
                            _log_yaz(log)
                mark_seen([h])  # işlenen haber tekrar değerlendirilmesin
            sonuc.append(s)
        if args.paylas:
            print(f"\nBu çalışmada {paylasilan} gönderi paylaşıldı (son 24 saat: {son_24_saat(ek=False)} normal"
                  f" + {son_24_saat(ek=True)} acil ek).")

    _onizleme_yaz(sonuc, stamp)


def _onizleme_yaz(sonuc: list[dict], stamp: str) -> None:
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / f"onizleme_{stamp}.json").write_text(
        json.dumps(sonuc, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [f"# Önizleme - {datetime.now(TR):%d.%m.%Y %H:%M}\n"]
    for i, s in enumerate(sonuc, 1):
        h, p = s["haber"], s["paylasim"]
        md.append(f"## {i}. {h['title']}\n")
        md.append(f"*Kaynak: {h['source']} — {h['url']}*\n")
        for k in s.get("kartlar") or ([s["kart"]] if s.get("kart") else []):
            md.append(f"![kart](kartlar/{Path(k).name})\n")
        if p is None:
            md.append(h["text"][:600] + "...\n")
        elif not p["uygun"]:
            md.append(f"**Paylaşılmayacak:** {p['neden']}\n")
        else:
            acil_etiket = " — ACİL" if p.get("acil") else ""
            md.append(f"**Kategori:** {p['kategori']}{acil_etiket}  \n**Konum:** {p['konum']}\n")
            md.append(p["aciklama"] + "\n")
            md.append(" ".join(p["hashtagler"]) + "\n")
            if s.get("reels"):
                md.append("**Reels (stok videolu) olarak paylaşıldı**\n")
            if s.get("instagram_id"):
                md.append(f"**Instagram'da yayınlandı** (medya {s['instagram_id']})\n")
            if s.get("facebook_id"):
                md.append(f"**Facebook'ta yayınlandı** (gönderi {s['facebook_id']})\n")
            if s.get("hata"):
                md.append(f"**Paylaşım hatası:** {s['hata']}\n")
        md.append("---\n")
    md_path = OUT_DIR / f"onizleme_{stamp}.md"
    md_path.write_text("\n".join(md), encoding="utf-8")
    print(f"\nÖnizleme hazır: {md_path}")


if __name__ == "__main__":
    main()
