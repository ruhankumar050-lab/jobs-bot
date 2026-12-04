#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
userbot_scan.py — قراءة جروباتك في تليجرام بحسابك الشخصي (بدون بوت وبدون أدمن ولا موافقة حد)

الفكرة: إنت عضو في الجروبات بالفعل — فالبرنامج يدخل بحسابك (زي تطبيق تليجرام على جهاز جديد)
ويقرأ الرسايل اللي إنت شايفها أصلًا، ويفلترها ويسلّمها للبوت.

الخطوات (مرة واحدة بس):
  1) هات api_id و api_hash من https://my.telegram.org  (API development tools)
     وحطهم في config.json →  "userbot": { "api_id": 123456, "api_hash": "xxxx" }
  2) python3 userbot_scan.py --login --phone +2010XXXXXXXX
  3) python3 userbot_scan.py --verify 12345        # الكود اللي هيوصلك في تليجرام
  4) python3 userbot_scan.py --list                # يعرض الجروبات/القنوات اللي يقدر يقراها
  5) python3 userbot_scan.py --scan                # يقرأ ويطلع الوظائف في userbot_jobs.json
     (البوت بيقرأ الملف ده أوتوماتيك كل دورة)

⚠️ ملف userbot.session = مفتاح حسابك. متشاركوش ومتحطوش على جيتهاب.
"""
import argparse
import asyncio
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(BASE, "config.json")
SESSION = os.path.join(BASE, "userbot.session")
OUT = os.path.join(BASE, "userbot_jobs.json")
CAIRO = timezone(timedelta(hours=2))


def cfg():
    with open(CFG, encoding="utf-8") as f:
        return json.load(f)


def ub(c):
    u = c.get("userbot", {})
    api_id, api_hash = u.get("api_id"), u.get("api_hash")
    if not api_id or not api_hash or str(api_id).startswith("PUT_"):
        print("❌ لازم تحط api_id و api_hash في config.json → userbot")
        print("   من https://my.telegram.org → API development tools")
        sys.exit(1)
    return int(api_id), str(api_hash), u


def make_client(api_id, api_hash):
    from telethon import TelegramClient
    return TelegramClient(SESSION, api_id, api_hash, device_model="JobBot",
                          system_version="Linux", app_version="1.0")


# ------------------------------------------------------------------ تسجيل الدخول
async def do_login(phone):
    from telethon.errors import SessionPasswordNeededError
    c = cfg()
    api_id, api_hash, u = ub(c)
    client = make_client(api_id, api_hash)
    await client.connect()
    if await client.is_user_authorized():
        me = await client.get_me()
        print(f"✅ الحساب متسجل بالفعل: {me.first_name} (@{me.username})")
        await client.disconnect()
        return
    sent = await client.send_code_request(phone)
    print(f"📲 بعتنا كود على تليجرام لرقم {phone}")
    print("   شغّل: python3 userbot_scan.py --verify XXXXX")
    # نحفظ الـ phone_hash مؤقتًا
    with open(os.path.join(BASE, ".ub_pending.json"), "w") as f:
        json.dump({"phone": phone, "hash": sent.phone_code_hash}, f)
    await client.disconnect()


async def do_verify(code):
    from telethon.errors import SessionPasswordNeededError
    c = cfg()
    api_id, api_hash, u = ub(c)
    pend = json.load(open(os.path.join(BASE, ".ub_pending.json"))) if os.path.exists(
        os.path.join(BASE, ".ub_pending.json")) else {}
    if not pend:
        print("❌ مفيش عملية تسجيل مبدوءة. شغّل --login الأول.")
        return
    client = make_client(api_id, api_hash)
    await client.connect()
    try:
        await client.sign_in(pend["phone"], code, phone_code_hash=pend["hash"])
    except SessionPasswordNeededError:
        pwd = input("الحساب عليه تحقق بخطوتين — اكتب كلمة السر (مش هتتطبع): ")
        await client.sign_in(password=pwd)
    me = await client.get_me()
    print(f"✅ تم التسجيل: {me.first_name} (@{me.username}) — الملف: userbot.session")
    os.remove(os.path.join(BASE, ".ub_pending.json"))
    await client.disconnect()


# ---------------------------------------------------------------------- القائمة
async def do_list():
    c = cfg()
    api_id, api_hash, u = ub(c)
    client = make_client(api_id, api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        print("❌ مش متسجل. شغّل --login --phone +2010...")
        return
    print(f"{'النوع':<8} {'الاسم':<45} {'يوزر'}")
    print("-" * 90)
    n = 0
    async for d in client.iter_dialogs():
        if d.is_group or d.is_channel:
            n += 1
            kind = "قناة" if getattr(d.entity, "broadcast", False) else ("جروب" if d.is_group else "قناة")
            user = getattr(d.entity, "username", None) or "خاص"
            print(f"{kind:<8} {d.name[:44]:<45} @{user}")
    print("-" * 90)
    print(f"إجمالي: {n} جروب/قناة — البرنامج بيقدر يقرا كل دول.")
    await client.disconnect()


# ----------------------------------------------------------------------- القراءة
async def do_scan(days=3, limit=80, quiet=False):
    c = cfg()
    api_id, api_hash, u = ub(c)
    only = [x.lower().replace("@", "") for x in u.get("only_chats", [])]
    skip = [x.lower().replace("@", "") for x in u.get("skip_chats", [])]
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    client = make_client(api_id, api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        print("❌ الحساب مش متسجل. شغّل --login الأول.")
        return []
    jobs = []
    chats = 0
    async for d in client.iter_dialogs():
        if not (d.is_group or d.is_channel):
            continue
        name = (d.name or "").lower()
        username = (getattr(d.entity, "username", "") or "").lower()
        if only and not any(o in name or o == username for o in only):
            continue
        if skip and any(s in name or s == username for s in skip):
            continue
        chats += 1
        try:
            msgs = await client.get_messages(d.entity, limit=limit)
        except Exception:
            continue
        for m in msgs:
            text = (m.message or "") if hasattr(m, "message") else ""
            if not text or len(text) < 15:
                continue
            mdate = getattr(m, "date", None)
            if mdate and mdate < cutoff:
                continue
            if username:
                link = f"https://t.me/{username}/{m.id}"
            else:
                cid = str(getattr(d.entity, "id", ""))
                link = f"https://t.me/c/{cid}/{m.id}"
            lines = [x.strip() for x in text.split("\n") if x.strip()]
            title = (lines[0] if lines else text)[:110]
            if len(title) < 25 and len(lines) > 1:
                title = (lines[0] + " — " + lines[1])[:110]
            jobs.append({
                "source": "تليجرام/" + (d.name or "")[:20],
                "title": title,
                "company": "",
                "location": "",
                "url": link,
                "posted": mdate.astimezone(CAIRO).strftime("%Y-%m-%d") if mdate else "",
                "snippet": text[:500],
                "chat": d.name or "",
            })
    await client.disconnect()

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"scanned_at": datetime.now(CAIRO).strftime("%Y-%m-%d %H:%M"),
                   "chats": chats, "messages": len(jobs), "jobs": jobs}, f, ensure_ascii=False)
    if not quiet:
        print(f"✅ اتقرأ {len(jobs)} رسالة من {chats} جروب/قناة → {OUT}")
    return jobs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--login", action="store_true")
    ap.add_argument("--phone", default="")
    ap.add_argument("--verify", default="")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--limit", type=int, default=80)
    a = ap.parse_args()
    try:
        import telethon  # noqa
    except ImportError:
        print("محتاج مكتبة: pip install telethon")
        return
    if a.login:
        if not a.phone:
            print("اكتب الرقم: python3 userbot_scan.py --login --phone +2010XXXXXXXX")
            return
        asyncio.run(do_login(a.phone))
    elif a.verify:
        asyncio.run(do_verify(a.verify))
    elif a.list:
        asyncio.run(do_list())
    elif a.scan:
        asyncio.run(do_scan(a.days, a.limit))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
