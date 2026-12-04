#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""telegram_connect.py — يستنى أول رسالة /start للبوت، يسجل chat_id أوتوماتيك، ويبعت رسالة ترحيب."""
import json, os, time, urllib.parse, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(BASE, "config.json")


def api(token, m, p=None):
    d = urllib.parse.urlencode(p or {}).encode()
    return json.loads(urllib.request.urlopen(
        urllib.request.Request(f"https://api.telegram.org/bot{token}/{m}", data=d), timeout=25).read().decode())


def save(chat_id, cfg):
    cfg["notify"]["telegram"]["chat_id"] = str(chat_id)
    json.dump(cfg, open(CFG, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def main():
    cfg = json.load(open(CFG, encoding="utf-8"))
    token = cfg["notify"]["telegram"]["bot_token"]
    print("مستني /start على @rezqkbot …")
    for i in range(720):  # لحد ساعة
        try:
            for u in api(token, "getUpdates").get("result", []):
                m = u.get("message") or u.get("channel_post") or {}
                ch = m.get("chat") or {}
                if not ch.get("id"):
                    continue
                cid = str(ch["id"])
                if cfg["notify"]["telegram"].get("chat_id") == cid:
                    continue
                save(cid, cfg)
                name = ch.get("first_name") or ch.get("title") or ""
                print(f"✅ اتقفل chat_id = {cid} ({name})")
                api(token, "sendMessage", {
                    "chat_id": cid,
                    "text": ("أهلاً بيك 👋\nأنا بوت «باب رزق» — بدور 24/7 على وظائف "
                             "<b>مدرس دراسات اجتماعية / تاريخ</b> في القاهرة الكبرى.\n\n"
                             "من دلوقتي هبعتلك رسالة هنا أول ما تنزل وظيفة جديدة "
                             "(الاسم + المدرسة + المكان + لينك التقديم).\n\n"
                             "البوت بيلف على LinkedIn وBayt وWuzzuf وتنقيب وإعلانات المدارس كل 30 دقيقة."),
                    "parse_mode": "HTML", "disable_web_page_preview": "true",
                })
                return
        except Exception as e:
            print("…", str(e)[:80])
        time.sleep(5)
    print("مفيش /start لحد الآن")


if __name__ == "__main__":
    main()
