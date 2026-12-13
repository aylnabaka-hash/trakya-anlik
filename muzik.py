"""Reels için telifsiz arka plan müziği üretir (tamamen kodla sentezlenir, telif sorunu yok).

Haber altyapısı tarzı: 100 BPM, La minör (Am-F-C-G), yumuşak davul, hi-hat, akor yayı ve arpej.
Her video için tohum (seed) değişince arpej deseni ve tını biraz değişir; hep aynı ses çalmaz.

Kullanım: python muzik.py cikti.wav 15
"""
from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np

SR = 44100


def _nota(isim: str) -> float:
    adlar = {"C": -9, "D": -7, "E": -5, "F": -4, "G": -2, "A": 0, "B": 2}
    yari = adlar[isim[0]] + (1 if "#" in isim else 0)
    oktav = int(isim[-1])
    return 440.0 * 2 ** ((yari + (oktav - 4) * 12) / 12)


def _zarf(n: int, atak: float, birak: float) -> np.ndarray:
    t = np.arange(n) / SR
    a = np.clip(t / max(atak, 1e-4), 0, 1)
    r = np.exp(-t / max(birak, 1e-4))
    return a * r


def _alcak_gecis(x: np.ndarray, guc: float) -> np.ndarray:
    """Basit tek kutuplu alçak geçiren süzgeç (0<guc<1, küçük = daha boğuk)."""
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc += guc * (v - acc)
        y[i] = acc
    return y


def uret(cikti: Path, sure: float = 15.0, tohum: int = 7) -> Path:
    rng = np.random.default_rng(tohum)
    bpm = 100
    vurus = 60 / bpm
    n = int(sure * SR)
    mix = np.zeros(n)

    akorlar = [("A2", ["A3", "C4", "E4"]), ("F2", ["F3", "A3", "C4"]),
               ("C3", ["C4", "E4", "G4"]), ("G2", ["G3", "B3", "D4"])]
    olcu = vurus * 4

    # Akor yayı (pad) + bas
    t_olcu = int(olcu * SR)
    for k in range(int(np.ceil(sure / olcu))):
        bas, ses = akorlar[k % 4]
        bas0 = k * t_olcu
        if bas0 >= n:
            break
        m = min(t_olcu, n - bas0)
        t = np.arange(m) / SR
        pad = sum(np.sin(2 * np.pi * _nota(s) * t) + 0.3 * np.sin(2 * np.pi * _nota(s) * 2.003 * t) for s in ses)
        pad *= np.clip(t / 0.6, 0, 1) * np.clip((olcu - t) / 0.4, 0, 1) * 0.06
        b = np.sin(2 * np.pi * _nota(bas) * t) * 0.22
        b *= np.clip(t / 0.02, 0, 1) * np.exp(-t * 1.2)
        mix[bas0:bas0 + m] += pad + b

    # Arpej (pluck)
    desen = rng.permutation([0, 1, 2, 1, 2, 0, 2, 1])
    adim = vurus / 2
    for i in range(int(sure / adim)):
        bas0 = int(i * adim * SR)
        _, ses = akorlar[int(i * adim / olcu) % 4]
        f = _nota(ses[desen[i % len(desen)]]) * 2
        m = min(int(0.35 * SR), n - bas0)
        if m <= 0:
            break
        t = np.arange(m) / SR
        ton = (np.sin(2 * np.pi * f * t) + 0.4 * np.sin(2 * np.pi * f * 2 * t)) * _zarf(m, 0.003, 0.12)
        mix[bas0:bas0 + m] += ton * 0.07

    # Kick (her vuruşta), hi-hat (ara vuruşlarda)
    for i in range(int(sure / vurus) + 1):
        bas0 = int(i * vurus * SR)
        m = min(int(0.25 * SR), n - bas0)
        if m <= 0:
            break
        t = np.arange(m) / SR
        frek = 50 + 90 * np.exp(-t * 35)
        kick = np.sin(2 * np.pi * np.cumsum(frek) / SR) * np.exp(-t * 14)
        mix[bas0:bas0 + m] += kick * 0.35
        h0 = int((i + 0.5) * vurus * SR)
        hm = min(int(0.05 * SR), n - h0)
        if hm > 0:
            gurultu = rng.standard_normal(hm)
            gurultu = gurultu - _alcak_gecis(gurultu, 0.35)  # yüksek geçiren
            mix[h0:h0 + hm] += gurultu * np.exp(-np.arange(hm) / SR * 60) * 0.05

    # Başta/sonda yumuşak giriş-çıkış, normalize
    giris, cikis = int(0.8 * SR), int(1.5 * SR)
    mix[:giris] *= np.linspace(0, 1, giris)
    mix[-cikis:] *= np.linspace(1, 0, cikis)
    mix = mix / (np.max(np.abs(mix)) + 1e-9) * 0.8
    stereo = np.stack([mix, np.roll(mix, int(0.012 * SR))], axis=1)  # hafif genişlik
    veri = (stereo * 32767).astype(np.int16)
    cikti.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(cikti), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(veri.tobytes())
    return cikti


if __name__ == "__main__":
    print(uret(Path(sys.argv[1] if len(sys.argv) > 1 else "muzik.wav"),
               float(sys.argv[2]) if len(sys.argv) > 2 else 15.0))
