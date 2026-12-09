"""Beyaz zeminli logodan şeffaf sürümler üretir (bir kez çalıştırmak yeterli).

assets/logo_seffaf.png : orijinal renkler, beyaz zemin kaldırılmış (açık zeminler için)
assets/logo_koyu.png   : siyah/gri yazılar beyaza çevrilmiş (koyu kart zemini için)
"""
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

KLASOR = Path(__file__).parent / "assets"
kaynak = np.asarray(Image.open(KLASOR / "logo_orijinal.webp").convert("RGB")).astype(np.float32)

# Her piksel = renk*a + beyaz*(1-a). Logo renkleri (siyah, kırmızı) en az bir kanalı ~0 olan
# renkler olduğu için a = 1 - min(kanal)/255 ile saydamlık geri bulunur.
a = 1.0 - kaynak.min(axis=2) / 255.0
a = np.clip((a - 0.06) / 0.94, 0, 1)  # neredeyse beyaz gürültüyü temizle
guvenli = np.maximum(a, 1e-3)[..., None]
renk = np.clip((kaynak - (1 - guvenli) * 255.0) / guvenli, 0, 255)

# Kırmızı bandın içindeki beyaz harfler ("ANLIK") zemin değil, logonun parçası.
# Beyaz bölgeleri tek tek bulup çevresi kırmızı olanları opak bırakıyoruz.
beyaz = a < 0.5
etiket, n = ndimage.label(beyaz)
kenar = set(np.unique(np.concatenate([etiket[0], etiket[-1], etiket[:, 0], etiket[:, -1]])))
kirmizi = (kaynak[..., 0] > 140) & (kaynak[..., 1] < 90) & (kaynak[..., 2] < 90)
koru = np.zeros_like(beyaz)
for i in range(1, n + 1):
    if i in kenar:
        continue
    bolge = etiket == i
    halka = ndimage.binary_dilation(bolge, iterations=4) & ~bolge
    if halka.any() and kirmizi[halka].mean() > 0.5:
        koru |= bolge
koru = ndimage.binary_dilation(koru, iterations=3)  # harf kenarlarındaki geçişler de orijinal kalsın
a = np.where(koru, 1.0, a)
renk = np.where(koru[..., None], kaynak, renk)

seffaf = np.dstack([renk, a * 255]).astype(np.uint8)

# Koyu sürüm: siyah/gri pikselleri beyaza çevir, kırmızılar ve korunan beyazlar kalsın
mx, mn = renk.max(axis=2), renk.min(axis=2)
doygunluk = (mx - mn) / np.maximum(mx, 1)
# mx < 45: siyahtaki sıkıştırma gürültüsü (doygunluğu yanıltıcı); koyu kırmızı gölgeler kırmızı kalsın
gri = (((doygunluk < 0.35) | (mx < 45)) & ~koru)[..., None]
koyu_renk = np.where(gri, 255.0, renk)
koyu = np.dstack([koyu_renk, a * 255]).astype(np.uint8)

for ad, dizi in [("logo_seffaf.png", seffaf), ("logo_koyu.png", koyu)]:
    img = Image.fromarray(dizi, "RGBA")
    img = img.crop(img.getbbox())  # boş kenarları kırp
    img.save(KLASOR / ad)
    print(ad, img.size)
