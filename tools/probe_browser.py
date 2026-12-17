"""Tanı 3: ilan.gov.tr personel kategorisi + ilan ayrıntısı API'si, İŞKUR liste, Kariyer Kapısı adresi."""
import asyncio, json, urllib.request
from pathlib import Path
from playwright.async_api import async_playwright

OUT = Path("data/debug3"); OUT.mkdir(parents=True, exist_ok=True)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def api(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode()
    except Exception as e:
        return "ERR " + str(e)


def main_api():
    o = {}
    o["menu"] = api("https://www.ilan.gov.tr/api/api/services/app/AdHomePage/GetRichMenuStats")
    for k, body in {"txv8": {"keys": {"txv": [8]}, "skipCount": 0, "maxResultCount": 5},
                    "ats5": {"keys": {"ats": [5]}, "skipCount": 0, "maxResultCount": 5},
                    "at5": {"keys": {"at": [5]}, "skipCount": 0, "maxResultCount": 5}}.items():
        o[k] = api("https://www.ilan.gov.tr/api/api/services/app/Ad/AdsByFilter", body)[:6000]
    (OUT / "ilangov_api_direct.json").write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8")


async def capture(browser, name, url, clicks=()):
    ctx = await browser.new_context(locale="tr-TR", timezone_id="Europe/Istanbul", user_agent=UA)
    page = await ctx.new_page()
    apis = []

    async def on_resp(r):
        if "ilan.gov.tr/api" in r.url or r.request.resource_type in ("xhr", "fetch"):
            try:
                body = (await r.text())[:8000]
            except Exception:
                body = ""
            apis.append({"url": r.url, "method": r.request.method, "status": r.status, "post": (r.request.post_data or "")[:800], "body": body})
    page.on("response", on_resp)
    info = {"url": url}
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        try:
            await page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        for sel in clicks:
            try:
                await page.click(sel, timeout=10000)
                await page.wait_for_timeout(4000)
            except Exception as e:
                info.setdefault("click_err", []).append(f"{sel}: {str(e)[:120]}")
        info["final_url"] = page.url
        (OUT / f"{name}.txt").write_text((await page.inner_text("body"))[:60000], encoding="utf-8")
        (OUT / f"{name}.html").write_text(await page.content(), encoding="utf-8")
        links = await page.eval_on_selector_all("a[href]", "els=>els.map(e=>[e.href,(e.innerText||'').trim().slice(0,120)])")
        (OUT / f"{name}_links.json").write_text(json.dumps(links, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        info["error"] = str(e)[:300]
    (OUT / f"{name}_api.json").write_text(json.dumps([a for a in apis if "Banner" not in a["url"]][:60], ensure_ascii=False, indent=1), encoding="utf-8")
    await ctx.close()
    return info


async def main():
    main_api()
    s = {}
    async with async_playwright() as p:
        b = await p.chromium.launch()
        s["ilangov_personel"] = await capture(b, "ilangov_personel", "https://www.ilan.gov.tr/", ["text=PERSONEL ALIMI"])
        s["ilangov_detail"] = await capture(b, "ilangov_detail", "https://www.ilan.gov.tr/", ["text=PERSONEL ALIMI", "a[href*='/ilan/']:below(:text('Toplam'))"])
        s["iskur_memur"] = await capture(b, "iskur_memur", "https://www.iskur.gov.tr/ilanlar/kamu-memur-alim-ilanlari/")
        for n, u in {"kk1": "https://kariyerkapisi.gov.tr/", "kk2": "https://isealim.kariyerkapisi.gov.tr/", "kk3": "https://kariyerkapisi.gov.tr/IlanDetay?i=23e7a18e-d4dc-4da0-b402-5048c419dd4f"}.items():
            s[n] = await capture(b, n, u)
        await b.close()
    (OUT / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")

asyncio.run(main())
