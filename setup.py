#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""setup.py — معالج تفعيل الإشعارات (تليجرام / واتساب) بشكل تفاعلي.

شغّله:  python3 setup.py
"""
import json
import os
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(BASE, "config.json")


def api(token, method, params=None):
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = urllib.parse.urlencode(params or {}).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=25) as r:
        return json.loads(r.read().decode())


def main():
    cfg = json.load(open(CFG, encoding="utf-8"))
    cfg.setdefault("notify", {})

    print("=" * 58)
    print(" تفعيل إشعارات تليجرام")
    print("=" * 58)
    print("1) افتح تليجرام → @BotFather → /newbot → خد التوكن")
    print("2) ابعت /start للبوت الجديد بتاعك")
    token = input("\nالصق توكن البوت (Enter للتخطي): ").strip()
    if token:
        try:
            me = api(token, "getMe")["result"]
            print(f"✅ اتصلنا بالبوت: @{me.get('username')}")
        except Exception as e:
            print("❌ التوكن غلط أو الشبكة:", e)
            token = ""
    if token:
        chat_id = ""
        try:
            upd = api(token, "getUpdates")["result"]
            chats = {}
            for u in upd:
                ch = ((u.get("message") or {}).get("chat") or {})
                if ch.get("id"):
                    chats[ch["id"]] = ch.get("username") or ch.get("first_name") or ""
            if chats:
                print("\nالمحادثات اللي لقتها:")
                for i, n in chats.items():
                    print(f"   chat_id = {i}   ({n})")
                chat_id = str(list(chats)[0])
            else:
                print("\n⚠️ مفيش رسائل. افتح البوت وابعت /start ثم اضغط Enter.")
                input()
                upd = api(token, "getUpdates")["result"]
                for u in upd:
                    ch = ((u.get("message") or {}).get("chat") or {})
                    if ch.get("id"):
                        chat_id = str(ch["id"])
                        break
        except Exception as e:
            print("خطأ في قراءة الرسائل:", e)
        if not chat_id:
            chat_id = input("اكتب chat_id يدويًا (Enter للتخطي): ").strip()
        if chat_id:
            cfg["notify"]["telegram"] = {"bot_token": token, "chat_id": chat_id}
            try:
                r = api(token, "sendMessage", {
                    "chat_id": chat_id,
                    "text": "✅ تم التفعيل! هبعتلك هنا كل وظيفة جديدة لمدرس دراسات اجتماعية/تاريخ في القاهرة.",
                })
                print("✅ بعتنا رسالة تجريبية — بص على تليجرام" if r.get("ok") else "⚠️ فشل الإرسال")
            except Exception as e:
                print("⚠️ فشل الإرسال:", e)

    print("\n" + "=" * 58)
    print(" واتساب (اختياري — CallMeBot)")
    print("=" * 58)
    print("ضيف +34 644 51 95 23 عندك وابعتله: I allow callmebot to send me messages")
    phone = input("رقم واتساب بالصيغة الدولية (+2010...) أو Enter للتخطي: ").strip()
    if phone:
        key = input("الـ apikey اللي وصلك: ").strip()
        if key:
            cfg["notify"]["whatsapp"] = {"callmebot_phone": phone, "callmebot_apikey": key}
            url = ("https://api.callmebot.com/whatsapp.php?"
                   + urllib.parse.urlencode({"phone": phone, "text": "✅ تم تفعيل بوت الوظائف", "apikey": key}))
            try:
                body = urllib.request.urlopen(url, timeout=25).read().decode(errors="replace")
                print("✅ اتبعتت رسالة واتساب" if "message" in body.lower() or "queued" in body.lower()
                      else f"⚠️ رد الخدمة: {body[:120]}")
            except Exception as e:
                print("⚠️ فشل:", e)

    json.dump(cfg, open(CFG, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("\n💾 اتخزن في config.json — البوت هيلتقط الإعدادات في الدورة الجاية أوتوماتيك.")


if __name__ == "__main__":
    main()
