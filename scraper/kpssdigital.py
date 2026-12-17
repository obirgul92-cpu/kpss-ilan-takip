"""kpss.digital: açık/yakında açılacak ilan listesi ve ilan ayrıntıları.

Sitedeki her ilan sayfası Kamu İlan Portalı'ndaki resmî metnin özetidir; sayfada resmî
metne bağlantı da bulunur. Ayrıştırma yapıya değil, görünen etiketlere dayanır
("Kontenjan", "Başvuru tarihleri", "KPSS şartı" ...), böylece küçük tasarım
değişikliklerinde bozulmaz.
"""
import html as htmlmod
import re

from .text import clean, dept_key, fold, lower_tr, parse_range, slug_id, strip_noise, to_lines

BASE = "https://kpss.digital"
LIST_URLS = {
    "Lisans": BASE + "/kadro-bulucu/lisans-mezunu/",
    "Önlisans": BASE + "/kadro-bulucu/onlisans-mezunu/",
    "Lise": BASE + "/kadro-bulucu/lise-mezunu/",
}
LINK_RE = re.compile(r'href="((?:https://kpss\.digital)?/kadro-bulucu/ilan/[a-z0-9-]+/?)"')
LABELS = ["Kontenjan", "Başvuru tarihleri", "Başvuru yolu", "Statü", "Öğrenim", "KPSS şartı",
          "Seçme yöntemi", "Sınav", "Görev yeri", "Yaş sınırı", "Yaş şartı", "Dil şartı", "Deneyim"]
ANY_PATTERNS = ["herhangi bir lisans", "lisans programlarinin herhangi", "herhangi bir lisans programi",
                "tum lisans", "herhangi bir fakulte", "bolum sarti yok",
                "bolum sarti aranmaz", "bolum ayrimi", "4001"]


def list_links(page_html: str) -> list[str]:
    """Liste sayfasındaki açık/yakında açılacak ilan bağlantıları (kapananlar hariç)."""
    h = page_html
    cut = re.search(r"<h[1-6][^>]*>\s*Başvurusu kapanan", h) or re.search(r'id="kapanan-ilanlar"', h)
    if cut:
        h = h[:cut.start()]
    out = []
    for m in LINK_RE.finditer(h):
        u = m.group(1)
        if u.startswith("/"):
            u = BASE + u
        if not u.endswith("/"):
            u += "/"
        if u not in out:
            out.append(u)
    return out


def _labels(lines: list[str]) -> dict:
    found = {}
    for i, line in enumerate(lines):
        for lab in LABELS:
            if lab in found:
                continue
            if line == lab or line == lab + ":" or line.startswith(lab + ":") or line.startswith(lab + " |") or (line.startswith(lab + " ") and len(line) > len(lab) + 1 and lab != "Sınav"):
                rest = line[len(lab):].lstrip(" :|").strip()
                if not rest and i + 1 < len(lines):
                    rest = lines[i + 1]
                if rest:
                    found[lab] = rest
    return found


def _tables(h: str) -> list[list[list[str]]]:
    tabs = []
    for t in re.findall(r"<table\b.*?</table>", h, flags=re.S | re.I):
        rows = []
        for tr in re.findall(r"<tr\b.*?</tr>", t, flags=re.S | re.I):
            cells = [clean(c) for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr, flags=re.S | re.I)]
            if cells:
                rows.append(cells)
        if rows:
            tabs.append(rows)
    return tabs


def _section(lines: list[str], heading: str, stop_words: list[str]) -> list[str]:
    out, on = [], False
    for line in lines:
        if not on and heading.lower() in line.lower() and len(line) < 80:
            on = True
            continue
        if on:
            if any(w.lower() in line.lower() for w in stop_words) and len(line) < 80:
                break
            out.append(line)
    return out


def _link(h: str, text: str) -> str:
    for m in re.finditer(r'<a\b[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', h, flags=re.S | re.I):
        if text.lower() in clean(m.group(2)).lower():
            return htmlmod.unescape(m.group(1))
    return ""


def _kadro(statu: str, inst: str, title: str) -> str:
    s, i, t = fold(statu), fold(inst), fold(title)
    if "uzman yardimcisi" in t:
        return "Uzman yardımcılığı"
    if "mufettis yardimcisi" in t or "denetci yardimcisi" in t:
        return "Müfettiş yardımcılığı"
    if "4 b" in s or "sozlesmeli" in s:
        return "Üniversite" if "universite" in i else "4/B sözleşmeli"
    if "isci" in s or "4 d" in s:
        if any(k in i for k in ("a s", "anonim", "petrol", "tcdd", "boru hatlari", "eti maden", "kömür", "komur")):
            return "KİT"
        return "4/D sürekli işçi"
    if "belediye" in i:
        return "Belediye"
    if "universite" in i:
        return "Üniversite"
    if "kalkinma ajansi" in i:
        return "Kalkınma ajansı"
    if "memur" in s or "4 a" in s:
        return "Memur (kurum sınavı)"
    return "Diğer"


def _education(val: str) -> list[str]:
    v = fold(val)
    out = []
    if "yuksek lisans" in v:
        out.append("Yüksek Lisans")
    if re.search(r"(?<!yuksek )\blisans\b", v.replace("on lisans", "").replace("onlisans", "")):
        out.append("Lisans")
    if "on lisans" in v or "onlisans" in v:
        out.append("Önlisans")
    if "ortaogretim" in v or "lise" in v:
        out.append("Lise")
    return out or ["Lisans"]


def _dept(rows: list[dict], my_dept: str) -> dict:
    """Pozisyon satırlarından bölüm şartı. En iyi eşleşen satır seçilir."""
    mine = dept_key(my_dept)
    if not rows:
        return {"unknown": True, "note": "Bölüm bilgisi okunamadı; resmî ilan metnine bak."}
    best, best_rank = None, -1
    for r in rows:
        f = fold(r.get("nitelik", ""))
        if any(p in f for p in ANY_PATTERNS):
            rank = 3
        elif mine and mine in f:
            rank = 3
        elif re.search(r"(?:bilgisayar|bilisim)(?: \w+)? bolum|(?:bilgisayar|bilisim) ile ilgili|(?:bilgisayar|bilisim) alan", f) or (("bilgisayar" in f or "bilisim" in f) and "muhendis" not in f):
            rank = 1
        else:
            rank = 0
        if rank > best_rank:
            best, best_rank = r, rank
    txt = (best.get("nitelik") or "").strip()
    short = txt if len(txt) <= 420 else txt[:417] + "…"
    f = fold(txt)
    if any(p in f for p in ANY_PATTERNS):
        return {"any": True, "note": f"{best.get('unvan', '')}: {short}".strip(": ")}
    d = {"list": [short or "—"], "note": f"Pozisyon: {best.get('unvan', '—')}"}
    if best_rank == 1:
        d["unclear"] = ["bilgisayar", "bilişim"]
        d["note"] += " · Bilgisayar/bilişim alanı istiyor; bölümünün sayılıp sayılmadığını resmî metinden kontrol et."
    if not txt:
        return {"unknown": True, "note": "Aranan nitelik boş; resmî ilan metnine bak."}
    return d


def _positions(tabs, level_pref: str) -> list[dict]:
    for t in tabs:
        head = [fold(c) for c in t[0]]
        if not any("unvan" in c for c in head) or not any("nitelik" in c for c in head):
            continue
        idx = {k: next((i for i, c in enumerate(head) if k in c), None) for k in ("unvan", "adet", "ogrenim", "kpss", "nitelik")}
        rows = []
        for r in t[1:]:
            g = lambda k: r[idx[k]] if idx[k] is not None and idx[k] < len(r) else ""
            rows.append({"unvan": g("unvan"), "adet": g("adet"), "ogrenim": g("ogrenim"), "kpss": g("kpss"), "nitelik": g("nitelik")})
        def lvl_of(o: str) -> str:
            f = fold(o).replace("onlisans", "on lisans")
            if level_pref == "Lisans":
                return "lisans" in f.replace("on lisans", "")
            if level_pref == "Önlisans":
                return "on lisans" in f
            if level_pref == "Lise":
                return "lise" in f or "ortaogretim" in f
            return fold(level_pref) in f
        pref = [r for r in rows if lvl_of(r["ogrenim"]) or (level_pref == "Lisans" and lvl_of(r["kpss"] + " " + r["nitelik"]))]
        return pref or rows
    return []


def _history(tabs) -> list[dict]:
    for t in tabs:
        head = [fold(c) for c in t[0]]
        if not (any("donem" in c for c in head) and any("en dusuk" in c for c in head)):
            continue
        ix = lambda k: next((i for i, c in enumerate(head) if k in c), None)
        i_d, i_l, i_k, i_min, i_med, i_max = ix("donem"), ix("duzey"), ix("kadro"), ix("en dusuk"), ix("ortanca"), ix("en yuksek")
        num = lambda s: float(s.replace(",", ".")) if re.fullmatch(r"\d+(?:[.,]\d+)?", (s or "").strip()) else None
        out = []
        for r in t[1:]:
            get = lambda i: r[i] if i is not None and i < len(r) else ""
            lvl = fold(get(i_l))
            if lvl and "lisans" not in lvl:
                continue
            if lvl and "on lisans" in lvl:
                continue
            out.append({"label": " · ".join(x for x in [get(i_d), get(i_k)] if x),
                        "min": num(get(i_min)), "median": num(get(i_med)), "max": num(get(i_max))})
        return [h for h in out if h["min"] is not None][-4:]
    return []


def parse_detail(url: str, page_html: str, my_dept: str = "", level: str = "Lisans", today=None) -> dict | None:
    h = strip_noise(page_html)
    m = re.search(r"<h1\b[^>]*>(.*?)</h1>", h, flags=re.S | re.I)
    title = clean(m.group(1)) if m else ""
    if not title or "2828" in title:   # 2828 sayılı Kanun kurası yalnızca hak sahiplerine açık
        return None
    if ":" in title:
        inst, pos = [x.strip() for x in title.split(":", 1)]
    else:
        inst, pos = title, title
    lines = to_lines(h)
    lab = _labels(lines)
    start, end, hour = parse_range(lab.get("Başvuru tarihleri", ""), today)
    if not end:
        # Kart satırı gibi yerlerde geçen ilk tarih aralığını dene
        for line in lines[:80]:
            s2, e2, h2 = parse_range(line, today)
            if e2 and s2:
                start, end, hour = s2, e2, h2
                break
    kp = lab.get("KPSS şartı", "")
    kpf = lower_tr(kp)
    reqs = {"education": _education(lab.get("Öğrenim", level))}
    if kp and "yok" not in kpf:
        types = re.findall(r"\bP\s?(\d{1,3})\b", kp, flags=re.I)
        mn = re.search(r"en az\s*(\d{2,3}(?:[.,]\d+)?)", kpf)
        yrs = re.findall(r"20\d\d", kpf)
        reqs["kpss"] = {"type": "/".join("P" + t for t in dict.fromkeys(types)) or "KPSS",
                        "min": float(mn.group(1).replace(",", ".")) if mn else None,
                        "years": sorted(set(yrs)), "note": kp}
        if reqs["kpss"]["min"] is not None and reqs["kpss"]["min"].is_integer():
            reqs["kpss"]["min"] = int(reqs["kpss"]["min"])
    tabs = _tables(h)
    rows = _positions(tabs, level)
    reqs["dept"] = _dept(rows, my_dept)
    allt = lower_tr(" ".join(lines))
    sel_txt = lower_tr(" ".join(r.get("nitelik", "") for r in rows)) + " " + lower_tr(" ".join(lab.values()))
    dm = re.search(r"(?:yds|e-yds|yökdil|dil puanı|yabancı dil)[^.\d]{0,40}?(\d{2,3})\s*(?:\+|puan)", sel_txt)
    if dm:
        reqs["yds"] = {"min": int(dm.group(1)), "lang": "YDS / e-YDS / YÖKDİL"}
    am = re.search(r"(\d{2})\s*yaşını\s*doldurmamış", allt)
    if am:
        reqs["age"] = {"max": int(am.group(1)), "note": "İlandaki yaş sınırı (tarih itibarıyla resmî metne bak)"}
    em = re.search(r"en az\s*(\d{1,2})\s*yıl\s*(?:mesleki\s*)?(?:deneyim|tecrübe|iş deneyimi)", sel_txt)
    if em:
        reqs["experience"] = {"years": int(em.group(1))}
    lm = re.search(r"\(?\b([a-e]\d?)\)?\s*sınıfı\s*sürücü", sel_txt)
    if lm:
        reqs["license"] = {"cls": lm.group(1).upper()}
    if "askerlik" in allt:
        reqs["military"] = {"accept": ["Yapıldı", "Muaf", "Tecilli"]}
    count = None
    cm = re.search(r"(\d+)", lab.get("Kontenjan", "").replace(".", ""))
    if cm:
        count = int(cm.group(1))
    cities = [c.strip() for c in re.split(r",|\bve\b", lab.get("Görev yeri", "")) if c.strip()][:8]
    cond = _section(lines, "Öne çıkan şartlar", ["Başvuru nasıl yapılır", "geçmiş atama puanları", "KPSS puanını kontrol", "Sık sorulan"])
    official = _link(h, "Resmî ilan metni") or _link(h, "Resmi ilan metni") or _link(h, "Kamu İlan Portalı")
    sources = [{"name": "kpss.digital özeti", "url": url}]
    kip = _link(h, "Kamu İlan Portalı")
    if kip and kip != official:
        sources.append({"name": "Kamu İlan Portalı", "url": kip})
    posline = "; ".join(f"{r['unvan']} ({r['adet']})" for r in rows if r.get("unvan"))[:300]
    return {
        "id": slug_id(url), "institution": inst, "position": pos,
        "kadro": _kadro(lab.get("Statü", ""), inst, title),
        "code": "İlanda belirtilmemiş", "count": count, "cities": cities or ["İlanda belirtilmemiş"],
        "startDate": start.isoformat() if start else None, "endDate": end.isoformat() if end else None,
        "endTime": hour, "method": lab.get("Başvuru yolu", "İlanda belirtilmemiş"),
        "selection": lab.get("Seçme yöntemi", "İlanda belirtilmemiş"),
        "url": official or url, "reqs": reqs, "history": _history(tabs),
        "historyNote": "Geçmiş atama puanları kpss.digital'den; bu ilanın şartı değildir, fikir verir." if _history(tabs) else "",
        "otherConditions": ([f"Kadrolar: {posline}"] if posline else []) + cond[:10] + ([f"Sınav: {lab['Sınav']}"] if lab.get("Sınav") else []),
        "documents": [], "dates": [],
        "verifiedFrom": "kpss.digital özeti (Kamu İlan Portalı kaynaklı). Başvurmadan önce resmî metni oku.",
        "sources": sources, "status_text": lab.get("Statü", ""),
    }
