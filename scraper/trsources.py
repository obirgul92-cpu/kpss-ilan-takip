"""Bilgisayardaki Türkiye taramasının (kpss-tr-tarayici) gönderdiği data/tr_ilanlar.json'u ilanlara katar.

Kaynaklar: Kamu İlan Portalı, İŞKUR kamu memur ilanları, ilan.gov.tr Kamu Personel Alım ve Sınavları.
Aynı ilan başka kaynakta zaten varsa yeni kayıt açılmaz, yalnızca resmî bağlantı eklenir.
"""
import datetime as dt
import re

from .text import fold, lower_tr
from .textjob import _levels, parse_text_job, reqs_from_text

NAMES = {"kamuilan": "Kamu İlan Portalı", "iskur": "İŞKUR", "ilangov": "ilan.gov.tr",
         "kariyerkapisi": "Kariyer Kapısı", "yerel": "Yerel Yönetimler"}
STOP = {"t", "c", "tc", "baskanligi", "baskanlik", "genel", "mudurlugu", "bakanligi", "rektorlugu", "universitesi",
        "cumhurbaskanligi", "ve", "ile", "ilan", "ilani", "alim", "alimi", "personel", "sozlesmeli", "sinav",
        "sinavi", "kurumu", "isletmesi", "anonim", "ortakligi", "mudurlugunden", "a", "s", "alacak", "alinacaktir",
        "alicak", "kisilik", "adet", "duyuru", "duyurusu", "hakkinda", "giris", "mezunu", "baskanligindan",
        "bakanligindan", "mudurlugunden", "rektorlugunden", "iki", "uc", "dort", "bes", "on", "belediye", "belediyesi",
        "baskanligina", "il", "ili", "ilce"}


def _tokens(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", fold(s)) if w not in STOP and len(w) > 1 and not w.isdigit()]


def _stems(words) -> set[str]:
    return {w[:5] for w in words}


def find_twin(jobs: dict, inst: str, title: str, end: str | None):
    """Aynı ilanı bulur: bitiş tarihi ±1 gün, kurum adının en az iki kelimesi (kök olarak) öbür kayıtta geçiyor.
    Aynı kurumun aynı günlerde biten birden çok ilanı varsa başlıktaki unvana en çok benzeyen seçilir."""
    if not end:
        return None
    e = dt.date.fromisoformat(end)
    head = _tokens(inst)[:4] if inst else _tokens(title)[:3]
    if not head:
        return None
    need = min(2, len(head))
    hs = _stems(head)
    ts = _stems(w for w in _tokens(title) if w[:5] not in hs)
    cands = []
    for j in jobs.values():
        if not j.get("endDate") or abs((dt.date.fromisoformat(j["endDate"]) - e).days) > 1:
            continue
        other = _stems(_tokens(j.get("institution", "") + " " + j.get("position", "")))
        n_need = min(need, max(1, len(_tokens(j.get("institution", "")))))
        if len(hs & other) >= n_need:
            o_title = _stems(_tokens(j.get("position", ""))) - _stems(_tokens(j.get("institution", "")))
            if ts and o_title and not (ts & other):
                continue  # ikisinde de unvan var ve hiç örtüşmüyor: aynı kurumun başka ilanı
            cands.append((len(ts & other), j))
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0][1]
    cands.sort(key=lambda c: -c[0])
    if cands[0][0] > 0 and cands[0][0] > cands[1][0]:
        return cands[0][1]
    return None


def _only_onlisans(s: str) -> bool:
    f = fold(s).replace("onlisans", "on lisans")
    return ("on lisans" in f or "ortaogretim" in f or "lise mezun" in f) and not re.search(r"(?<!on )lisans", f)


def tr_title(s: str) -> str:
    """BÜYÜK HARFLİ kurum adını Türkçe kurallarla düzeltir (İ→i, I→ı)."""
    if not s or not s.isupper():
        return s
    small = {"ve", "ile", "için", "veya"}
    out = []
    for i, w in enumerate(lower_tr(s).split()):
        if i and w in small:
            out.append(w)
        else:
            if "." in w and len(w) <= 6:
                out.append(w.replace("i", "İ").replace("ı", "I").upper())   # T.C.
            else:
                out.append((w[0].replace("i", "İ").replace("ı", "I").upper() if w[0] in "iı" else w[0].upper()) + w[1:])
    return " ".join(out)


def tr_sentence(s: str) -> str:
    if not s or not s.isupper():
        return s
    w = lower_tr(s)
    return (w[0].replace("i", "İ").replace("ı", "I").upper() if w[0] in "iı" else w[0].upper()) + w[1:]


def _iskur_inst(title: str) -> str:
    b = re.search(r"^(.*?\bbelediye(?:si|\s+başkanlığı)?)\b", title, re.I)
    if b:
        return b.group(1)
    m = re.split(r"\s+(?:sözleşmeli|proje|personel|müfettiş|uzman|alan uzmanı|muhasebeci|stajyer|devlet|rekabet|kültür ve turizm uzman|tarım ve orman uzman|vergi)\b",
                 title, maxsplit=1, flags=re.I)
    return m[0].strip() or title


# Yeni başvuru ilanı olmayan ya da lisans mezununa uygun olmayan duyurular
SKIP_RE = re.compile(r"iptal|düzeltme|duzeltme|öğretim üyesi|ogretim uyesi|öğretim elemanı|ogretim elemani|öğretim görevlisi|"
                     r"araştırma görevlisi|sonuç|sonuc|süre uzatım|sure uzatim|sözlü sınav|sozlu sinav|yazılı sınav sonu|"
                     r"kura |kurası|nihai|kesin liste|aday listesi|değerlendirme|tercih ilanı", re.I)


def merge(jobs: dict, data: dict, my_dept: str, level: str, today: dt.date) -> dict:
    stats = {k: {"items": 0, "new": 0, "duplicate": 0, "skipped": 0, "thin": 0} for k in NAMES}
    # Önce tam metni olanlar: yalnızca listeden gelenler onlarla eşleşip tekrar kayıt açmasın.
    for it in sorted(data.get("items", []), key=lambda x: 0 if (x.get("text") or "").strip() else 1):
        src = it.get("src")
        if src not in NAMES:
            continue
        s = stats[src]
        inst = (it.get("inst") or "").strip()
        title = " ".join((it.get("title") or "").split())
        title = re.sub(r"^\([^)]*\)\s*", "", title)                      # "(bugün sona eriyor) ..."
        title = re.sub(r"\s*\(\s*\d{1,2}\s+\w+\s*-\s*\d{1,2}\s+\w+\s*\)\s*$", "", title)  # "( 3 Aralık - 17 Aralık)"
        if SKIP_RE.search(lower_tr(title)) or SKIP_RE.search(title):
            stats[src]["items"] += 1
            stats[src]["skipped"] += 1
            continue
        s["items"] += 1
        if src == "iskur" and not inst:
            inst = _iskur_inst(title)
        text = (it.get("text") or "").replace("\xa0", " ")
        name = NAMES[src]
        url = it.get("url") or ""

        job = None
        if text and level and _levels(text) and level not in _levels(text):
            s["skipped"] += 1
            continue
        if text:
            body = text
            # Sayfa menüsünü atla: başlığın geçtiği yerden başla.
            i = body.find(title[:30]) if title else -1
            if i > 0:
                body = body[i:]
            job = parse_text_job(url, f"{inst} {title}".strip(), body, my_dept, level, today, name)
            if job:
                job["institution"] = tr_title(inst)
                job["position"] = tr_sentence(title)
                if it.get("end") and job.get("endDate") != it["end"]:
                    job["endDate"] = it["end"]
                    if it.get("start"):
                        job["startDate"] = it["start"]
        end = (job or {}).get("endDate") or it.get("end")
        if not end:
            s["skipped"] += 1
            continue
        if dt.date.fromisoformat(end) < today:
            s["skipped"] += 1
            continue
        if _only_onlisans(title) and level == "Lisans":
            s["skipped"] += 1
            continue

        twin = find_twin(jobs, inst, title, end)
        link = it.get("pdf") or url
        if twin:
            s["duplicate"] += 1
            srcs = twin.setdefault("sources", [])
            if not any(x.get("name", "").startswith(name) for x in srcs):
                srcs.append({"name": f"{name} (resmî)", "url": link})
            continue

        if not job and len(text.strip()) > 300:
            # Metin var ama tarih metinden okunamadı: tarih listeden, şartlar metinden.
            job = {
                "institution": tr_title(inst), "position": tr_sentence(title),
                "kadro": "4/B sözleşmeli" if "sözleşmeli" in lower_tr(title + " " + text[:3000]) else "Memur (kurum sınavı)",
                "code": "İlanda belirtilmemiş", "count": None, "cities": it.get("cities") or ["İlanda belirtilmemiş"],
                "startDate": it.get("start"), "endDate": end, "endTime": it.get("endTime"),
                "method": "Kariyer Kapısı (e-Devlet)" if "kariyer kapısı" in lower_tr(text) else "İlanda belirtilmemiş",
                "selection": "İlanda belirtilmemiş", "reqs": reqs_from_text(text, my_dept, level),
                "history": [], "historyNote": "", "otherConditions": [], "documents": [], "dates": [],
                "verifiedFrom": f"{name} ilan metninden kurallarla okundu; şartları resmî metinden kontrol et.",
            }
            m = re.match(r"\s*(\d{1,4})\b", title)
            if m:
                job["count"] = int(m.group(1))
        if not job:
            # Ayrıntı metni yok: tarih ve başlıkla temkinli kayıt; şartlar resmî metinden kontrol edilecek.
            job = {
                "institution": tr_title(inst),
                "position": tr_sentence(title),
                "kadro": "4/B sözleşmeli" if "sözleşmeli" in lower_tr(title) else "Memur (kurum sınavı)",
                "code": "İlanda belirtilmemiş", "count": None, "cities": it.get("cities") or ["İlanda belirtilmemiş"],
                "startDate": it.get("start"), "endDate": end, "endTime": it.get("endTime"),
                "method": "İlanda belirtilmemiş", "selection": "İlanda belirtilmemiş",
                "reqs": {"education": [level], "dept": {"unknown": True, "note": "Şartlar okunamadı; bölüm ve puan şartını resmî ilandan kontrol et."}},
                "history": [], "historyNote": "", "otherConditions": [], "documents": [], "dates": [],
                "verifiedFrom": f"{name} listesinden alındı; ayrıntılı şartlar için resmî ilanı aç.",
                "thin": True,
            }
            s["thin"] += 1
            m = re.match(r"\s*(\d{1,4})\b", title)
            if m:
                job["count"] = int(m.group(1))
        job["url"] = link
        job["sources"] = [{"name": f"{name} (resmî)", "url": link}]
        if it.get("endTime") and not job.get("endTime"):
            job["endTime"] = it["endTime"]
        if it.get("cities") and job.get("cities") == ["İlanda belirtilmemiş"]:
            job["cities"] = it["cities"]
        job["id"] = f"{src}-" + re.sub(r"[^a-z0-9]+", "-", fold(f"{inst} {title}"))[:60].strip("-") + "-" + end.replace("-", "")
        jobs[job["id"]] = job
        s["new"] += 1
    return stats
