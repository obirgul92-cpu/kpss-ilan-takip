# KPSS İlan Takip

Kamu iş ilanlarını her sabah otomatik tarar, profilinle (bölüm, KPSS puanı, yaş, ehliyet…)
karşılaştırır, özeti **Telegram'a** gönderir ve **uygulamayı** (GitHub Pages) günceller.
Claude ya da başka ücretli bir hizmet kullanmaz; GitHub Actions'ın ücretsiz kotasıyla çalışır.

Uygulama: https://obirgul92-cpu.github.io/kpss-ilan-takip/

## Nasıl çalışır

| Adım | Dosya |
|---|---|
| kpss.digital'deki açık / yakında açılacak ilanlar (Kamu İlan Portalı kaynaklı özetler) | `scraper/kpssdigital.py` |
| memurlar.net (Resmî Gazete / Kamu İlan metin kopyaları), Resmî Gazete, haber akışları | `scraper/sources_extra.py` |
| **Resmî portallar** (Kamu İlan Portalı, Kariyer Kapısı, İŞKUR, ilan.gov.tr, Yerel Yönetimler): bilgisayardaki gizli `kpss-tr-tarayici` reposu her sabah 08:00'de Türkiye'den okuyup `data/tr_ilanlar.json` olarak gönderir; burada tekrarlar ayıklanıp birleştirilir | `scraper/trsources.py` |
| ÖSYM ana sayfasında yeni KPSS tercih / kılavuz duyurusu | `scraper/main.py` |
| Şartları profille karşılaştırma (Tam / Kısmen / Uygun değil) | `scraper/evaluate.py` |
| Telegram raporu: yeni uygun ilanlar, son 3 günü kalanlar, ÖSYM duyuruları, başvurduklarının ve takip ettiklerinin tarihleri | `scraper/telegram.py` |
| Telefon ↔ bilgisayar eşitlemesi (profil, durumlar, notlar, belgeler) | gizli Gist, `site/index.html` |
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
3. **Eşitleme (telefon + bilgisayar):** Uygulamada Profil → "Telefon ve bilgisayar eşitlemesi" →
   [gist izinli anahtar oluştur](https://github.com/settings/tokens/new?scopes=gist&description=KPSS%20Ilan%20Takip)
   → yapıştır → "Eşitlemeyi aç". Çıkan kimliği **`GIST_ID`** adıyla secret olarak ekle; sabah raporu
   profilini, "Başvurdum / Takipte / İlgilenmiyorum" işaretlerini buradan okur. Telefonu kurmak için
   "Telefon kurulum bağlantısını kopyala" → bağlantıyı telefonda aç.
4. **İlk çalıştırma:** Actions → "KPSS ilan taraması" → **Run workflow**

## Sınırlar

- Ayrıştırma kural tabanlıdır (yapay zekâ yok). Şartlar kpss.digital özetinden okunur; başvurmadan
  önce her ilanın "Resmî ilan" bağlantısındaki metni kontrol et.
- ÖSYM tercih kılavuzundaki kadro tablosu (PDF) okunmaz; kılavuz duyurusu Telegram'a bağlantı olarak gelir.
- Eşitleme için GitHub'da yalnızca "gist" izinli bir anahtar kullanılır; anahtar her cihazın kendi
  tarayıcısında durur, repoya yazılmaz.
- Resmî portallar yalnızca Türkiye'den açıldığı için bilgisayardaki tarayıcıya bağlıdır. Bilgisayar
  kapalıysa rapor yine gelir, yalnızca bu kaynaklar o gün eksik kalır (Kaynaklar ekranında yazar);
  bilgisayar açılınca bekleyen tarama çalışır ve uygulama güncellenir.
- Site yapısı değişirse tarama boş dönebilir; uygulamada Kaynaklar ekranında ve `data/last_run.json`'da hata yazar.

## Yerelde deneme

```bash
python -m unittest discover -s tests -v
python -m scraper.main --dry-run
```
