"""Haber toplama: kaynakları okur, bölge (Trakya) haberlerini süzer, tekrarları eler, tam metni çeker."""
from __future__ import annotations

import calendar
import hashlib
import json
import re
import time
import warnings
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import quote

warnings.filterwarnings("ignore", module="urllib3")

import feedparser
import trafilatura
from googlenewsdecoder import gnewsdecoder

import config

DATA_DIR = Path(__file__).parent / "data"
SEEN_FILE = DATA_DIR / "seen.json"


def tr_lower(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def normalize_title(title: str) -> str:
    t = tr_lower(title)
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def is_bolge(text: str) -> bool:
    t = tr_lower(text)
    for x in config.EXCLUDE_PHRASES:  # ör. "batı trakya" (Yunanistan) bölge sayılmasın
        t = t.replace(x, " ")
    if any(re.search(rf"\b{re.escape(k)}", t) for k in config.STRONG_KEYWORDS):
        return True
    return False


def _il_keywords() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for il, ilceler in config.BOLGE.items():
        kws = {tr_lower(x) for x in ilceler if x not in config._BELIRSIZ}
        kws.add(tr_lower(il))
        out[il] = sorted(kws)
    out.setdefault("Tekirdağ", []).extend(["namık kemal üniversitesi", "nkü"])
    out.setdefault("Kırklareli", []).append("kırklareli üniversitesi")
    out.setdefault("Edirne", []).append("trakya üniversitesi")
    return out


IL_KEYWORDS = _il_keywords()


def detect_il(title: str, text: str) -> str:
    """Haberin hangi ile ait olduğunu tahmin eder (başlıktaki geçişler 3 kat sayılır)."""
    tt, bt = tr_lower(title), tr_lower(text)
    best, best_score = "", 0
    for il, kws in IL_KEYWORDS.items():
        score = sum(3 * len(re.findall(rf"\b{re.escape(k)}", tt)) + len(re.findall(rf"\b{re.escape(k)}", bt))
                    for k in kws)
        if score > best_score:
            best, best_score = il, score
    return best


def is_blocked(title: str) -> bool:
    t = tr_lower(title)
    return any(k in t for k in config.BLOCK_KEYWORDS)


@dataclass
class Haber:
    title: str
    link: str
    source: str
    published: str  # ISO
    summary: str = ""
    url: str = ""          # gerçek haber adresi
    text: str = ""         # tam metin
    il: str = ""           # tahmin edilen il
    id: str = field(default="")
    video: str = ""        # izinli yerel siteden haberin kendi videosu (doğrudan mp4/m3u8 adresi)
    foto: str = ""         # izinli yerel siteden haberin kendi fotoğrafı (og:image)

    def __post_init__(self):
        if not self.id:
            self.id = hashlib.sha1(normalize_title(self.title).encode()).hexdigest()[:12]


def _entry_time(e) -> datetime | None:
    st = e.get("published_parsed") or e.get("updated_parsed")
    if not st:
        return None
    return datetime.fromtimestamp(calendar.timegm(st), tz=timezone.utc)


def _strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def fetch_candidates() -> list[Haber]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=config.MAX_AGE_HOURS)
    out: list[Haber] = []

    feeds: list[tuple[str, bool]] = []
    for q in config.GOOGLE_NEWS_QUERIES:
        url = f"https://news.google.com/rss/search?q={quote(q + ' when:1d')}&hl=tr&gl=TR&ceid=TR:tr"
        feeds.append((url, True))
    feeds += [(u, False) for u in config.RSS_FEEDS]

    for url, is_google in feeds:
        f = feedparser.parse(url, agent="Mozilla/5.0")
        for e in f.entries:
            ts = _entry_time(e)
            if ts and ts < cutoff:
                continue
            title = e.get("title", "").strip()
            source = ""
            if is_google:
                # Google başlıkları "Başlık - Kaynak" biçimindedir
                source = (e.get("source") or {}).get("title", "")
                if source and title.endswith(" - " + source):
                    title = title[: -len(" - " + source)].strip()
                summary = ""
            else:
                source = f.feed.get("title", url)
                summary = _strip_html(e.get("summary", ""))
            out.append(Haber(
                title=title,
                link=e.get("link", ""),
                source=source,
                published=(ts or datetime.now(timezone.utc)).isoformat(),
                summary=summary,
                url="" if is_google else e.get("link", ""),
            ))
    return out


def load_seen() -> dict:
    if SEEN_FILE.exists():
        return json.loads(SEEN_FILE.read_text(encoding="utf-8"))
    return {}


def save_seen(seen: dict) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    # 7 günden eski kayıtları temizle
    limit = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    seen = {k: v for k, v in seen.items() if v.get("at", "") >= limit}
    SEEN_FILE.write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")


def _similar(a: str, b: str) -> bool:
    if SequenceMatcher(None, a, b).ratio() > 0.72:
        return True
    wa, wb = set(a.split()), set(b.split())
    if not wa or not wb:
        return False
    return len(wa & wb) / min(len(wa), len(wb)) > 0.7


def filter_and_dedupe(items: list[Haber], seen: dict) -> list[Haber]:
    seen_titles = [v["norm"] for v in seen.values()]
    kept: list[Haber] = []
    kept_norms: list[str] = []
    # en yeniden en eskiye
    for h in sorted(items, key=lambda x: x.published, reverse=True):
        if not h.title or is_blocked(h.title):
            continue
        if not is_bolge(h.title + " " + h.summary + " " + h.source):
            # Google aramalarından gelen haberlerde başlıkta ilçe adı olmayabilir;
            # bunları tam metin kontrolüne bırakıyoruz.
            if h.url:  # yerel RSS: başlık/özette yoksa ele
                continue
        n = normalize_title(h.title)
        if any(_similar(n, s) for s in seen_titles + kept_norms):
            continue
        kept.append(h)
        kept_norms.append(n)
    return kept


def resolve_and_extract(h: Haber) -> bool:
    """Google linkini çözer, haber metnini çeker. Başarılıysa True."""
    if not h.url:
        try:
            r = gnewsdecoder(h.link, interval=1)
        except Exception:
            return False
        if not (r.get("status") or r.get("success")) or not r.get("decoded_url"):
            return False
        h.url = r["decoded_url"]
    try:
        html = trafilatura.fetch_url(h.url)
        text = trafilatura.extract(html, include_comments=False, include_tables=False) if html else None
    except Exception:
        text = None
    if not text or len(text) < 200:
        return False
    h.text = text[:6000]
    try:
        h.video = haber_videosu(html, h.url) or ""
        h.foto = haber_fotografi(html, h.url) or ""
    except Exception:
        h.video = h.video or ""
    return True


_VIDEO_ADRES = re.compile(
    r"""(?:contentUrl"\s*:\s*"|og:video(?::secure_url|:url)?"\s+content="|<source[^>]+src="|<video[^>]+src="|data-src=")"""
    r"""([^"'\s<>]+?\.(?:mp4|m3u8)(?:\?[^"'\s<>]*)?)""", re.I)


def haber_videosu(html: str, url: str) -> str | None:
    """Haber sayfasındaki videonun doğrudan adresi; sadece config.VIDEO_IZINLI_SITELER için.
    YouTube'a gömülü videolar indirilmez (YouTube kuralları)."""
    from urllib.parse import urljoin, urlparse
    alan = urlparse(url).netloc.lower().removeprefix("www.")
    if not html or alan not in config.VIDEO_IZINLI_SITELER:
        return None
    for m in _VIDEO_ADRES.finditer(html):
        adres = urljoin(url, m.group(1).replace("\\/", "/"))
        if urlparse(adres).scheme in ("http", "https"):
            return adres
    return None


CONTENT_SIM_THRESHOLD = 0.40  # ölçüm: aynı olay 0.49-0.81, farklı haberler <= 0.27


def content_sig(h: Haber) -> set[str]:
    words = re.findall(r"\w+", tr_lower(h.title + " " + h.text[:1500]))
    return {w for w in words if len(w) >= 5}


def _content_similar(a: set[str], b: set[str]) -> bool:
    if not a or not b:
        return False
    return len(a & b) / min(len(a), len(b)) >= CONTENT_SIM_THRESHOLD


def collect(limit: int | None = None, verbose: bool = True, on_filtre=None) -> list[Haber]:
    """on_filtre: metin indirilmeden önce başlık/özet üzerinden uygulanan isteğe bağlı süzgeç (h -> bool)."""
    limit = limit or config.MAX_POSTS_PER_RUN
    seen = load_seen()
    sigs = [set(v["sig"]) for v in seen.values() if v.get("sig")]
    cands = fetch_candidates()
    items = filter_and_dedupe(cands, seen)
    if verbose:
        print(f"{len(cands)} aday haber, filtre/tekrar sonrası {len(items)} haber kaldı.")
    if on_filtre is not None:
        items = [h for h in items if on_filtre(h)]
        if verbose:
            print(f"Ön süzgeçten {len(items)} haber geçti.")

    result: list[Haber] = []
    il_sayac: dict[str, int] = {}
    for h in items:
        if len(result) >= limit:
            break
        if not resolve_and_extract(h):
            if verbose:
                print(f"  - metin alınamadı: {h.title[:70]}")
            continue
        if not is_bolge(h.title + " " + h.text):
            if verbose:
                print(f"  - Bölge ile ilgili değil: {h.title[:70]}")
            continue
        s = content_sig(h)
        if any(_content_similar(s, o) for o in sigs):
            if verbose:
                print(f"  - aynı olay zaten var: {h.title[:70]}")
            continue
        h.il = detect_il(h.title, h.text)
        kota = config.IL_KOTASI.get(h.il)
        if kota is not None and il_sayac.get(h.il, 0) >= kota:
            if verbose:
                print(f"  - {h.il} kotası dolu: {h.title[:70]}")
            continue
        il_sayac[h.il] = il_sayac.get(h.il, 0) + 1
        sigs.append(s)
        if verbose:
            print(f"  + [{h.il}] {h.title[:75]}  [{h.source}]")
        result.append(h)
        time.sleep(0.5)
    return result


def mark_seen(items: list[Haber]) -> None:
    seen = load_seen()
    now = datetime.now(timezone.utc).isoformat()
    for h in items:
        seen[h.id] = {"norm": normalize_title(h.title), "at": now, "title": h.title,
                      "sig": sorted(content_sig(h))}
    save_seen(seen)


if __name__ == "__main__":
    for h in collect(limit=5):
        print(json.dumps(asdict(h), ensure_ascii=False)[:300])


_FOTO_ADRES = re.compile(
    r"""(?:property|name)=["'](?:og:image(?::secure_url)?|twitter:image(?::src)?)["']\s+content=["']([^"']+)["']"""
    r"""|content=["']([^"']+)["']\s+(?:property|name)=["'](?:og:image|twitter:image)["']""", re.I)


def haber_fotografi(html: str, url: str) -> str | None:
    """Haberin ana fotoğrafı (og:image); sadece config.IZINLI_SITELER için. Site logosu/varsayılan görsel elenir."""
    from urllib.parse import urljoin, urlparse
    alan = urlparse(url).netloc.lower().removeprefix("www.")
    if not html or alan not in config.IZINLI_SITELER:
        return None
    for m in _FOTO_ADRES.finditer(html):
        adres = urljoin(url, (m.group(1) or m.group(2)).strip())
        kucuk = adres.lower()
        if urlparse(adres).scheme not in ("http", "https") or any(
                k in kucuk for k in ("logo", "default", "placeholder", "noimage", "no-image", "favicon")):
            continue
        return adres
    return None
