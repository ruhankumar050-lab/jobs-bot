#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""setup_userbot.py — معالج واحد يعمل كل حاجة لوحده:
   api_id/api_hash → تسجيل دخول → كود → قائمة الجروبات → قراءة تجريبية

شغّله:  python3 setup_userbot.py
"""
import json
import os
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(BASE, "config.json")
PY = sys.executable


def load():
    with open(CFG, encoding="utf-8") as f:
        return json.load(f)


def save(c):
    with open(CFG, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=2)


def run(args):
    return subprocess.run([PY, os.path.join(BASE, "userbot_scan.py")] + args, cwd=BASE).returncode


def line():
    print("─" * 62)


def main():
    c = load()
    u = c.setdefault("userbot", {})
    line()
    print(" 🤖  معالج قراءة جروبات تليجرام بحسابك الشخصي (قراءة فقط)")
    line()
    print("الخطوة دي بتخلي البرنامج يقرأ الجروبات اللي إنت عضو فيها — من غير بوت ومن غير أدمن.\n")

    # 1) api_id / api_hash
    if not u.get("api_id") or str(u.get("api_id")).startswith("PUT_"):
        print("1️⃣  محتاج api_id و api_hash:")
        print("    افتح من المتصفح:  https://my.telegram.org")
        print("    اكتب رقم موبايلك (بصيغة +2010…) → هيوصلك كود في تليجرام → اكتبه")
        print("    بعدها اضغط: API development tools")
        print("    اكتب أي اسم للتطبيق (مثلاً: jobbot) و Short name (مثلاً: jobbot) → Create")
        print("    هتلاقي مكتوب: App api_id  و  App api_hash\n")
        a = input("    الصق api_id هنا: ").strip()
        h = input("    الصق api_hash هنا: ").strip()
        if not a.isdigit() or len(h) < 20:
            print("❌ الأرقام مش مظبوطة. جرّب تاني.")
            return
        u["api_id"] = int(a)
        u["api_hash"] = h
        u["enabled"] = True
        save(c)
        print("✅ اتخزنوا في config.json\n")

    # 2) تسجيل الدخول
    if not os.path.exists(os.path.join(BASE, "userbot.session")):
        print("2️⃣  تسجيل الدخول بحسابك:")
        phone = input("    اكتب رقمك بالصيغة الدولية (مثال +201012345678): ").strip()
        if not phone.startswith("+"):
            phone = "+" + phone.lstrip("0")
        if run(["--login", "--phone", phone]) != 0:
            print("❌ حصلت مشكلة. تأكد من api_id/api_hash والرقم.")
            return
        code = input("\n    اكتب الكود اللي وصلك في تليجرام: ").strip()
        if run(["--verify", code]) != 0:
            return
        print()
    else:
        print("2️⃣  الحساب متسجل بالفعل ✅\n")

    # 3) قائمة الجروبات
    line()
    print("3️⃣  الجروبات/القنوات اللي البرنامج يقدر يقراها:")
    line()
    run(["--list"])

    # 4) قراءة تجريبية
    line()
    print("4️⃣  قراءة تجريبية (آخر 3 أيام):")
    line()
    run(["--scan", "--days", "3"])
    print("\n✅ خلص! البوت هيقرأ الجروبات دي أوتوماتيك كل دورة (25 دقيقة).")
    print("   عايز تحدد جروبات معينة بس؟ عدّل config.json → userbot.only_chats")
    print("   تشغيل البوت: python3 bot.py      (أو ./run.sh للبوت + اللوحة)")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nاتلغى.")
