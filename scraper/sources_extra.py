"""Ek kaynaklar: memurlar.net ilan metinleri, ÖSYM KPSS duyuruları, Resmî Gazete çeşitli ilanlar,
haber akışları (işinolsa, memuralim)."""
import datetime as dt
import html as htmlmod
import re
from email.utils import parsedate_to_datetime

from . import fetch
from .text import clean, dept_key, fold, lower_tr, parse_range, to_lines
from .textjob import ANY, parse_text_job

MEMURLAR_HOME = "https://ilan.memurlar.net/"
OSYM_KPSS = "https://www.osym.gov.tr/SinavGrubu/Index/3"
RG_HOME = "https://www.resmigazete.gov.tr/"
FEEDS = {"işinolsa": "https://www.isinolsa.com/feed/", "memuralim": "https://memuralim.com.tr/feed/"}
JOB_WORDS = re.compile(r"alım|alacak|alımı|personel|memur|kadro|istihdam|sözleşmeli|işçi|zabıta|uzman yardımcısı|müfettiş", re.I)


# ---------- memurlar.net ----------
def memurlar_links(h: str) -> list[str]:
    out = []
    for u in re.findall(r'href="((?:https?:)?//ilan\.memurlar\.net/ilan/\d+/[a-z0-9-]+\.html)"', h):
        u = "https:" + u if u.startswith("//") else u
        if u not in out:
            out.append(u)
    return out


def memurlar_detail(url: str, h: str, my_dept: str, level: str, today):
    m = re.search(r"<h1\b[^>]*>(.*?)</h1>", h, flags=re.S | re.I)
    title = clean(m.group(1)) if m else ""
    if not title:
        return None
    lines = to_lines(h)
    i = next((k for k, l in enumerate(lines) if l == title), 0)
    j = next((k for k, l in enumerate(lines) if k > i and (l.startswith("4/B İlanları") or l.startswith("İlgili Haberler") or l.startswith("Yorumlar"))), len(lines))
    body = "\n".join(lines[i:j])
    job = parse_text_job(url, title, body, my_dept, level, today, "memurlar.net (Resmî Gazete / Kamu İlan metni)")
    if job:
        n = re.search(r"/ilan/(\d+)/", url)
        job["id"] = "memurlar-" + (n.group(1) if n else job["id"])
    return job


# ---------- ÖSYM ----------
def osym_kpss(h: str) -> list[dict]:
    out = []
    for href, t in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', h, flags=re.S | re.I):
        t = clean(t)
        f = fold(t)
        if "kpss" not in f or len(t) < 20:
            continue
        if not any(w in f for w in ("tercih", "kilavuz", "yerlestirme", "atama")):
            continue
        if href.startswith("/"):
            href = "https://www.osym.gov.tr" + href
        if not href.startswith("https://"):
            continue
        d = parse_range(t)[1]
        out.append({"key": fold(t)[:140], "title": re.sub(r"^\d{1,2} \w+ \d{4}\s*", "", t), "url": href, "date": d.isoformat() if d else None})
    return out


# ---------- Resmî Gazete ----------
def rg_cesitli_url(home_html: str) -> str:
    for href, t in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', home_html, flags=re.S | re.I):
        if "çeşitli" in lower_tr(clean(t)) and "ilan" in href:
            return href if href.startswith("http") else "https://www.resmigazete.gov.tr" + href
    return ""


def rg_items(url: str, h: str, today) -> list[dict]:
    """Çeşitli İlanlar sayfasındaki kurum başlıkları (ilanlar PDF; metinleri memurlar.net'te okunur)."""
    lines = to_lines(h)
    idx = [i for i, l in enumerate(lines) if "ÇEŞİTLİ İL" in l.upper()]
    if not idx:
        return []
    k = idx[-1]
    out, buf = [], ""
    pdfs = re.findall(r'href="([^"]+\.pdf)"', h)
    for l in lines[k + 1:]:
        buf = (buf + " " + l).strip()
        if buf.endswith(":"):
            name = buf.rstrip(":").strip()
            idx = len(out)
            pdf = pdfs[idx] if idx < len(pdfs) else ""
            if pdf and not pdf.startswith("http"):
                pdf = url.rsplit("/", 1)[0] + "/" + pdf
            out.append({"title": name, "url": pdf or url})
            buf = ""
    return [dict(o, source="Resmî Gazete (Çeşitli İlanlar)", date=today.isoformat(), key="rg-" + fold(o["title"])[:80] + today.isoformat()) for o in out]


# ---------- Haber akışları ----------
def feed_items(name: str, xml: str) -> list[dict]:
    out = []
    for it in re.findall(r"<item>(.*?)</item>", xml, flags=re.S):
        g = lambda tag: (re.search(rf"<{tag}>(.*?)</{tag}>", it, flags=re.S) or [None, ""])[1]
        title = clean(htmlmod.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", g("title"))))
        link = clean(re.sub(r"<!\[CDATA\[|\]\]>", "", g("link")))
        body = g("content:encoded") or g("description")
        text = clean(htmlmod.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", body)))
        try:
            d = parsedate_to_datetime(g("pubDate")).date().isoformat()
        except Exception:
            d = None
        if not title or not link.startswith("https://") or not JOB_WORDS.search(title):
            continue
        out.append({"key": name + "-" + fold(title)[:100], "title": title, "url": link, "source": name, "date": d, "text": text[:6000]})
    return out


def flag_item(it: dict, my_dept: str) -> dict:
    f = fold(it.get("title", "") + " " + it.get("text", ""))
    mine = dept_key(my_dept)
    it["flags"] = {"any": any(p in f for p in ANY) or "bolum sarti olmayan" in f or "bolum sarti aranmayan" in f,
                   "mine": bool(mine and mine in f),
                   "lisans": "lisans" in f.replace("on lisans", "").replace("onlisans", "")}
    it.pop("text", None)
    return it
