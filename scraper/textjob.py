"""Düz ilan metninden (Resmî Gazete / Kamu İlan kopyası, kurum duyurusu) kural tabanlı ilan çıkarımı.

Metin birden fazla kadroyu kapsayabildiği için sonuçlar temkinlidir: bölüm şartı metinde
açıkça "herhangi bir lisans" değilse ve profil bölümü geçmiyorsa "uymuyor", bilgisayar/bilişim
bölümü genel ifadeyle isteniyorsa "belirsiz" sayılır.
"""
import datetime as dt
import re

from .text import dept_key, fold, lower_tr, parse_range, slug_id

ANY = ["herhangi bir lisans", "lisans programlarinin herhangi", "herhangi bir fakulte", "tum lisans",
       "bolum sarti yok", "bolum sarti aranmaz", "bolum ayrimi yapilmaksizin", "herhangi bir bolum", "4001"]


def _inst(title: str) -> str:
    t = re.split(r"\s+\d[\d.]*\s+(?:sözleşmeli|personel|memur|işçi|kişi|müfettiş|uzman|zabıta|itfaiye|engelli|daimi|sürekli|kadrolu|vergi|mühendis|avukat|denetçi|teknisyen|tekniker)",
                 title, maxsplit=1, flags=re.I)[0]
    t = re.split(r"[,:!]| personel alım", t)[0]
    return t.strip() or title


NUM_DATE = r"(?<!\d)(\d{1,2})[./](\d{1,2})[./](20\d\d)(?!\d)"


def _num_dates(s: str):
    out = []
    for d, m, y in re.findall(NUM_DATE, s):
        try:
            out.append(dt.date(int(y), int(m), int(d)))
        except ValueError:
            pass
    return out


def _end_from_text(text: str, today):
    t = lower_tr(text)
    best = (None, None, None)
    for m in re.finditer(r"(son başvuru[^.\n]{0,80}|başvurular?[^.\n]{0,160}?(?:tarihleri arasında|tarihine kadar|kadar)|başvuru tarihleri?[^.\n]{0,100})", t):
        s, e, h = parse_range(m.group(0), today)
        if e:
            return s, e, h
    # Sayısal tarihler: "başvurular 17/12/2026 tarihinde başlayacak ve 04/01/2027 ... sona erecektir"
    cands = []
    for line in re.split(r"\n|(?<=[a-zçğıöşü)])\.\s", t):
        if "başvuru" not in line:
            continue
        ds = _num_dates(line)
        if not ds:
            continue
        w = 2 if re.search(r"sona er|son başvuru|bitiş|kadar|arasında|başla", line) else 1
        if re.search(r"itiraz|sınav tarihi|sınav yeri|ilan tarihi|mezun|tebliğ|sonuç", line) and w == 1:
            continue
        hm = re.search(r"saat\s*(\d{1,2})[:.](\d{2})", line)
        cands.append((w, ds, hm))
    if cands:
        w, ds, hm = max(cands, key=lambda c: c[0])
        hour = f"{int(hm.group(1)):02d}:{hm.group(2)}" if hm else None
        return (min(ds) if len(ds) > 1 else None), max(ds), hour
    return best


def reqs_from_text(text: str, my_dept: str, level: str) -> dict:
    """İlan metninden öğrenim, bölüm, KPSS ve yaş şartları (tarih aranmaz)."""
    lv = _levels(text)
    reqs = {"education": lv or [level], "dept": dept_from_text(text, my_dept)}
    k = _kpss(text)
    if k:
        reqs["kpss"] = k
    am = re.search(r"(\d{2})\s*\(?[a-zçğıöşü ]*\)?\s*yaşını\s*doldurmamış", lower_tr(text))
    if am:
        reqs["age"] = {"max": int(am.group(1))}
    return reqs


def _kpss(text: str):
    t = lower_tr(text)
    types = re.findall(r"kpss\s*[-–]?\s*p\s?(\d{1,3})\b", t)
    if not types:
        return None
    mins = [int(x) for x in re.findall(r"(?:kpss[^.\n]{0,60}?|en az\s*)(\d{2})\s*(?:ve üzeri|puan|\(|$)", t) if 40 <= int(x) <= 100]
    return {"type": "/".join("P" + x for x in dict.fromkeys(types)), "min": min(mins) if mins else None,
            "years": sorted(set(re.findall(r"(20\d\d)\s*(?:yılı\s*)?kpss", t))), "note": "Metinden okundu; kadroya göre farklı olabilir."}


def _levels(text: str) -> list[str]:
    f = fold(text).replace("onlisans", "on lisans")
    out = []
    if re.search(r"(?<!on )(?<!yuksek )lisans", f):
        out.append("Lisans")
    if "on lisans" in f:
        out.append("Önlisans")
    if "ortaogretim" in f or "lise mezun" in f:
        out.append("Lise")
    return out


def dept_from_text(text: str, my_dept: str) -> dict:
    f = fold(text)
    mine = dept_key(my_dept)
    if any(p in f for p in ANY):
        return {"any": True, "note": "Metinde 'herhangi bir lisans programı' gibi bölüm şartı olmayan kadro var; hangi kadro olduğunu resmî metinden kontrol et."}
    if mine and mine in f:
        return {"list": [my_dept], "note": "Bölümün ilan metninde geçiyor; hangi kadro için olduğunu resmî metinden kontrol et."}
    if re.search(r"(?:bilgisayar|bilisim)(?: \w+)? bolum|(?:bilgisayar|bilisim) ile ilgili|(?:bilgisayar|bilisim) alan", f):
        return {"list": ["Bilgisayar / bilişim bölümleri (genel ifade)"], "unclear": ["bilgisayar", "bilişim"],
                "note": "Bilgisayar/bilişim bölümü genel ifadeyle isteniyor; bölümünün sayılıp sayılmadığını resmî metinden kontrol et."}
    return {"list": ["İlan metnindeki bölümler (bölümün geçmiyor)"], "note": "İlan metninde bölümün ya da 'herhangi bir lisans' ifadesi geçmiyor."}


def parse_text_job(url: str, title: str, text: str, my_dept: str, level: str, today, source_name: str, kadro_hint: str = "") -> dict | None:
    if not title or "2828" in title:
        return None
    lv = _levels(text)
    if level and lv and level not in lv:
        return None
    start, end, hour = _end_from_text(text, today)
    if not end:
        return None
    t = lower_tr(text)
    reqs = {"education": lv or [level], "dept": dept_from_text(text, my_dept)}
    k = _kpss(text)
    if k:
        reqs["kpss"] = k
    am = re.search(r"(\d{2})\s*yaşını\s*doldurmamış", t)
    if am:
        reqs["age"] = {"max": int(am.group(1))}
    cnt = re.search(r"\b(\d{1,4})\s*(?:adet|kişi|personel|memur|sözleşmeli|işçi)", lower_tr(title))
    inst = _inst(title)
    fi, ft = fold(inst), fold(title)
    kadro = kadro_hint or ("Belediye" if "belediye" in fi else "Üniversite" if "universite" in fi else
                           "Uzman yardımcılığı" if "uzman yardimcisi" in ft else "Müfettiş yardımcılığı" if "mufettis yardimcisi" in ft else
                           "4/B sözleşmeli" if "sozlesmeli" in ft else "4/D sürekli işçi" if "isci" in ft else "Memur (kurum sınavı)")
    return {
        "id": slug_id(url) if "/ilan/" in url else re.sub(r"[^a-z0-9]+", "-", fold(title))[:70].strip("-") + "-" + end.strftime("%Y%m%d"),
        "institution": inst, "position": title, "kadro": kadro, "code": "İlanda belirtilmemiş",
        "count": int(cnt.group(1)) if cnt else None, "cities": ["İlanda belirtilmemiş"],
        "startDate": start.isoformat() if start else None, "endDate": end.isoformat(), "endTime": hour,
        "method": "İlanda belirtilmemiş" if "kariyer kapısı" not in t else "Kariyer Kapısı (e-Devlet)",
        "selection": "İlanda belirtilmemiş", "url": url, "reqs": reqs, "history": [], "historyNote": "",
        "otherConditions": [], "documents": [], "dates": [],
        "verifiedFrom": f"{source_name} ilan metninden kurallarla okundu; şartları resmî metinden kontrol et.",
        "sources": [{"name": source_name, "url": url}],
    }
