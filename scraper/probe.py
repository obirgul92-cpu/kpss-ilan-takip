"""Tanı: aday kaynakların ham sayfalarını data/debug altına kaydeder (geliştirme için)."""
import json
from pathlib import Path
from . import fetch

URLS = {
    "memurlar_home": "https://ilan.memurlar.net/",
    "memurlar_d1": "https://ilan.memurlar.net/ilan/87270/diyanet-20-personel-alacak.html",
    "memurlar_d2": "https://ilan.memurlar.net/ilan/87269/konya-buyuksehir-belediyesi-246-memur-muhendis-ve-itfaiye-eri-alacak.html",
    "rg_cesitli": "https://www.resmigazete.gov.tr/ilanlar/eskiilanlar/2026/12/20261217-4.htm",
    "iskur_memur": "https://www.iskur.gov.tr/ilanlar/kamu-memur-alim-ilanlari/",
    "iskur_isci": "https://www.iskur.gov.tr/ilanlar/kurumdisi-kamu-isci-alim-ilanlari/",
    "osym_kpss": "https://www.osym.gov.tr/SinavGrubu/Index/3",
    "isinolsa_feed": "https://www.isinolsa.com/feed/",
}


def main() -> None:
    out = Path(__file__).resolve().parent.parent / "data" / "debug"
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for name, url in URLS.items():
        try:
            h = fetch.get(url, retries=1)
            (out / f"{name}.html").write_text(h[:400000], encoding="utf-8")
            summary[name] = {"url": url, "bytes": len(h)}
        except Exception as e:
            summary[name] = {"url": url, "error": str(e)[:200]}
        fetch.polite_pause(0.5, 1)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
