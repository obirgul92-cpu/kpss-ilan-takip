import random
import re
import time
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def get(url: str, retries: int = 4, timeout: int = 20) -> str:
    """HTML getirir. 429/5xx'te bekleyip tekrar dener, 404'te boş döner."""
    delay = 2.0
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
            "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
        })
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                cs = resp.headers.get_content_charset()
                if not cs:
                    m = re.search(rb'charset=["\']?([A-Za-z0-9_-]+)', raw[:4000])
                    cs = m.group(1).decode() if m else "utf-8"
                try:
                    return raw.decode(cs, errors="strict")
                except (LookupError, UnicodeDecodeError):
                    try:
                        return raw.decode("utf-8")
                    except UnicodeDecodeError:
                        return raw.decode("cp1254", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return ""
            if (e.code == 429 or e.code >= 500) and attempt < retries:
                time.sleep(delay + random.random())
                delay *= 2
                continue
            raise
    return ""


def polite_pause(lo: float = 2.0, hi: float = 5.0) -> None:
    """Sorgular arasında kısa, rastgele bekleme (düşük hacim için)."""
    time.sleep(lo + random.random() * (hi - lo))
