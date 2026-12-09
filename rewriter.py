"""Yapay zekâ ile haber metnini Instagram paylaşımına dönüştürür (Gemini veya Claude)."""
from __future__ import annotations

import json
import os
from typing import List, Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

import config
from collector import Haber

load_dotenv()


class Paylasim(BaseModel):
    uygun: bool = Field(description="Haber Trakya bölgesi ile ilgili, gerçek bir haber ve paylaşılabilir ise true")
    neden: str = Field(description="uygun=false ise kısa sebep, değilse boş")
    kategori: Literal["asayiş", "kaza", "belediye", "eğitim", "sağlık", "ekonomi", "kültür-sanat",
                      "spor", "hava-afet", "ulaşım", "duyuru", "diğer"]
    acil: bool = Field(description="Haber, kuralda tanımlanan ACİL/ÖNEMLİ haberlerden biriyse true; şüphede false")
    gorsel_basligi: str = Field(description="Görselin üstüne yazılacak kısa başlık, en fazla 70 karakter")
    konum: str = Field(description="Haberin geçtiği yer, 'İlçe, İl' biçiminde (ör. 'Çorlu, Tekirdağ'); "
                                   "ilçe metinde yoksa sadece il. Bilinmiyorsa boş.")
    aciklama: str = Field(description="Instagram açıklaması: 2-4 kısa paragraf, sonunda 'Kaynak: ...' satırı")
    hashtagler: List[str] = Field(description="5-10 hashtag, # işaretiyle")


def _tr_tag(s: str) -> str:
    return "#" + s.replace("İ", "i").replace("I", "ı").lower()


_BOLGE_LISTESI = "\n".join(f"- {il}: {', '.join(ilceler)}" for il, ilceler in config.BOLGE.items())

SYSTEM = f"""Sen "{config.SAYFA_ADI}" adlı, sadece {config.BOLGE_ADI} bölgesinin haberlerini paylaşan bir Instagram haber sayfasının editörüsün.
Bölgedeki iller ve ilçeler:
{_BOLGE_LISTESI}

Sana bir haber kaynağının metni verilecek. Bu haberi kendi cümlelerinle, özgün biçimde yeniden yaz.

KESİN KURALLAR:
1. SADECE verilen metindeki bilgileri kullan. Metinde olmayan hiçbir isim, sayı, tarih, yer veya ayrıntı ekleme. Emin olmadığın bir şeyi yazma.
2. Kaynak metinden cümle kopyalama; anlamı koruyarak yeniden ifade et.
3. Kaza, ölüm, suç, intihar haberlerinde mağdurların ve çocukların tam adını yazma (baş harf veya "bir vatandaş" kullan). Şüphelilerin adını da yazma. Kanlı/korkutucu ayrıntı verme.
4. Siyasi taraf tutma, yorum katma. Sadece haberi aktar.
5. Açıklamanın son satırı: "Kaynak: <kaynak adı>" olsun.
6. acil alanını SADECE şu durumlarda true yap: deprem; büyük yangın; sel, su baskını, fırtına, yoğun kar gibi afetler ve resmi turuncu/kırmızı hava uyarıları; can kaybı olan ya da çok sayıda kişinin yaralandığı kaza ve olaylar; okulların tatil edilmesi veya eğitime ara verilmesi; önemli yol, köprü veya sınır kapısının kapanması, ulaşımın durması; kayıp çocuk/kişi aramaları; halkı doğrudan etkileyen resmi acil duyurular (tahliye, içme suyu uyarısı, geniş çaplı uzun kesinti). Ziyaret, açılış, toplantı, rutin belediye çalışması, planlı kısa kesinti, maddi hasarlı kaza, gözaltı/operasyon haberleri acil DEĞİLDİR. Şüphede kalırsan false.
7. Haber yukarıdaki il ve ilçelerden biriyle doğrudan ilgili değilse (ör. sadece Türkiye geneli bir haberde bölgenin adı geçiyorsa), reklam/tanıtım yazısıysa veya metin bir haber değilse uygun=false yap.

YAZIM TARZI:
{config.YAZIM_TARZI}
Hashtaglere her zaman {config.MARKA_HASHTAG}, {_tr_tag(config.BOLGE_ADI)} ve haberin geçtiği ilin etiketini ekle (ör. #edirne, #kırklareli, #tekirdağ).
İlçe etiketini (ör. #lüleburgaz) SADECE ilçe metinde açıkça yazıyorsa ekle; tahmin etme.
Görsel başlığında ve açıklamanın ilk cümlesinde haberin hangi il/ilçede geçtiği anlaşılsın (bölge geniş olduğu için önemli).
"Olay yerine gelen ekipler", "ilk müdahale" gibi metinde geçmeyen kalıp ifadeleri de ekleme.
"""


def _user_prompt(h: Haber) -> str:
    return (
        f"KAYNAK: {h.source}\n"
        f"BAŞLIK: {h.title}\n"
        f"TAHMİNİ İL (otomatik, yanlış olabilir): {h.il or 'bilinmiyor'}\n"
        f"YAYIN ZAMANI: {h.published}\n\n"
        f"METİN:\n{h.text}"
    )


_gemini_model: str | None = None   # ayardaki model kapatılmışsa bu çalışmada yerine geçen model


def _yedek_gemini_modelleri(client, haric: set[str]) -> list[str]:
    """Google'ın listesindeki standart Flash modelleri, en yeniden eskiye."""
    import re as _re
    adaylar = []
    for m in client.models.list():
        ad = m.name.removeprefix("models/")
        eslesme = _re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-flash", ad)
        if eslesme and ad not in haric and "generateContent" in (m.supported_actions or []):
            adaylar.append((float(eslesme.group(1)), ad))
    return [ad for _, ad in sorted(adaylar, reverse=True)]


def _gemini(system: str, prompt: str, schema, temperature: float):
    global _gemini_model
    from google import genai
    from google.genai import errors, types

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    ayar = types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        response_schema=schema,
        temperature=temperature,
    )
    sira = [_gemini_model or config.GEMINI_MODEL]
    denenen: set[str] = set()
    son_hata = None
    ana_kapali = False
    while sira and len(denenen) < 4:
        model = sira.pop(0)
        denenen.add(model)
        try:
            resp = client.models.generate_content(model=model, contents=prompt, config=ayar)
            break
        except errors.ClientError as e:      # 404: model kapatılmış
            if getattr(e, "code", None) != 404:
                raise
            print(f"  ! '{model}' artık kullanılamıyor; yedek model deneniyor "
                  f"(config.py içindeki GEMINI_MODEL güncellenebilir).")
            son_hata = e
            ana_kapali = True
        except errors.ServerError as e:      # 503: model o an yoğun
            print(f"  ! '{model}' şu an yoğun; başka bir model deneniyor.")
            son_hata = e
        if not sira:
            sira = _yedek_gemini_modelleri(client, denenen)
    else:
        raise son_hata
    if ana_kapali:
        _gemini_model = model   # sonraki haberlerde doğrudan çalışan modeli kullan
    if resp.parsed is not None:
        return resp.parsed
    return schema.model_validate(json.loads(resp.text))


def _claude(system: str, prompt: str, schema):
    import anthropic

    client = anthropic.Anthropic()
    resp = client.messages.parse(
        model=config.CLAUDE_MODEL,
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        output_format=schema,
    )
    if resp.stop_reason == "refusal":
        return None
    return resp.parsed_output


def _uret(system: str, prompt: str, schema, temperature: float = 0.7):
    if config.AI_PROVIDER == "claude":
        return _claude(system, prompt, schema)
    return _gemini(system, prompt, schema, temperature)


_REDDEDILDI = Paylasim(uygun=False, neden="model reddetti", kategori="diğer", acil=False,
                       gorsel_basligi="", konum="", aciklama="", hashtagler=[])


def rewrite(h: Haber, duzeltme: str = "") -> Paylasim:
    prompt = _user_prompt(h)
    if duzeltme:
        prompt += ("\n\nÖNCEKİ DENEMENDE ŞU HATALAR BULUNDU, BUNLARI İÇERMEYEN YENİ BİR METİN YAZ:\n" + duzeltme)
    return _uret(SYSTEM, prompt, Paylasim) or _REDDEDILDI


# ---------------------------------------------------------------------------
# DOĞRULUK KONTROLÜ
# ---------------------------------------------------------------------------
class Dogrulama(BaseModel):
    gecti: bool = Field(description="Paylaşımdaki her bilgi kaynak metinde varsa true")
    sorunlar: List[str] = Field(description="Kaynakta olmayan veya kaynakla çelişen her bilgi için kısa bir madde; "
                                            "sorun yoksa boş liste")


DOGRULAMA_SYSTEM = """Sen bir haber doğrulama editörüsün. Sana bir KAYNAK HABER ve ondan yazılmış bir INSTAGRAM PAYLAŞIMI verilecek.
Paylaşımdaki (görsel başlığı, konum, açıklama, hashtagler) HER bilgiyi kaynakla karşılaştır.

Şunlar SORUNDUR:
- Kaynakta geçmeyen isim, kurum, sayı, tarih, saat, yer, ilçe (hashtaglerdeki ilçeler dahil).
- Kaynakla çelişen veya anlamı değiştiren ifadeler (ör. "yaralandı" yerine "hayatını kaybetti", "gözaltı" yerine "tutuklama").
- Kaynakta olmayan olay ayrıntıları (ör. "olay yerine gelen ekipler", "ilk müdahalenin ardından" kaynakta yoksa).
- Mağdur, çocuk veya şüphelinin tam adının yazılması.

Şunlar sorun DEĞİLDİR:
- Aynı bilginin farklı kelimelerle anlatılması.
- Genel iyi dilekler ("geçmiş olsun", "şifalar diliyoruz"), emojiler, #trakya #trakyaanlık gibi genel etiketler, il etiketi.
- "Kaynak: ..." satırı.

Küçük üslup farkları için gecti=false yapma; sadece gerçek bilgi hatalarını yaz."""


def verify(h: Haber, p: Paylasim) -> Dogrulama:
    prompt = (
        f"KAYNAK HABER\nBAŞLIK: {h.title}\nKAYNAK: {h.source}\nMETİN:\n{h.text}\n\n"
        f"INSTAGRAM PAYLAŞIMI\nGörsel başlığı: {p.gorsel_basligi}\nKonum: {p.konum}\n"
        f"Açıklama:\n{p.aciklama}\nHashtagler: {' '.join(p.hashtagler)}"
    )
    sonuc = _uret(DOGRULAMA_SYSTEM, prompt, Dogrulama, temperature=0.0)
    return sonuc or Dogrulama(gecti=False, sorunlar=["doğrulama modeli yanıt vermedi"])


def yaz_ve_dogrula(h: Haber, deneme: int = 2) -> tuple[Paylasim, Dogrulama | None]:
    """Haberi yazar, kaynağa göre kontrol eder; hata varsa bir kez düzelttirir.
    Kontrolü geçemeyen paylaşım uygun=False olarak döner ve paylaşılmaz."""
    duzeltme = ""
    dog = None
    for _ in range(deneme):
        p = rewrite(h, duzeltme)
        if not p.uygun:
            return p, None
        dog = verify(h, p)
        if dog.gecti:
            return p, dog
        duzeltme = "\n".join(f"- {s}" for s in dog.sorunlar)
    p.uygun = False
    p.neden = "doğruluk kontrolünü geçemedi: " + "; ".join(dog.sorunlar if dog else [])
    return p, dog
