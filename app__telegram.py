import json
import logging
import urllib.request

log = logging.getLogger("telegram")


def send(token, chat_id, text):
    if not token or not chat_id:
        log.warning("Telegram sin configurar; mensaje solo en logs:\n%s", text)
        return False
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps({"chat_id": chat_id, "text": text, "disable_web_page_preview": True}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status == 200
    except Exception as e:  # no exponer el token en logs
        log.error("Error enviando a Telegram: %s", type(e).__name__)
        return False
