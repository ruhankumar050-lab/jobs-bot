#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
deploy_github.py — ينشر البوت على GitHub Actions بالكامل بضغطة واحدة.

بيستخدم GitHub API:
  1) ينشئ المستودع (لو مش موجود)
  2) يرفع كل ملفات المشروع
  3) يحط الأسرار (TG_TOKEN / TG_CHAT) مشفّرة
  4) يفعّل الـWorkflow ويشغّله أول مرة
  5) يتابع النتيجة ويطبعها

الاستخدام:
  GH_TOKEN=ghp_xxx python3 deploy_github.py                 # مستودع عام اسمه jobs-bot
  GH_TOKEN=ghp_xxx python3 deploy_github.py --name my-bot --private
"""
import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.github.com"
SRC = os.path.dirname(os.path.abspath(__file__))
TG_TOKEN = "9175085663:AAHJSHP0nAos2f6o8r6Rn8CLO16DIx9Rp5I"
TG_CHAT = "1160166647"

SKIP = {"__pycache__", ".git", "userbot.session", ".ub_pending.json", "bot.log", "web.log",
        "userbot_jobs.json", "jobs.db-wal", "jobs.db-shm", ".github/workflows/deploy.yml"}


def call(method, path, token, data=None):
    url = path if path.startswith("http") else API + path
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if body:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            txt = r.read().decode()
            return (json.loads(txt) if txt.strip() else {}), r.status
    except urllib.error.HTTPError as e:
        txt = e.read().decode(errors="replace")
        try:
            return json.loads(txt), e.code
        except Exception:
            return {"raw": txt}, e.code


def sanitized_bytes(rel, full):
    """ملف config.json بيترفع من غير توكنات — الأسرار بتتحقن وقت التشغيل."""
    with open(full, "rb") as fh:
        raw = fh.read()
    if rel == "config.json":
        try:
            c = json.loads(raw.decode("utf-8"))
            n = c.setdefault("notify", {})
            n["telegram"] = {"bot_token": "", "chat_id": ""}
            n["whatsapp"] = {"callmebot_phone": "", "callmebot_apikey": ""}
            return json.dumps(c, ensure_ascii=False, indent=2).encode()
        except Exception:
            return raw
    return raw


def collect_files():
    out = []
    for root, dirs, files in os.walk(SRC):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
        for f in files:
            full = os.path.join(root, f)
            rel = os.path.relpath(full, SRC).replace("\\", "/")
            if rel in SKIP or rel.endswith((".pyc", ".session", ".log", ".out", ".pid")):
                continue
            if rel.startswith("userbot_jobs"):
                continue
            sz = os.path.getsize(full)
            if sz > 3_000_000:
                continue
            out.append((rel, full))
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="jobs-bot")
    ap.add_argument("--private", action="store_true")
    a = ap.parse_args()

    token = os.environ.get("GH_TOKEN", "").strip()
    if not token:
        print("❌ GH_TOKEN مش موجود")
        sys.exit(1)

    me, st = call("GET", "/user", token)
    if st != 200:
        print("❌ التوكن مش شغال:", me)
        sys.exit(1)
    owner = me["login"]
    print(f"👤 الحساب: {owner}")

    # 1) المستودع
    repo, st = call("GET", f"/repos/{owner}/{a.name}", token)
    if st == 200:
        print(f"📁 المستودع موجود بالفعل: {repo['html_url']}")
    else:
        repo, st = call("POST", "/user/repos", token, {
            "name": a.name,
            "description": "بوت البحث المستمر عن وظائف مدرس دراسات اجتماعية/تاريخ — القاهرة و6 أكتوبر",
            "private": bool(a.private),
            "auto_init": False,
            "has_issues": False,
            "has_wiki": False,
        })
        if st not in (200, 201):
            print("❌ فشل إنشاء المستودع:", repo)
            sys.exit(1)
        print(f"✅ ات عمل مستودع: {repo['html_url']}")
    branch = repo.get("default_branch") or "main"

    # 2) رفع الملفات
    files = collect_files()
    print(f"⬆️  برفع {len(files)} ملف…")
    ok = 0
    for rel, full in files:
        content = base64.b64encode(sanitized_bytes(rel, full)).decode()
        existing, st = call("GET", f"/repos/{owner}/{a.name}/contents/{urllib.parse.quote(rel)}", token)
        payload = {"message": f"add {rel}", "content": content, "branch": branch}
        if st == 200 and existing.get("sha"):
            payload["sha"] = existing["sha"]
        _, st2 = call("PUT", f"/repos/{owner}/{a.name}/contents/{urllib.parse.quote(rel)}", token, payload)
        if st2 in (200, 201):
            ok += 1
        else:
            print("   ⚠️", rel, st2)
    print(f"✅ اترفع {ok}/{len(files)} ملف")

    # 3) الأسرار (مشفّرة بمفتاح المستودع)
    try:
        from nacl import encoding, public
        key, st = call("GET", f"/repos/{owner}/{a.name}/actions/secrets/public-key", token)
        if st == 200:
            pk = public.PublicKey(key["key"].encode(), encoding.Base64Encoder())
            box = public.SealedBox(pk)
            for name, value in (("TG_TOKEN", TG_TOKEN), ("TG_CHAT", TG_CHAT)):
                enc = base64.b64encode(box.encrypt(value.encode())).decode()
                _, st2 = call("PUT", f"/repos/{owner}/{a.name}/actions/secrets/{name}", token,
                              {"encrypted_value": enc, "key_id": key["key_id"]})
                print(f"🔐 سر {name}: {'تم ✅' if st2 in (200, 201, 204) else 'فشل ' + str(st2)}")
        else:
            print("⚠️ مش قادر أجيب مفتاح الأسرار:", key)
    except ImportError:
        print("⚠️ PyNaCl مش متثبت — الأسرار محتاجة إضافة يدوية")

    # 4) تفعيل الـworkflow وتشغيله
    wf, st = call("PUT", f"/repos/{owner}/{a.name}/actions/permissions", token,
                  {"enabled": True, "allowed_actions": "all"})
    time.sleep(2)
    runs, st = call("POST", f"/repos/{owner}/{a.name}/actions/workflows/jobs.yml/dispatches", token,
                    {"ref": branch})
    if st in (204, 200):
        print("▶️  شغّلنا الـworkflow أول مرة")
    else:
        print("⚠️ تشغيل الـworkflow:", st, runs)

    # 5) متابعة النتيجة
    print("⏳ بستنى النتيجة…")
    for i in range(30):
        time.sleep(10)
        data, st = call("GET", f"/repos/{owner}/{a.name}/actions/runs?per_page=1", token)
        runs = (data or {}).get("workflow_runs", [])
        if runs:
            r = runs[0]
            if r["status"] == "completed":
                print(f"\n{'✅ نجح' if r['conclusion']=='success' else '❌ فشل'} — {r['html_url']}")
                break
            print(f"   … {r['status']} ({i*10}s)")
    print(f"\n🎉 المستودع: https://github.com/{owner}/{a.name}")
    print(f"   الأسرار: https://github.com/{owner}/{a.name}/settings/secrets/actions")
    print(f"   التشغيلات: https://github.com/{owner}/{a.name}/actions")


if __name__ == "__main__":
    main()
