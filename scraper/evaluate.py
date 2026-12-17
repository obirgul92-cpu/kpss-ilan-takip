"""Profil ile ilan şartlarını karşılaştırır (uygulamadaki mantığın Python karşılığı)."""
import datetime as dt

from .text import dept_key, fold


def _score(p: dict, k: dict):
    rows = [r for r in p.get("kpss", []) if r.get("type") and r["type"] in (k.get("type") or "").split("/")
            and (not k.get("years") or str(r.get("year")) in [str(y) for y in k["years"]])]
    return max((float(r.get("score") or 0) for r in rows), default=None)


def _age(birth: str, at: dt.date):
    try:
        b = dt.date.fromisoformat(birth)
    except (TypeError, ValueError):
        return None
    return at.year - b.year - ((at.month, at.day) < (b.month, b.day))


def evaluate(job: dict, p: dict, today: dt.date) -> tuple[str, list[str], str]:
    """(etiket: full/part/no, kısa nedenler, bölüm kategorisi)"""
    R = job.get("reqs") or {}
    st, why = [], []

    def add(s, w=""):
        st.append(s)
        if s != "ok" and w:
            why.append(("✕ " if s == "no" else "? ") + w)

    if R.get("education") and p.get("level"):
        add("ok" if p["level"] in R["education"] else "no", "öğrenim düzeyi")
    D = R.get("dept")
    cat = "Herhangi bir lisans"
    if D:
        mine = dept_key(p.get("dept", ""))
        if D.get("any"):
            add("ok")
        elif D.get("unknown"):
            add("unk", "bölüm okunamadı")
            cat = "Bölüm belirsiz"
        else:
            hit = any(mine and (mine in fold(x) or fold(x) in mine) for x in D.get("list", []))
            amb = any(fold(t) and fold(t) in mine for t in D.get("unclear", []))
            if hit:
                add("ok"); cat = "Bölümüme uygun"
            elif amb:
                add("unk", "bölüm belirsiz"); cat = "Bölüm belirsiz"
            else:
                add("no", "bölüm uymuyor"); cat = "Bölüm uymuyor"
    k = R.get("kpss")
    if k:
        sc = _score(p, k)
        if k.get("unknown"):
            add("unk", "puan şartı kesinleşmedi")
        elif sc is None:
            add("no", f"{k.get('type')} puanın yok")
        elif k.get("min") is not None and sc < float(k["min"]):
            add("no", f"{k.get('type')} ≥ {k['min']} isteniyor (sen {sc:g})")
        else:
            add("ok")
    a = R.get("age")
    if a and a.get("max") is not None:
        end = dt.date.fromisoformat(job["endDate"]) if job.get("endDate") else today
        ag = _age(p.get("birth"), end)
        if ag is not None and ag >= a["max"]:
            add("no", f"yaş sınırı {a['max']}")
    y = R.get("yds")
    if y:
        mine = float((p.get("yds") or {}).get("score") or 0)
        add("ok" if mine >= y["min"] else "no", f"dil puanı ≥ {y['min']}")
    e = R.get("experience")
    if e:
        add("ok" if float(p.get("expYears") or 0) >= e["years"] else "no", f"{e['years']} yıl deneyim")
    L = R.get("license")
    if L:
        add("ok" if L["cls"].upper() in (p.get("license") or "").upper() else "no", f"{L['cls']} sınıfı ehliyet")
    for x in R.get("extra", []):
        add(x.get("st", "unk"), x.get("label", ""))
    lab = "no" if "no" in st else "part" if "unk" in st else "full"
    return lab, why, cat
