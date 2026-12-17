# KPSS İlan Takip

Kamu iş ilanlarını her sabah otomatik tarar, profilinle (bölüm, KPSS puanı, yaş, ehliyet…)
karşılaştırır, özeti **Telegram'a** gönderir ve **uygulamayı** (GitHub Pages) günceller.
Claude ya da başka ücretli bir hizmet kullanmaz; GitHub Actions'ın ücretsiz kotasıyla çalışır.

Uygulama: https://obirgul92-cpu.github.io/kpss-ilan-takip/

## Nasıl çalışır

| Adım | Dosya |
|---|---|
| kpss.digital'deki açık / yakında açılacak ilanlar (Kamu İlan Portalı kaynaklı özetler) | `scraper/kpssdigital.py` |
| ÖSYM ana sayfasında yeni KPSS tercih / kılavuz duyurusu | `scraper/main.py` |
| Şartları profille karşılaştırma (Tam / Kısmen / Uygun değil) | `scraper/evaluate.py` |
| Telegram özeti: yeni uygun ilanlar, son 3 günü kalanlar, ÖSYM duyuruları | `scraper/telegram.py` |
| Uygulamanın verisi | `site/data.json` |
| Elle eklenen ilanlar ve tarihler | `data/manual.json`, `data/events.json` |
| Zamanlama: her gün 08:30 (Türkiye) | `.github/workflows/daily.yml` |

"Herhangi bir lisans programından mezun olmak" gibi bölüm şartı olmayan ilanlar **bölüm şartını
karşılıyor** sayılır. Bilgisayar/bilişim alanı isteyen ama bölümünü açıkça saymayan ilanlar
**Kısmen uygun (bölüm belirsiz)** olarak gösterilir.

## Kurulum (bir kez)

1. **Secrets:** Settings → Secrets and variables → Actions → New repository secret
   - `TELEGRAM_BOT_TOKEN`: BotFather'ın verdiği token
   - `KPSS_PROFILE`: profil metni (uygulamada Profil → "Telegram için profil metnini kopyala")
   - `TELEGRAM_CHAT_ID` (isteğe bağlı): boşsa bota en son yazan sohbet kullanılır
2. **Pages:** Settings → Pages → Build and deployment → Source: **GitHub Actions**
3. **İlk çalıştırma:** Actions → "KPSS ilan taraması" → **Run workflow**

## Sınırlar

- Ayrıştırma kural tabanlıdır (yapay zekâ yok). Şartlar kpss.digital özetinden okunur; başvurmadan
  önce her ilanın "Resmî ilan" bağlantısındaki metni kontrol et.
- ÖSYM tercih kılavuzundaki kadro tablosu (PDF) okunmaz; kılavuz duyurusu Telegram'a bağlantı olarak gelir.
- Profilin ve işaretlerin (Başvurdum, notlar, belgeler) tarayıcıda saklanır. Başka cihaza taşımak
  için Profil → "Yedek kodunu kopyala" / "Kurulum bağlantısını kopyala".
- Site yapısı değişirse tarama boş dönebilir; uygulamada Kaynaklar ekranında ve `data/last_run.json`'da hata yazar.

## Yerelde deneme

```bash
python -m unittest discover -s tests -v
python -m scraper.main --dry-run
```
