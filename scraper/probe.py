"""Tanı: aday kaynakların ham sayfalarını data/debug altına kaydeder (geliştirme için)."""
import json
from pathlib import Path
from . import fetch

URLS = {
    "memurlar_home": "https://ilan.memurlar.net/",
    "memurlar_rss": "https://ilan.memurlar.net/rss/",
    "memurlar_rss2": "https://www.memurlar.net/rss/ilan/",
    "isinolsa_feed": "https://www.isinolsa.com/feed/",
    "memuralim_feed": "https://memuralim.com.tr/feed/",
    "memuralim_home": "https://memuralim.com.tr/ilanlar/",
    "kamuilan_home": "https://kamuilan.sbb.gov.tr/",
    "ilangov_list": "https://www.ilan.gov.tr/ilan/kategori/9/personel-alimlari",
    "yerel_home": "https://yerelyonetimler.csb.gov.tr/",
    "yerel_ilan": "https://yerelyonetimler.csb.gov.tr/ilanlar",
    "kariyerkapisi": "https://www.kariyerkapisi.gov.tr/",
    "kariyerkapisi_isealim": "https://isealimkariyerkapisi.cbiko.gov.tr/",
    "iskur": "https://www.iskur.gov.tr/",
    "resmigazete": "https://www.resmigazete.gov.tr/",
    "osym": "https://www.osym.gov.tr/",
    "kpss_digital_tum": "https://kpss.digital/kadro-bulucu/",
    "kamupersonel_feed": "https://www.kamupersonel.com/feed/",
    "kamuilanlari_feed": "https://www.kamuilanlari.net/feed/",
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
