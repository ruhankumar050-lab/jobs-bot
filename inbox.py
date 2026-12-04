#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
inbox.py — رادار الردود والفشل على سيرفرات GitHub (IMAP)
• أي مدرسة ترد → رسالة تليجرام فورًا
• أي إشعار فشل تسليم → يسجّل العنوان المعطوب ويشيله من الطابور (مش يزعجك)

نفس المتغيرين: GMAIL_USER + GMAIL_APP_PASS
"""
import email, imaplib, json, os, re, sys
from datetime import datetime
from email.header import decode_header, make_header

BASE = os.path.dirname(os.path.abspath(__file__))
QUEUE = os.path.join(BASE, "apply_queue.json")
BOUNCED = os.path.join(BASE, "bounced_addresses.txt")
STATE = os.path.join(BASE, "mailer_state.json")

USER = os.environ.get("GMAIL_USER", "").strip()
PASS = os.environ.get("GMAIL_APP_PASS", "").strip()
TG_TOKEN = os.environ.get("TG_TOKEN", "").strip()
TG_CHAT = os.environ.get("TG_CHAT", "").strip()

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
BOUNCE_HINTS = ("mailer-daemon", "postmaster", "delivery status notification",
                "undeliverable", "mail delivery failed", "failure notice")
AUTO_HINTS = ("out of office", "auto-reply", "automatic reply", "auto reply",
              "أجازة", "خارج المكتب")


def log(m):
    print(f"[{datetime.now():%Y-%m-%d %H:%M}] {m}", flush=True)


def tg(text):
    if not (TG_TOKEN and TG_CHAT):
        return
    try:
        import urllib.parse, urllib.request
        d = urllib.parse.urlencode({"chat_id": TG_CHAT, "text": text, "parse_mode": "HTML",
                                    "disable_web_page_preview": "true"}).encode()
        urllib.request.urlopen(urllib.request.Request(
            f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage", data=d), timeout=25)
    except Exception as e:
        log(f"tg: {e}")


def dec(v):
    try:
        return str(make_header(decode_header(v or "")))
    except Exception:
        return v or ""


def body_text(msg):
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                try:
                    return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8",
                                                                "replace")
                except Exception:
                    pass
        return ""
    try:
        return msg.get_payload(decode=True).decode(msg.get_content_charset() or "utf-8", "replace")
    except Exception:
        return ""


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main():
    if not (USER and PASS):
        log("مفيش صلاحيات جيميل — الفحص متوقف")
        return 0

    known = set()
    try:
        known = {l.strip().lower() for l in open(BOUNCED, encoding="utf-8") if "@" in l}
    except Exception:
        pass

    replies, bounces, fails = [], [], []

    try:
        M = imaplib.IMAP4_SSL("imap.gmail.com", timeout=60)
        M.login(USER, PASS)
        M.select("INBOX")
        typ, data = M.search(None, "UNSEEN")
        ids = data[0].split()[-40:]
        log(f"رسايل غير مقروءة: {len(data[0].split())} — بفحص {len(ids)}")
        for num in ids:
            typ, d = M.fetch(num, "(RFC822)")
            if typ != "OK" or not d or not isinstance(d[0], tuple):
                continue
            msg = email.message_from_bytes(d[0][1])
            frm = dec(msg.get("From")).lower()
            subj = dec(msg.get("Subject"))
            body = body_text(msg)
            blob = (subj + " " + body).lower()

            if "sultanhistory" in frm:
                continue

            if any(h in frm or h in blob[:400] for h in BOUNCE_HINTS):
                addrs = [a.lower() for a in EMAIL_RE.findall(body)
                         if "sultanhistory" not in a.lower() and "googlemail" not in a.lower()]
                for a in addrs:
                    if a not in known:
                        known.add(a)
                        fails.append(a)
                continue

            m = EMAIL_RE.search(frm)
            addr = m.group(0) if m else frm
            kind = "🤖 رد آلي" if any(h in blob for h in AUTO_HINTS) else "📬 <b>رد من مدرسة</b>"
            replies.append((addr, subj, kind, body[:600]))

        M.logout()
    except Exception as e:
        log(f"IMAP: {e}")
        return 1

    # سجّل العناوين المعطوبة واشيلها من الطابور
    if fails:
        with open(BOUNCED, "a", encoding="utf-8") as f:
            for a in fails:
                f.write(a + "\n")
        try:
            data = json.load(open(QUEUE, encoding="utf-8"))
            changed = 0
            for j in data.get("jobs", []):
                if (j.get("email", "") or "").lower() in fails and j.get("status") != "applied":
                    j["status"] = "dead"
                    changed += 1
            if changed:
                json.dump(data, open(QUEUE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception as e:
            log(f"queue: {e}")
        log(f"عناوين معطوبة جديدة: {len(fails)}")

    for addr, subj, kind, body in replies[:10]:
        tg(f"{kind}\n🏫 من: {esc(addr)}\n📝 {esc(subj[:110])}\n\n{esc(body)}\n\n"
           f'<a href="https://mail.google.com/mail/u/0/#search/from%3A{addr}">افتح الإيميل</a>')
        log(f"رد: {addr} — {subj[:50]}")

    if fails or replies:
        tg(f"📊 <b>ملخص الرادار</b>\nردود: {len(replies)} · عناوين معطوبة: {len(fails)}")
    log(f"خلص: {len(replies)} رد · {len(fails)} فشل")
    return 0


if __name__ == "__main__":
    sys.exit(main())
