"""Günlük KPSS ilan taraması.

python -m scraper.main            → tara, site/data.json yaz, Telegram'a özet gönder
python -m scraper.main --dry-run  → Telegram'a göndermeden özeti ekrana yaz
"""
import datetime as dt
import html
import json
import os
import re
import sys
import traceback
from pathlib import Path
from zoneinfo import ZoneInfo

from . import fetch, kpssdigital, sources_extra, telegram, trsources
from .evaluate import evaluate
from .text import clean, fold

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SITE = ROOT / "site"
TZ = ZoneInfo("Europe/Istanbul")
SITE_URL = os.environ.get("SITE_URL", "https://obirgul92-cpu.github.io/kpss-ilan-takip/")
MAX_DETAILS = int(os.environ.get("MAX_DETAILS", "120"))
KEEP_EXPIRED_DAYS = 21
MAX_MEMURLAR = int(os.environ.get("MAX_MEMURLAR", "60"))
NEWS_KEEP_DAYS = 14


def jload(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def jsave(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def load_gist(errors: list) -> dict:
    """Uygulamanın eşitleme kaydı (gizli Gist): profil ve ilan durumları/notları."""
    gid = os.environ.get("GIST_ID", "").strip()
    if not gid:
        return {}
    import urllib.request
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "kpss-ilan-takip"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    try:
        req = urllib.request.Request(f"https://api.github.com/gists/{gid}", headers=headers)
        with urllib.request.urlopen(req, timeout=20) as r:
            g = json.loads(r.read())
        f = (g.get("files") or {}).get("kpss-veri.json") or {}
        txt = f.get("content") or ""
        if f.get("truncated") and f.get("raw_url"):
            with urllib.request.urlopen(f["raw_url"], timeout=20) as r:
                txt = r.read().decode()
        return json.loads(txt or "{}")
    except Exception as e:
        errors.append(f"Eşitleme kaydı (Gist) okunamadı: {e}")
        return {}


def load_profile() -> dict:
    raw = os.environ.get("KPSS_PROFILE", "").strip()
    if raw:
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            print("[profil] KPSS_PROFILE JSON değil; varsayılan kullanılıyor", file=sys.stderr)
    return jload(DATA / "profile.default.json", {"level": "Lisans", "dept": "", "kpss": []})


def inst_key(j: dict) -> str:
    words = [w for w in fold(j.get("institution", "")).split() if w not in ("t", "c", "baskanligi", "baskanlik", "genel", "mudurlugu", "bakanligi", "rektorlugu")]
    return " ".join(words[:2]) + "|" + (j.get("endDate") or "")


def run(dry: bool, auto: bool = False) -> dict:
    now = dt.datetime.now(TZ)
    today = now.date()
    status = {"time": now.isoformat(timespec="seconds"), "token_set": bool(os.environ.get("TELEGRAM_BOT_TOKEN"))}
    errors: list[str] = []
    synced = load_gist(errors)
    profile = synced.get("profile") or load_profile()
    ustate = synced.get("state") or {}
    status["profile_source"] = "gist" if synced.get("profile") else ("secret" if os.environ.get("KPSS_PROFILE") else "default")
    status["gist_state_items"] = len(ustate)
    level = profile.get("level") or "Lisans"

    prev = jload(SITE / "data.json", {})
    prev_jobs = {j["id"]: j for j in prev.get("jobs", []) if j.get("id")}
    first_seen = jload(DATA / "first_seen.json", {})
    notified = jload(DATA / "notified.json", {})
    osym_seen = set(jload(DATA / "osym_seen.json", []))

    # 1) kpss.digital listesi
    list_url = kpssdigital.LIST_URLS.get(level, kpssdigital.LIST_URLS["Lisans"])
    links = []
    try:
        list_html = fetch.get(list_url)
        status["list_bytes"] = len(list_html)
        links = kpssdigital.list_links(list_html)
        if os.environ.get("DEBUG_HTML"):
            (DATA / "debug").mkdir(parents=True, exist_ok=True)
            (DATA / "debug" / "list.html").write_text(list_html, encoding="utf-8")
    except Exception as e:
        errors.append(f"liste {list_url}: {e}")
    status["listed"] = len(links)

    jobs: dict[str, dict] = {}
    parsed_fail = 0
    for i, u in enumerate(links[:MAX_DETAILS]):
        if i:
            fetch.polite_pause(0.6, 1.4)
        try:
            page = fetch.get(u)
            if os.environ.get("DEBUG_HTML") and i < 2:
                (DATA / "debug" / f"detail{i}.html").write_text(page, encoding="utf-8")
            j = kpssdigital.parse_detail(u, page, profile.get("dept", ""), level, today)
        except Exception as e:
            errors.append(f"detay {u}: {type(e).__name__}: {e}")
            j = None
        if not j or not j.get("endDate"):
            parsed_fail += 1
            continue
        jobs[j["id"]] = j
    status["parsed"] = len(jobs)
    status["parse_failed"] = parsed_fail

    # 1b) memurlar.net: Resmî Gazete / Kamu İlan metinlerinin kopyaları
    mem_links, mem_new, mem_dup = [], 0, 0
    try:
        mem_links = sources_extra.memurlar_links(fetch.get(sources_extra.MEMURLAR_HOME))
    except Exception as e:
        errors.append(f"memurlar.net liste: {e}")
    keys = {inst_key(j): j for j in jobs.values()}
    for i, u in enumerate(mem_links[:MAX_MEMURLAR]):
        fetch.polite_pause(0.6, 1.4)
        try:
            j = sources_extra.memurlar_detail(u, fetch.get(u), profile.get("dept", ""), level, today)
        except Exception as e:
            errors.append(f"memurlar.net {u}: {type(e).__name__}: {e}")
            continue
        if not j:
            continue
        twin = keys.get(inst_key(j))
        if twin:
            mem_dup += 1
            if not any(x.get("url") == u for x in twin.get("sources", [])):
                twin.setdefault("sources", []).append({"name": "memurlar.net (ilan metni)", "url": u})
            continue
        jobs[j["id"]] = j
        keys[inst_key(j)] = j
        mem_new += 1
    status["memurlar"] = {"listed": len(mem_links), "new": mem_new, "duplicate": mem_dup}

    # 1c) Bilgisayardaki Türkiye taraması (Kamu İlan Portalı, İŞKUR, ilan.gov.tr)
    tr = jload(DATA / "tr_ilanlar.json", {})
    tr_age = None
    if tr.get("generatedAt"):
        try:
            tr_age = (today - dt.date.fromisoformat(tr["generatedAt"][:10])).days
        except ValueError:
            pass
    tr_stats = {}
    if tr_age is not None and tr_age <= 3:
        try:
            tr_stats = trsources.merge(jobs, tr, profile.get("dept", ""), level, today)
        except Exception as e:
            errors.append(f"TR kaynakları: {type(e).__name__}: {e}")
    status["tr"] = {"age_days": tr_age, "stats": tr_stats, "remote": (tr.get("status") or {}).get("time")}

    # 2) Elle eklenenler (data/manual.json): süresi geçmediyse tut
    for j in jload(DATA / "manual.json", []):
        jobs.setdefault(j["id"], j)

    # 3) Önceki taramadan kalan, artık listede olmayanlar
    tr_fresh = bool(tr_stats)
    for jid, j in prev_jobs.items():
        if jid in jobs:
            continue
        # Resmî portal ilanları her gün bilgisayardan gelen güncel listeden yeniden kurulur.
        if tr_fresh and jid.split("-")[0] in trsources.NAMES:
            continue
        end = j.get("endDate")
        if end and dt.date.fromisoformat(end) >= today - dt.timedelta(days=KEEP_EXPIRED_DAYS):
            jobs[jid] = j

    for jid, j in jobs.items():
        first_seen.setdefault(jid, j.get("addedAt") or today.isoformat())
        j["addedAt"] = first_seen[jid]
        j["archived"] = bool(j.get("endDate") and dt.date.fromisoformat(j["endDate"]) < today)
        j.pop("status_text", None)

    # 4) ÖSYM KPSS duyuruları ve haber/Resmî Gazete duyuruları
    events = [e for e in prev.get("events", []) if e.get("date", "9999") >= (today - dt.timedelta(days=30)).isoformat()]
    new_osym = []
    try:
        for a in sources_extra.osym_kpss(fetch.get(sources_extra.OSYM_KPSS)):
            if a["key"] not in osym_seen:
                osym_seen.add(a["key"])
                if not a.get("date") or a["date"] >= (today - dt.timedelta(days=7)).isoformat():
                    new_osym.append(a)
                    events.append({"id": "osym-" + re.sub(r"[^a-z0-9]+", "-", a["key"])[:60], "date": a.get("date") or today.isoformat(),
                                   "title": a["title"], "url": a["url"], "note": "ÖSYM duyurusu"})
    except Exception as e:
        errors.append(f"ÖSYM: {e}")
    news_prev = {n["key"]: n for n in prev.get("news", [])}
    news_new, feed_counts = [], {}
    for name, url in sources_extra.FEEDS.items():
        try:
            items = sources_extra.feed_items(name, fetch.get(url))
            feed_counts[name] = len(items)
            for it in items:
                if it["key"] not in news_prev:
                    news_new.append(sources_extra.flag_item(it, profile.get("dept", "")))
        except Exception as e:
            errors.append(f"{name}: {e}")
    try:
        rg_url = sources_extra.rg_cesitli_url(fetch.get(sources_extra.RG_HOME))
        rg = sources_extra.rg_items(rg_url, fetch.get(rg_url), today) if rg_url else []
        feed_counts["rg"] = len(rg)
        for it in rg:
            if it["key"] not in news_prev:
                it["flags"] = {"any": False, "mine": False, "lisans": False}
                news_new.append(it)
    except Exception as e:
        errors.append(f"Resmî Gazete: {e}")
    news = list(news_prev.values()) + news_new
    news = [n for n in news if (n.get("date") or today.isoformat()) >= (today - dt.timedelta(days=NEWS_KEEP_DAYS)).isoformat()]
    news.sort(key=lambda n: n.get("date") or "", reverse=True)
    for e in jload(DATA / "events.json", []):
        if e["id"] not in [x.get("id") for x in events]:
            events.append(e)

    # 5) Değerlendirme ve Telegram özeti
    def days(j):
        return (dt.date.fromisoformat(j["endDate"]) - today).days if j.get("endDate") else None

    def start_in(j):
        return (dt.date.fromisoformat(j["startDate"]) - today).days if j.get("startDate") else None

    ev = {}
    for jid, j in jobs.items():
        ev[jid] = evaluate(j, profile, today)
    ust = lambda j: (ustate.get(j["id"]) or {}).get("status") or ""
    active = [j for j in jobs.values() if not j["archived"] and ust(j) != "İlgilenmiyorum"]
    applied = [j for j in jobs.values() if ust(j) == "Başvurdum"]
    tracked = [j for j in active if ust(j) == "Takipte"]
    full = [j for j in active if ev[j["id"]][0] == "full"]
    part = [j for j in active if ev[j["id"]][0] == "part"]
    # Dün akşam (ör. bilgisayar geç açıldığında) eklenip henüz bildirilmeyenler de "yeni" sayılır.
    recent = (today - dt.timedelta(days=1)).isoformat()
    new_good = [j for j in active if j["addedAt"] >= recent and ev[j["id"]][0] != "no"
                and "new" not in notified.get(j["id"], []) and not j.get("thin")]
    # Yalnızca listeden gelen (şartları okunamamış) resmî portal ilanları Telegram'da toplu gösterilir.
    new_thin = [j for j in active if j["addedAt"] >= recent and j.get("thin") and "new" not in notified.get(j["id"], [])]
    soon = [j for j in active if ev[j["id"]][0] != "no" and days(j) is not None and 0 <= days(j) <= 3 and not ((start_in(j) or 0) > 0)
            and not (j.get("thin") and ust(j) not in ("Takipte", "Başvurdum"))]
    new_no = [j for j in active if j["addedAt"] == today.isoformat() and ev[j["id"]][0] == "no"]

    LBL = {"full": "✅ Tam uygun", "part": "🟡 Kısmen uygun", "no": "Uygun değil"}

    def line(j):
        lab, why, cat = ev[j["id"]]
        d = days(j)
        si = start_in(j)
        when = f"{si} gün sonra açılıyor" if si and si > 0 else ("bugün son gün" if d == 0 else f"{d} gün kaldı")
        k = (j.get("reqs") or {}).get("kpss") or {}
        bits = [LBL[lab], when, f"{k.get('type')} ≥ {k.get('min')}" if k.get("min") is not None else (k.get("type") or "KPSS şartı yok")]
        if cat == "Herhangi bir lisans" and (j.get("reqs") or {}).get("dept", {}).get("any"):
            bits.append("bölüm şartı yok")
        s = f"<b>{html.escape(j['institution'])}</b> – {html.escape(j['position'])}\n" + html.escape(" · ".join(bits))
        if why:
            s += "\n" + html.escape(" ".join(why[:2]))
        s += f"\n<a href=\"{SITE_URL}#ilan-{j['id']}\">Uygulamada aç</a> · <a href=\"{html.escape(j.get('url') or '')}\">Resmî ilan</a>"
        return s

    msg = [f"📋 <b>KPSS İlan Takip</b> · {today.strftime('%d.%m.%Y')}",
           f"{len(active)} ilan takipte · tam uygun {len(full)} · kısmen {len(part)}"]
    if new_osym:
        msg.append("\n🏛 <b>ÖSYM duyurusu</b>")
        msg += [f"• <a href=\"{html.escape(a['url'])}\">{html.escape(a['title'])}</a>" for a in new_osym]
    hot_news = [n for n in news_new if n.get("flags", {}).get("any") or n.get("flags", {}).get("mine")]
    if hot_news:
        msg.append("\n📰 <b>Haberlerde: bölüm şartı olmayan ya da bölümünü anan ilanlar</b>")
        msg += [f"• <a href=\"{html.escape(n['url'])}\">{html.escape(n['title'])}</a> ({html.escape(n['source'])})" for n in hot_news[:8]]
    if new_good:
        msg.append("\n🆕 <b>Yeni uygun / kısmen uygun ilanlar</b>")
        msg += [line(j) for j in sorted(new_good, key=lambda j: days(j) or 999)]
    if new_thin:
        msg.append(f"\n🗂 <b>Resmî portallarda {len(new_thin)} yeni ilan</b> (Kamu İlan, İŞKUR, Kariyer Kapısı…; şartları okunamadı, uygulamada 'Bölüm belirsiz' altında)")
        for j in sorted(new_thin, key=lambda j: days(j) if days(j) is not None else 999)[:10]:
            msg.append(f"• {html.escape(j['institution'])} – {html.escape(j['position'])} · {days(j)} gün · <a href=\"{SITE_URL}#ilan-{j['id']}\">aç</a>")
        if len(new_thin) > 10:
            msg.append(f"… ve {len(new_thin) - 10} ilan daha uygulamada.")
    if soon:
        msg.append("\n🔴 <b>Son günü yaklaşanlar</b>")
        msg += [line(j) for j in sorted(soon, key=lambda j: days(j) or 0)]
    up = []
    for j in applied:
        for d in [{"label": "Son başvuru", "date": j.get("endDate")}] + (j.get("dates") or []):
            if d.get("date") and 0 <= (dt.date.fromisoformat(d["date"]) - today).days <= 30:
                up.append((d["date"], j, d["label"]))
    if up:
        msg.append("\n📝 <b>Başvurduklarında yaklaşan tarihler</b>")
        msg += [f"• {dt.date.fromisoformat(dd).strftime('%d.%m')} ({(dt.date.fromisoformat(dd) - today).days} gün) – {html.escape(lb)}: {html.escape(j['institution'])}" for dd, j, lb in sorted(up, key=lambda x: x[0])]
    if tracked:
        msg.append("\n⭐ <b>Takip ettiklerin</b>")
        msg += [f"• {html.escape(j['institution'])} – {html.escape(j['position'])} · " + (f"{days(j)} gün kaldı" if days(j) is not None else "tarih yok") for j in sorted(tracked, key=lambda j: days(j) or 999)]
    if not (new_good or soon or new_osym or hot_news or new_thin):
        msg.append("\nBugün yeni uygun ilan ya da son günü yaklaşan ilan yok.")
    if new_no:
        msg.append(f"\n{len(new_no)} yeni ilan şartlarına uymadığı için elendi.")
    if errors:
        msg.append(f"\n⚠️ Taramada {len(errors)} kaynak hatası oldu (ayrıntı uygulamada Kaynaklar ekranında).")
    msg.append(f"\n<a href=\"{SITE_URL}\">Uygulamayı aç</a>")
    text = "\n".join(msg)

    summary = re.sub(r"<[^>]+>", "", text.split("\n", 1)[1] if "\n" in text else text)
    summary = html.unescape(summary).replace("Uygulamada aç · Resmî ilan", "").replace("Uygulamayı aç", "").strip()

    # 6) Site verisi
    next_run = (now + dt.timedelta(days=1)).replace(hour=8, minute=30)
    lab_now = now.strftime("%d.%m %H:%M")
    sources = [
        {"id": "kpss-digital", "order": 1, "name": "kpss.digital (" + level.lower() + " ilanları)", "url": list_url, "kind": "Derleme (Kamu İlan Portalı kaynaklı)",
         "found": len(links), "lastScanLabel": lab_now, "note": f"{status['parsed']} ilanın ayrıntısı okundu" + (f", {parsed_fail} okunamadı" if parsed_fail else "")},
        {"id": "memurlar", "order": 2, "name": "memurlar.net (Resmî Gazete / Kamu İlan metinleri)", "url": sources_extra.MEMURLAR_HOME, "kind": "Resmî metin kopyası",
         "found": len(mem_links), "lastScanLabel": lab_now, "note": f"{mem_new} yeni ilan eklendi, {mem_dup} tanesi kpss.digital'deki ilanla aynıydı (bağlantısı eklendi)."},
        {"id": "osym", "order": 3, "name": "ÖSYM KPSS duyuruları", "url": sources_extra.OSYM_KPSS, "kind": "Resmî", "found": len(new_osym),
         "lastScanLabel": lab_now, "note": "Tercih, kılavuz ve yerleştirme duyuruları; yenisi çıkınca Telegram'a yazılır."},
        {"id": "rg", "order": 4, "name": "Resmî Gazete – Çeşitli İlanlar", "url": sources_extra.RG_HOME, "kind": "Resmî", "found": feed_counts.get("rg", 0),
         "lastScanLabel": lab_now, "note": "Günün ilan başlıkları (metinler PDF; personel ilanlarının metni memurlar.net üzerinden okunur)."},
        {"id": "isinolsa", "order": 5, "name": "işinolsa.com (haber)", "url": "https://www.isinolsa.com/", "kind": "Haber (yalnızca ilk duyuru)", "found": feed_counts.get("işinolsa", 0),
         "lastScanLabel": lab_now, "note": "Bölüm şartı olmayan ya da bölümünü anan haberler Telegram'a bildirilir."},
        {"id": "memuralim", "order": 6, "name": "memuralim.com.tr (haber)", "url": "https://memuralim.com.tr/", "kind": "Haber (yalnızca ilk duyuru)", "found": feed_counts.get("memuralim", 0),
         "lastScanLabel": lab_now, "note": "Bölüm şartı olmayan ya da bölümünü anan haberler Telegram'a bildirilir."},
    ]
    remote = (tr.get("status") or {})
    TR_SRC = [("kamuilan", "Kamu İlan Portalı", "https://kamuilan.sbb.gov.tr/"),
              ("kariyerkapisi", "Kariyer Kapısı", "https://kariyerkapisi.gov.tr/isealim"),
              ("iskur", "İŞKUR kamu memur ilanları", "https://www.iskur.gov.tr/ilanlar/kamu-memur-alim-ilanlari/"),
              ("ilangov", "ilan.gov.tr – Kamu Personel Alım ve Sınavları", "https://www.ilan.gov.tr/ilan/tum-ilanlar/personel-alimi?ats=5"),
              ("yerel", "Yerel Yönetimler (belediye ilan duyuruları)", "https://yerelyonetimler.csb.gov.tr/duyurular")]
    tr_when = "—"
    if remote.get("time"):
        try:
            tr_when = dt.datetime.fromisoformat(remote["time"]).strftime("%d.%m %H:%M")
        except ValueError:
            pass
    for n, (key, name, url) in enumerate(TR_SRC):
        stx = tr_stats.get(key) or {}
        if tr_age is None:
            note = "Bilgisayarındaki tarayıcıdan henüz veri gelmedi."
        elif tr_age > 3:
            note = f"Son veri {tr_age} gün önce geldi; bilgisayar kapalı ya da tarama durmuş olabilir."
        else:
            note = (f"{stx.get('new', 0)} ilan eklendi, {stx.get('duplicate', 0)} tanesi başka kaynaktaki ilanla aynıydı (resmî bağlantısı eklendi)"
                    + (f"; {stx['thin']} ilanın yalnızca başlığı ve tarihi okunabildi" if stx.get("thin") else "") + ".")
        sources.append({"id": "tr-" + key, "order": 7 + n, "name": name, "url": url, "kind": "Resmî (bilgisayarından, Türkiye'den)",
                        "found": stx.get("items", "—") if tr_age is not None else "—", "lastScanLabel": tr_when, "note": note})
    if errors:
        sources.append({"id": "errors", "order": 20, "name": "Tarama hataları", "url": "", "kind": "Bilgi", "found": len(errors),
                        "lastScanLabel": now.strftime("%d.%m %H:%M"), "note": " | ".join(errors[:5])[:600]})
    out = {
        "generatedAt": now.isoformat(timespec="seconds"),
        "jobs": sorted(jobs.values(), key=lambda j: j.get("endDate") or "9999"),
        "events": events,
        "news": news[:80],
        "sources": sources,
        "scan": {"lastRun": now.isoformat(timespec="seconds"), "lastRunLabel": now.strftime("%d.%m.%Y %H:%M"),
                 "nextRunLabel": next_run.strftime("%d.%m %H:%M") + " civarı", "summary": summary,
                 "method": "Her sabah GitHub Actions ile otomatik çalışır (Claude kullanmaz). Profilin ve işaretlerin GitHub'daki gizli eşitleme kaydından okunur: kpss.digital, memurlar.net ve bilgisayarından gelen resmî portal (Kamu İlan, Kariyer Kapısı, İŞKUR, ilan.gov.tr, Yerel Yönetimler) ilanları ile ÖSYM duyuruları okunur, şartlar profilinle karşılaştırılır, özet Telegram'a gönderilir ve bu sayfanın verisi güncellenir.",
                 "notify": "Telegram"},
    }

    sent = False
    sent_info = jload(DATA / "report_sent.json", {})
    already = auto and sent_info.get("date") == today.isoformat()
    if dry or already:
        print(text if dry else "Bugünün raporu zaten gönderildi; yalnızca uygulama güncellendi.")
    elif os.environ.get("TELEGRAM_BOT_TOKEN"):
        try:
            telegram.send(text)
            sent = True
            jsave(DATA / "report_sent.json", {"date": today.isoformat(), "at": dt.datetime.now(TZ).isoformat(timespec="seconds")})
            for j in new_good + new_thin:
                notified.setdefault(j["id"], []).append("new")
        except Exception as e:
            errors.append(f"Telegram: {e}")
    else:
        errors.append("TELEGRAM_BOT_TOKEN tanımlı değil")
    out["scan"]["notify"] = "Telegram özeti gönderildi." if sent else ("Deneme çalıştırması" if dry else "Bugünün Telegram özeti daha önce gönderildi." if already else "Telegram'a gönderilemedi: " + "; ".join(e for e in errors if "Telegram" in e or "TOKEN" in e))

    jsave(SITE / "data.json", out)
    jsave(DATA / "first_seen.json", {k: v for k, v in first_seen.items() if k in jobs})
    jsave(DATA / "notified.json", {k: v for k, v in notified.items() if k in jobs})
    jsave(DATA / "osym_seen.json", sorted(osym_seen))
    status.update({"jobs": len(jobs), "active": len(active), "full": len(full), "part": len(part),
                   "new_good": len(new_good), "soon": len(soon), "applied": len(applied), "tracked": len(tracked), "sent": sent, "errors": errors[:20]})
    return status


def main() -> None:
    dry = "--dry-run" in sys.argv
    auto = "--auto" in sys.argv   # zamanlanmış / bilgisayardan gelen çalıştırma: günde en fazla bir rapor
    status = {}
    try:
        status = run(dry, auto)
        status["ok"] = True
    except Exception as e:
        status = {"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}
        raise
    finally:
        jsave(DATA / "last_run.json", status)
        print(json.dumps(status, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
