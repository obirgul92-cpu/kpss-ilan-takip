"""Tanı: siteleri gerçek Chrome ile açar, görünen metni ve arka plandaki JSON isteklerini kaydeder."""
import asyncio, json, re
from pathlib import Path
from playwright.async_api import async_playwright

URLS = {
    "ilangov": "https://www.ilan.gov.tr/ilan/kategori/9/personel-alimlari",
    "iskur_memur": "https://www.iskur.gov.tr/ilanlar/kamu-memur-alim-ilanlari/",
    "iskur_isci": "https://www.iskur.gov.tr/ilanlar/kurumdisi-kamu-isci-alim-ilanlari/",
    "kamuilan": "https://kamuilan.sbb.gov.tr/",
    "kariyer1": "https://isealimkariyerkapisi.cbiko.gov.tr/",
    "kariyer2": "https://kariyerkapisi.cbiko.gov.tr/",
    "kariyer3": "https://www.kariyerkapisi.gov.tr/",
    "yerel": "https://yerelyonetimler.csb.gov.tr/",
}
OUT = Path("data/debug2"); OUT.mkdir(parents=True, exist_ok=True)


async def one(browser, name, url, summary):
    ctx = await browser.new_context(locale="tr-TR", timezone_id="Europe/Istanbul",
                                    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
    page = await ctx.new_page()
    apis = []

    async def on_resp(r):
        ct = r.headers.get("content-type", "")
        if r.request.resource_type in ("xhr", "fetch") or "json" in ct:
            body = ""
            try:
                body = (await r.text())[:3000]
            except Exception:
                pass
            apis.append({"url": r.url, "method": r.request.method, "status": r.status, "ct": ct,
                         "post": (r.request.post_data or "")[:800], "body": body})
    page.on("response", on_resp)
    info = {"url": url}
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        info["status"] = resp.status if resp else None
        try:
            await page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        await page.wait_for_timeout(3000)
        txt = await page.inner_text("body")
        info["text_len"] = len(txt)
        (OUT / f"{name}.txt").write_text(txt[:60000], encoding="utf-8")
        (OUT / f"{name}.html").write_text((await page.content())[:300000], encoding="utf-8")
        links = await page.eval_on_selector_all("a[href]", "els=>els.map(e=>[e.href,(e.innerText||'').trim().slice(0,120)])")
        (OUT / f"{name}_links.json").write_text(json.dumps(links[:600], ensure_ascii=False, indent=0), encoding="utf-8")
    except Exception as e:
        info["error"] = str(e)[:300]
    (OUT / f"{name}_api.json").write_text(json.dumps(apis[:80], ensure_ascii=False, indent=1), encoding="utf-8")
    info["api_count"] = len(apis)
    summary[name] = info
    await ctx.close()


async def main():
    summary = {}
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for n, u in URLS.items():
            await one(b, n, u, summary)
        await b.close()
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))

asyncio.run(main())
