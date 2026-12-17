"""HTML'den düz metin ve Türkçe tarih/metin yardımcıları."""
import datetime as dt
import html
import re

AYLAR = {"ocak": 1, "şubat": 2, "subat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "mayis": 5,
         "haziran": 6, "temmuz": 7, "ağustos": 8, "agustos": 8, "eylül": 9, "eylul": 9,
         "ekim": 10, "kasım": 11, "kasim": 11, "aralık": 12, "aralik": 12}
AY_RE = "|".join(sorted(AYLAR, key=len, reverse=True))

BLOCK = re.compile(r"</?(?:p|div|li|ul|ol|tr|table|thead|tbody|h[1-6]|dt|dd|dl|section|article|header|footer|br|hr)\b[^>]*>", re.I)


def lower_tr(s: str) -> str:
    return (s or "").replace("İ", "i").replace("I", "ı").lower()


def fold(s: str) -> str:
    """Karşılaştırma için: küçük harf, Türkçe karakterler ASCII, noktalama boşluk."""
    t = lower_tr(s)
    for a, b in (("ı", "i"), ("ş", "s"), ("ğ", "g"), ("ü", "u"), ("ö", "o"), ("ç", "c"), ("â", "a"), ("î", "i"), ("û", "u")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", t)).strip()


def clean(fragment: str) -> str:
    no_tags = re.sub(r"<[^>]+>", " ", fragment or "")
    return re.sub(r"\s+", " ", html.unescape(no_tags)).strip()


def strip_noise(h: str) -> str:
    return re.sub(r"<(script|style|noscript|svg)\b.*?</\1>", " ", h or "", flags=re.S | re.I)


def to_lines(h: str) -> list[str]:
    """HTML'i satırlara böler: blok etiketler satır sonu, hücreler ' | '."""
    h = strip_noise(h)
    h = re.sub(r"</t[dh]>", " | ", h, flags=re.I)
    h = BLOCK.sub("\n", h)
    h = re.sub(r"<[^>]+>", " ", h)
    h = html.unescape(h)
    out = []
    for line in h.split("\n"):
        line = re.sub(r"[ \t\u00a0]+", " ", line).strip(" |")
        if line:
            out.append(line.strip())
    return out


def _mk(y, m, d):
    try:
        return dt.date(y, m, d)
    except ValueError:
        return None


def parse_range(text: str, today: dt.date | None = None):
    """'21 Aralık 2026 – 5 Ocak 2027, saat 17:30', '7 Aralık – 18 Aralık 2026', '21–25 Aralık 2026'
    → (başlangıç, bitiş, saat). Bulunamayan None."""
    today = today or dt.date.today()
    t = lower_tr(text or "")
    tm = re.search(r"saat\s*(\d{1,2})[:.](\d{2})", t)
    hour = f"{int(tm.group(1)):02d}:{tm.group(2)}" if tm else None
    m = re.search(r"(?<!\d)(\d{1,2})\s*[–—-]\s*(\d{1,2})\s+(" + AY_RE + r")\s+(\d{4})", t)
    if m:
        mon, y = AYLAR[m.group(3)], int(m.group(4))
        return _mk(y, mon, int(m.group(1))), _mk(y, mon, int(m.group(2))), hour
    found = []
    for mm in re.finditer(r"(\d{1,2})\s+(" + AY_RE + r")(?:\s+(\d{4}))?", t):
        found.append((int(mm.group(1)), AYLAR[mm.group(2)], int(mm.group(3)) if mm.group(3) else None))
    if not found:
        return None, None, hour
    end_y = next((f[2] for f in reversed(found) if f[2]), today.year)
    e = found[-1] if len(found) > 1 else found[0]
    end = _mk(e[2] or end_y, e[1], e[0])
    start = None
    if len(found) > 1:
        s = found[0]
        sy = s[2] or (end_y if s[1] <= e[1] else end_y - 1)
        start = _mk(sy, s[1], s[0])
    else:
        start = None
    return start, end, hour


def slug_id(url: str) -> str:
    m = re.search(r"/ilan/([a-z0-9-]+)/?$", url.rstrip("/") + "/")
    s = m.group(1) if m else fold(url).replace(" ", "-")
    return s[:90].strip("-")


ALIASES = {"ybs": "yonetim bilisim sistemleri", "yonetim bilisim": "yonetim bilisim sistemleri",
           "mis": "yonetim bilisim sistemleri", "bilgisayar muh": "bilgisayar muhendisligi",
           "isletme yonetimi": "isletme", "kamu yon": "kamu yonetimi"}


def dept_key(s: str) -> str:
    """Bölüm adını karşılaştırma biçimine getirir; bilinen kısaltmaları açar (YBS → yönetim bilişim sistemleri)."""
    f = fold(s)
    f = re.sub(r"\b(bolumu|programi|lisans programi|anabilim dali)\b", "", f).strip()
    return ALIASES.get(f, f)
