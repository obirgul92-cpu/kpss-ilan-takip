import datetime as dt
import unittest

from scraper import kpssdigital
from scraper.evaluate import evaluate
from scraper.text import parse_range

LIST_HTML = """
<main><h1>Lisans mezunu ilanları</h1>
<article><span>SG</span> Sosyal Güvenlik Kurumu <a href="https://kpss.digital/kadro-bulucu/ilan/sgk-50-mufettis-yardimcisi-20261207/">50 müfettiş yardımcısı alımı</a>
<p>Memur · KPSS P48 · en az 80 · Lisans</p><p>Son 1 gün 7 Aralık – 18 Aralık 2026 <b>50</b> kişi</p></article>
<article><a href="/kadro-bulucu/ilan/akseki-belediye-baskanligi-1-muhendis-alimi-20261221/">1 mühendis alımı</a></article>
<h2>Başvurusu kapanan ilanlar</h2>
<article><a href="https://kpss.digital/kadro-bulucu/ilan/eski-ilan-20261101/">eski</a></article></main>
"""

DETAIL_HTML = """
<html><head><script>var x="<h1>yanlis</h1>";</script></head><body>
<nav>Kadro Bul</nav>
<span>4 gün sonra açılıyor</span><span>Memur</span>
<h1>Örnek Belediye Başkanlığı: 4 memur alımı (zabıta, memur)</h1>
<p>Son güncelleme 23 Kasım 2026 · Kaynak: <a href="https://kamuilan.sbb.gov.tr/ilan/123">Kamu İlan Portalı (Cumhurbaşkanlığı Strateji ve Bütçe Başkanlığı)</a></p>
<h2>Kısaca</h2>
<p>Özet paragraf.</p>
<dl>
<dt>Kontenjan</dt><dd>4 kişi</dd>
<dt>Başvuru tarihleri</dt><dd>21 Aralık 2026 – 5 Ocak 2027, saat 17:30</dd>
<dt>Başvuru yolu</dt><dd>E-posta, Şahsen, Posta</dd>
<dt>Statü</dt><dd>657 4/A memur</dd>
<dt>Öğrenim</dt><dd>Lisans</dd>
<dt>KPSS şartı</dt><dd>KPSS P3 · en az 60 puan · 2026 KPSS</dd>
<dt>Seçme yöntemi</dt><dd>Sözlü sınav</dd>
<dt>Görev yeri</dt><dd><a href="/il/antalya">Antalya</a></dd>
</dl>
<h2>Kadrolar ve aranan nitelikler</h2>
<table><thead><tr><th>Unvan</th><th>Adet</th><th>Öğrenim</th><th>KPSS</th><th>Aranan nitelik</th></tr></thead>
<tbody>
<tr><td>Zabıta Memuru</td><td>2</td><td>Lisans</td><td>P3</td><td>Herhangi bir lisans programından mezun olmak, (B) sınıfı sürücü belgesine sahip olmak</td></tr>
<tr><td>Memur</td><td>2</td><td>Ön lisans</td><td>P93</td><td>Büro yönetimi ön lisans</td></tr>
</tbody></table>
<h2>Öne çıkan şartlar</h2>
<ul><li>35 yaşını doldurmamış olmak</li><li>Askerlik ile ilişiği olmamak</li></ul>
<h2>Başvuru nasıl yapılır?</h2><p><a href="https://yerelyonetimler.csb.gov.tr/ilan/9">Resmî ilan metni</a></p>
<h2>Bu unvanların geçmiş atama puanları</h2>
<table><tr><th>Dönem</th><th>Düzey</th><th>Kadro</th><th>Kontenjan</th><th>En düşük</th><th>Ortanca</th><th>En yüksek</th></tr>
<tr><td>KPSS-2025/2</td><td>Lisans</td><td>Memur</td><td>12</td><td>72,5</td><td>78,1</td><td>85</td></tr>
<tr><td>KPSS-2025/2</td><td>Ön lisans</td><td>Memur</td><td>12</td><td>70</td><td>75</td><td>80</td></tr></table>
</body></html>
"""

PROFILE = {"level": "Lisans", "dept": "Yönetim Bilişim Sistemleri", "kpss": [{"year": "2026", "type": "P3", "score": 71}],
           "birth": "2000-09-10", "license": "B", "gender": "Erkek", "military": "Tecilli", "expYears": 0, "yds": {"score": None}}


class T(unittest.TestCase):
    def test_list(self):
        links = kpssdigital.list_links(LIST_HTML)
        self.assertEqual(len(links), 2)
        self.assertTrue(all(l.startswith("https://kpss.digital/kadro-bulucu/ilan/") for l in links))

    def test_ranges(self):
        t = dt.date(2026, 12, 16)
        self.assertEqual(parse_range("21 Aralık 2026 – 5 Ocak 2027, saat 17:30", t), (dt.date(2026, 12, 21), dt.date(2027, 1, 5), "17:30"))
        self.assertEqual(parse_range("7 Aralık – 18 Aralık 2026", t)[:2], (dt.date(2026, 12, 7), dt.date(2026, 12, 18)))
        self.assertEqual(parse_range("21–25 Aralık 2026", t)[:2], (dt.date(2026, 12, 21), dt.date(2026, 12, 25)))
        self.assertEqual(parse_range("28 Aralık – 3 Ocak 2027", t)[:2], (dt.date(2026, 12, 28), dt.date(2027, 1, 3)))

    def test_detail(self):
        j = kpssdigital.parse_detail("https://kpss.digital/kadro-bulucu/ilan/ornek-belediye-4-memur-20261221/", DETAIL_HTML,
                                     "Yönetim Bilişim Sistemleri", "Lisans", dt.date(2026, 12, 16))
        self.assertEqual(j["institution"], "Örnek Belediye Başkanlığı")
        self.assertEqual(j["id"], "ornek-belediye-4-memur-20261221")
        self.assertEqual(j["count"], 4)
        self.assertEqual(j["startDate"], "2026-12-21")
        self.assertEqual(j["endDate"], "2027-01-05")
        self.assertEqual(j["endTime"], "17:30")
        self.assertEqual(j["kadro"], "Belediye")
        self.assertEqual(j["cities"], ["Antalya"])
        self.assertEqual(j["reqs"]["kpss"]["type"], "P3")
        self.assertEqual(j["reqs"]["kpss"]["min"], 60)
        self.assertEqual(j["reqs"]["kpss"]["years"], ["2026"])
        self.assertTrue(j["reqs"]["dept"].get("any"))
        self.assertEqual(j["reqs"]["age"]["max"], 35)
        self.assertEqual(j["reqs"]["license"]["cls"], "B")
        self.assertEqual(j["url"], "https://yerelyonetimler.csb.gov.tr/ilan/9")
        self.assertEqual(len(j["history"]), 1)
        self.assertEqual(j["history"][0]["min"], 72.5)
        self.assertIn("35 yaşını doldurmamış olmak", j["otherConditions"])
        lab, why, cat = evaluate(j, PROFILE, dt.date(2026, 12, 16))
        self.assertEqual(lab, "full")
        self.assertEqual(cat, "Herhangi bir lisans")

    def test_dept_unclear_and_no(self):
        h = DETAIL_HTML.replace("Herhangi bir lisans programından mezun olmak", "Bilgisayar Mühendisliği veya bilgisayar bölümlerinden mezun olmak")
        j = kpssdigital.parse_detail("https://kpss.digital/kadro-bulucu/ilan/x-20261221/", h, "Yönetim Bilişim Sistemleri", "Lisans", dt.date(2026, 12, 16))
        self.assertIn("unclear", j["reqs"]["dept"])
        self.assertEqual(evaluate(j, PROFILE, dt.date(2026, 12, 16))[0], "part")
        h2 = DETAIL_HTML.replace("Herhangi bir lisans programından mezun olmak", "İktisat veya İşletme lisans programlarından mezun olmak")
        j2 = kpssdigital.parse_detail("https://kpss.digital/kadro-bulucu/ilan/y-20261221/", h2, "Yönetim Bilişim Sistemleri", "Lisans", dt.date(2026, 12, 16))
        self.assertEqual(evaluate(j2, PROFILE, dt.date(2026, 12, 16))[0], "no")
        h3 = DETAIL_HTML.replace("Herhangi bir lisans programından mezun olmak", "Yönetim Bilişim Sistemleri lisans programından mezun olmak")
        j3 = kpssdigital.parse_detail("https://kpss.digital/kadro-bulucu/ilan/z-20261221/", h3, "Yönetim Bilişim Sistemleri", "Lisans", dt.date(2026, 12, 16))
        self.assertEqual(evaluate(j3, PROFILE, dt.date(2026, 12, 16))[2], "Bölümüme uygun")

    def test_kpss_low(self):
        h = DETAIL_HTML.replace("en az 60 puan", "en az 80 puan")
        j = kpssdigital.parse_detail("https://kpss.digital/kadro-bulucu/ilan/w-20261221/", h, "Yönetim Bilişim Sistemleri", "Lisans", dt.date(2026, 12, 16))
        lab, why, _ = evaluate(j, PROFILE, dt.date(2026, 12, 16))
        self.assertEqual(lab, "no")
        self.assertTrue(any("80" in w for w in why))


if __name__ == "__main__":
    unittest.main()


class TestTrSources(unittest.TestCase):
    def test_numeric_dates(self):
        import datetime as dt
        from scraper.textjob import _end_from_text
        t = "a) Sınav başvuruları 17/12/2026 tarihinde başlayacak ve başvurular 04/01/2027 tarihi saat 15:00’da sona erecektir."
        s, e, h = _end_from_text(t, dt.date(2026, 12, 17))
        self.assertEqual((s, e, h), (dt.date(2026, 12, 17), dt.date(2027, 1, 4), "15:00"))

    def test_merge_dedupe_and_thin(self):
        import datetime as dt
        from scraper import trsources
        jobs = {"x": {"id": "x", "institution": "Tarım ve Orman Bakanlığı", "position": "128 sözleşmeli personel",
                      "endDate": "2026-12-20", "sources": []}}
        data = {"items": [
            {"src": "kamuilan", "inst": "TARIM VE ORMAN BAKANLIĞI", "title": "128 SÖZLEŞMELİ PERSONEL ALACAK", "end": "2026-12-20", "text": ""},
            {"src": "kamuilan", "inst": "DİYANET İŞLERİ BAŞKANLIĞI", "title": "3 MUHASEBECİ ALACAK", "end": "2026-12-28", "text": ""},
            {"src": "kamuilan", "inst": "DİYANET İŞLERİ BAŞKANLIĞI", "title": "10 DİYANET İŞLERİ UZMAN YARDIMCISI ALACAK", "end": "2026-12-28", "text": ""},
            {"src": "kamuilan", "inst": "TPAO", "title": "23 KİŞİLİK ÖNLİSANS MEZUNU PERSONEL ALACAK", "end": "2026-12-21", "text": ""},
        ]}
        st = trsources.merge(jobs, data, "Yönetim Bilişim Sistemleri", "Lisans", dt.date(2026, 12, 17))
        self.assertEqual(st["kamuilan"]["duplicate"], 1)
        self.assertEqual(st["kamuilan"]["new"], 2)      # iki farklı Diyanet ilanı ayrı kalır
        self.assertEqual(st["kamuilan"]["skipped"], 1)  # yalnızca önlisans
        thin = [j for j in jobs.values() if j.get("thin")]
        self.assertTrue(all(j["reqs"]["dept"].get("unknown") for j in thin))
        self.assertEqual(thin[0]["institution"], "Diyanet İşleri Başkanlığı")
