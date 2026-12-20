import json, os, urllib.parse, urllib.request

MAKS = 4000  # Telegram tillater 4096 tegn per melding


def send(tekst):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("Telegram er ikke satt opp (TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID mangler). Melding:\n" + tekst)
        return False
    deler, del_ = [], ""
    for linje in tekst.split("\n"):
        if len(del_) + len(linje) + 1 > MAKS:
            deler.append(del_); del_ = ""
        del_ += linje + "\n"
    deler.append(del_)
    for d in deler:
        data = urllib.parse.urlencode({"chat_id": chat, "text": d, "parse_mode": "HTML",
                                       "disable_web_page_preview": "true"}).encode()
        req = f"https://api.telegram.org/bot{token}/sendMessage"
        with urllib.request.urlopen(urllib.request.Request(req, data=data), timeout=30) as s:
            if not json.loads(s.read()).get("ok"):
                raise RuntimeError("Telegram svarte ikke ok")
    return True
