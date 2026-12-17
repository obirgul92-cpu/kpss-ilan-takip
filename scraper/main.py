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

from . import fetch, kpssdigital, telegram
from .evaluate import evaluate
from .text import clean, fold

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SITE = ROOT / "site"
TZ = ZoneInfo("Europe/Istanbul")
SITE_URL = os.environ.get("SITE_URL", "https://obirgul92-cpu.github.io/kpss-ilan-takip/")
MAX_DETAILS = int(os.environ.get("MAX_DETAILS", "120"))
KEEP_EXPIRED_DAYS = 21
OSYM_URLS = ["https://www.osym.gov.tr/", "https://osym.gov.tr/Duyurular/Index"]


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


def osym_announcements(errors: list) -> list[dict]:
    out = []
    for u in OSYM_URLS:
        try:
            h = fetch.get(u)
        except Exception as e:
            errors.append(f"ÖSYM {u}: {e}")
            continue
        for m in re.finditer(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', h, flags=re.S | re.I):
            t = clean(m.group(2))
            f = fold(t)
            if "kpss" in f and any(w in f for w in ("tercih", "kilavuz", "yerlestirme sonuc")) and 10 < len(t) < 200:
                href = m.group(1)
                if href.startswith("/"):
                    href = "https://www.osym.gov.tr" + href
                if not href.startswith("https://"):
                    continue
                key = fold(t)[:120]
                if key not in [o["key"] for o in out]:
                    out.append({"key": key, "title": t, "url": href})
        if out:
            break
    return out


def run(dry: bool) -> dict:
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

    # 2) Elle eklenenler (data/manual.json): süresi geçmediyse tut
    for j in jload(DATA / "manual.json", []):
        jobs.setdefault(j["id"], j)

    # 3) Önceki taramadan kalan, artık listede olmayanlar
    for jid, j in prev_jobs.items():
        if jid in jobs:
            continue
        end = j.get("endDate")
        if end and dt.date.fromisoformat(end) >= today - dt.timedelta(days=KEEP_EXPIRED_DAYS):
            jobs[jid] = j

    for jid, j in jobs.items():
        first_seen.setdefault(jid, j.get("addedAt") or today.isoformat())
        j["addedAt"] = first_seen[jid]
        j["archived"] = bool(j.get("endDate") and dt.date.fromisoformat(j["endDate"]) < today)
        j.pop("status_text", None)

    # 4) ÖSYM duyuruları
    events = [e for e in prev.get("events", []) if e.get("date", "9999") >= (today - dt.timedelta(days=30)).isoformat()]
    new_osym = []
    for a in osym_announcements(errors):
        if a["key"] not in osym_seen:
            osym_seen.add(a["key"])
            new_osym.append(a)
            events.append({"id": "osym-" + re.sub(r"[^a-z0-9]+", "-", a["key"])[:60], "date": today.isoformat(),
                           "title": a["title"], "url": a["url"], "note": "ÖSYM duyurusu"})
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
    new_good = [j for j in active if j["addedAt"] == today.isoformat() and ev[j["id"]][0] != "no"
                and "new" not in notified.get(j["id"], [])]
    soon = [j for j in active if ev[j["id"]][0] != "no" and days(j) is not None and 0 <= days(j) <= 3 and not ((start_in(j) or 0) > 0)]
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
    if new_good:
        msg.append("\n🆕 <b>Yeni uygun / kısmen uygun ilanlar</b>")
        msg += [line(j) for j in sorted(new_good, key=lambda j: days(j) or 999)]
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
    if not (new_good or soon or new_osym):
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
    sources = [
        {"id": "kpss-digital", "order": 1, "name": "kpss.digital (" + level.lower() + " ilanları)", "url": list_url, "kind": "Derleme (Kamu İlan Portalı kaynaklı)",
         "found": len(links), "lastScanLabel": now.strftime("%d.%m %H:%M"),
         "note": f"{status['parsed']} ilanın ayrıntısı okundu" + (f", {parsed_fail} okunamadı" if parsed_fail else "")},
        {"id": "osym", "order": 2, "name": "ÖSYM duyuruları", "url": "https://www.osym.gov.tr/", "kind": "Resmî", "found": len(new_osym),
         "lastScanLabel": now.strftime("%d.%m %H:%M"), "note": "KPSS tercih/kılavuz duyuruları izleniyor; yenisi çıkınca Telegram'a yazılır."},
        {"id": "kamu-ilan", "order": 3, "name": "Kamu İlan Portalı", "url": "https://kamuilan.sbb.gov.tr/", "kind": "Resmî", "found": "—",
         "lastScanLabel": "—", "note": "Her ilandaki 'Resmî ilan' bağlantısı buraya ya da kurumun sayfasına gider."},
    ]
    if errors:
        sources.append({"id": "errors", "order": 9, "name": "Tarama hataları", "url": "", "kind": "Bilgi", "found": len(errors),
                        "lastScanLabel": now.strftime("%d.%m %H:%M"), "note": " | ".join(errors[:5])[:600]})
    out = {
        "generatedAt": now.isoformat(timespec="seconds"),
        "jobs": sorted(jobs.values(), key=lambda j: j.get("endDate") or "9999"),
        "events": events,
        "sources": sources,
        "scan": {"lastRun": now.isoformat(timespec="seconds"), "lastRunLabel": now.strftime("%d.%m.%Y %H:%M"),
                 "nextRunLabel": next_run.strftime("%d.%m %H:%M") + " civarı", "summary": summary,
                 "method": "Her sabah GitHub Actions ile otomatik çalışır (Claude kullanmaz). Profilin ve işaretlerin GitHub'daki gizli eşitleme kaydından okunur: kpss.digital'deki açık ilanlar ve ÖSYM duyuruları okunur, şartlar profilinle karşılaştırılır, özet Telegram'a gönderilir ve bu sayfanın verisi güncellenir.",
                 "notify": "Telegram"},
    }

    sent = False
    if dry:
        print(text)
    elif os.environ.get("TELEGRAM_BOT_TOKEN"):
        try:
            telegram.send(text)
            sent = True
            for j in new_good:
                notified.setdefault(j["id"], []).append("new")
        except Exception as e:
            errors.append(f"Telegram: {e}")
    else:
        errors.append("TELEGRAM_BOT_TOKEN tanımlı değil")
    out["scan"]["notify"] = "Telegram özeti gönderildi." if sent else ("Deneme çalıştırması" if dry else "Telegram'a gönderilemedi: " + "; ".join(e for e in errors if "Telegram" in e or "TOKEN" in e))

    jsave(SITE / "data.json", out)
    jsave(DATA / "first_seen.json", {k: v for k, v in first_seen.items() if k in jobs})
    jsave(DATA / "notified.json", {k: v for k, v in notified.items() if k in jobs})
    jsave(DATA / "osym_seen.json", sorted(osym_seen))
    status.update({"jobs": len(jobs), "active": len(active), "full": len(full), "part": len(part),
                   "new_good": len(new_good), "soon": len(soon), "applied": len(applied), "tracked": len(tracked), "sent": sent, "errors": errors[:20]})
    return status


def main() -> None:
    dry = "--dry-run" in sys.argv
    status = {}
    try:
        status = run(dry)
        status["ok"] = True
    except Exception as e:
        status = {"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}
        raise
    finally:
        jsave(DATA / "last_run.json", status)
        print(json.dumps(status, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
