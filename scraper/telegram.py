"""Telegram Bot API (yalnızca standart kütüphane)."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.telegram.org/bot{token}/{method}"
CHAT_FILE = Path(__file__).resolve().parent.parent / "data" / "chat_id.txt"


def _call(method: str, params: dict) -> dict:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    data = urllib.parse.urlencode(params).encode()
    try:
        with urllib.request.urlopen(API.format(token=token, method=method), data=data, timeout=20) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]   # token'ı sızdırmamak için yalnızca açıklama
        raise RuntimeError(f"Telegram {method} HTTP {e.code}: {detail}") from None


def chat_id() -> str:
    if os.environ.get("TELEGRAM_CHAT_ID"):
        return os.environ["TELEGRAM_CHAT_ID"].strip()
    if CHAT_FILE.exists() and CHAT_FILE.read_text().strip():
        return CHAT_FILE.read_text().strip()
    for u in reversed(_call("getUpdates", {}).get("result", [])):
        msg = u.get("message") or u.get("edited_message")
        if msg:
            cid = str(msg["chat"]["id"])
            CHAT_FILE.parent.mkdir(exist_ok=True)
            CHAT_FILE.write_text(cid)
            return cid
    raise RuntimeError("Sohbet bulunamadı: Telegram'da bota bir mesaj gönder.")


def send(text: str) -> None:
    cid = chat_id()
    chunk = ""
    for line in text.split("\n"):
        if len(chunk) + len(line) + 1 > 3900:
            _call("sendMessage", {"chat_id": cid, "text": chunk, "parse_mode": "HTML", "disable_web_page_preview": "true"})
            chunk = ""
        chunk += line + "\n"
    if chunk.strip():
        _call("sendMessage", {"chat_id": cid, "text": chunk, "parse_mode": "HTML", "disable_web_page_preview": "true"})
