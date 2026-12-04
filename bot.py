#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bot.py — بوت البحث المستمر عن وظائف مدرس دراسات اجتماعية / تاريخ (القاهرة الكبرى)
• بيلف على المصادر كل X دقيقة، بيخزّن كل وظيفة مرة واحدة بس في قاعدة بيانات SQLite
• بيبلّغك على تليجرام (فوري) و/أو واتساب (CallMeBot)
• بيشتغل 24/7 بدون توقف، ولا بيقف لو مصدر وقع

الاستخدام:
  python3 bot.py                 # تشغيل مستمر
  python3 bot.py --once          # دورة واحدة بس
  python3 bot.py --once --no-notify
  python3 bot.py --telegram-test # تجربة إرسال رسالة تليجرام
  python3 bot.py --find-chat-id  # معرفة chat_id بعد ما تبعت /start للبوت
"""
import argparse
import html as _html
import json
import os
import random
import re
import signal
import sqlite3
import subprocess
import sys
import time
import traceback
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import sources as S

BASE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(BASE, "config.json")
DB_PATH = os.path.join(BASE, "jobs.db")
STATUS_PATH = os.path.join(BASE, "status.json")
LOG_PATH = os.path.join(BASE, "bot.log")
STATE_PATH = os.path.join(BASE, "state.json")
CAIRO = timezone(timedelta(hours=2))

STOP = False


def run_userbot(cfg):
    """يشغّل userbot_scan.py (قراءة جروباتك بحسابك الشخصي) ويرجّع (وظائف, ملاحظة)."""
    u = cfg.get("userbot", {})
    if not cfg.get("sources", {}).get("userbot", True) or not u.get("enabled"):
        return [], "مقفول"
    if not os.path.exists(os.path.join(BASE, "userbot.session")):
        return [], "محتاج تسجيل دخول (--login)"
    try:
        subprocess.run([sys.executable, os.path.join(BASE, "userbot_scan.py"), "--scan",
                        "--days", str(u.get("lookback_days", 3)),
                        "--limit", str(u.get("msgs_per_chat", 80))],
                       cwd=BASE, timeout=300, capture_output=True)
        with open(os.path.join(BASE, "userbot_jobs.json"), encoding="utf-8") as f:
            data = json.load(f)
        return data.get("jobs", []), f"{data.get('chats', 0)} جروب / {data.get('messages', 0)} رسالة"
    except Exception as e:
        return [], f"خطأ: {str(e)[:70]}"


def st_get(key, default=None):
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f).get(key, default)
    except Exception:
        return default


def st_set(key, val):
    try:
        st = {}
        if os.path.exists(STATE_PATH):
            with open(STATE_PATH, encoding="utf-8") as f:
                st = json.load(f)
        st[key] = val
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def now_str():
    return datetime.now(CAIRO).strftime("%Y-%m-%d %H:%M")


def log(msg):
    line = f"[{now_str()}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        # سقف للّوج
        if os.path.getsize(LOG_PATH) > 1_500_000:
            with open(LOG_PATH, "r", encoding="utf-8", errors="replace") as f:
                tail = f.readlines()[-1500:]
            with open(LOG_PATH, "w", encoding="utf-8") as f:
                f.writelines(tail)
    except Exception:
        pass


def load_cfg():
    with open(CFG_PATH, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------ قاعدة البيانات
def db_conn():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("""CREATE TABLE IF NOT EXISTS jobs(
        id TEXT PRIMARY KEY, source TEXT, title TEXT, company TEXT, location TEXT,
        url TEXT UNIQUE, posted TEXT, snippet TEXT, score REAL,
        first_seen TEXT, notified INTEGER DEFAULT 0, tk TEXT, ck TEXT, area TEXT)""")
    for col in ("tk", "ck", "area"):
        try:
            con.execute(f"ALTER TABLE jobs ADD COLUMN {col} TEXT")
        except sqlite3.OperationalError:
            pass
    con.execute("CREATE INDEX IF NOT EXISTS i_seen ON jobs(first_seen)")
    con.execute("CREATE INDEX IF NOT EXISTS i_tk ON jobs(tk)")
    con.commit()
    return con


def save_jobs(con, jobs):
    """يرجّع الوظائف الجديدة بس — ومعاه تكرار ضد اللي محفوظ من دورات سابقة."""
    new = []
    for j in jobs:
        jid = S.job_id(j["url"], j["title"])
        tk = S.norm(j["title"])[:50]
        ck = S.norm(j.get("company", ""))
        # نفس الوظيفة اتخزنت قبل كده (من مصدر تاني)؟
        dup = False
        for row in con.execute("SELECT company FROM jobs WHERE tk=? LIMIT 3", (tk,)).fetchall():
            pk = S.norm(row[0] or "")
            if not ck or not pk or ck == pk or ck.startswith(pk) or pk.startswith(ck):
                dup = True
                break
        if dup:
            continue
        try:
            cur = con.execute(
                "INSERT OR IGNORE INTO jobs(id,source,title,company,location,url,posted,snippet,"
                "score,first_seen,tk,ck,area) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (jid, j["source"], j["title"], j.get("company", ""), j.get("location", ""),
                 j["url"], j.get("posted", ""), j.get("snippet", ""), j.get("score", 0),
                 now_str(), tk, ck, j.get("area", "")))
            if cur.rowcount > 0:
                j["id"] = jid
                new.append(j)
        except sqlite3.Error as e:
            log(f"DB error: {e}")
    con.commit()
    return new


def mark_notified(con, ids):
    for i in ids:
        con.execute("UPDATE jobs SET notified=1 WHERE id=?", (i,))
    con.commit()


# -------------------------------------------------------------------- الإشعارات
def send_telegram(cfg, text):
    tg = cfg.get("notify", {}).get("telegram", {})
    token, chat = tg.get("bot_token", "").strip(), str(tg.get("chat_id", "")).strip()
    if not token or not chat:
        return False, "مفيش توكن/chat_id"
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": chat, "text": text, "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=25) as r:
            ok = json.loads(r.read().decode()) .get("ok", False)
            return ok, ""
    except Exception as e:
        return False, str(e)[:200]


def send_whatsapp(cfg, text):
    wa = cfg.get("notify", {}).get("whatsapp", {})
    phone, key = wa.get("callmebot_phone", "").strip(), wa.get("callmebot_apikey", "").strip()
    if not phone or not key:
        return False, "مفيش phone/apikey"
    url = ("https://api.callmebot.com/whatsapp.php?"
           + urllib.parse.urlencode({"phone": phone, "text": text, "apikey": key}))
    try:
        with urllib.request.urlopen(url, timeout=25) as r:
            body = r.read().decode(errors="replace")
            return ("message" in body.lower() or "queued" in body.lower()), body[:120]
    except Exception as e:
        return False, str(e)[:200]


def fmt_alert(new_jobs, cfg):
    cap = int(cfg.get("notify", {}).get("max_items_per_message", 10))
    head = f"🎓 <b>{len(new_jobs)} وظيفة جديدة</b> — مدرس دراسات اجتماعية/تاريخ\n"
    head += f"🕒 {now_str()} · القاهرة الكبرى\n"
    parts = [head]
    for j in new_jobs[:cap]:
        stars = "🔥" if j["score"] >= 3.5 else ("✅" if j["score"] >= 2.5 else "•")
        t = _html.escape(j["title"][:120])
        line = f"\n{stars} <a href=\"{_html.escape(j['url'])}\"><b>{t}</b></a>"
        loc_txt = j.get("area") or j.get("location", "")
        meta = " · ".join([x for x in [j.get("company", ""), loc_txt, j.get("posted", "")] if x])
        if meta:
            line += f"\n   <i>{_html.escape(meta[:110])}</i>"
        line += f"\n   <code>{_html.escape(j['source'])}</code>"
        if len("".join(parts)) + len(line) > 3800:
            break
        parts.append(line)
    if len(new_jobs) > cap:
        parts.append(f"\n…و{len(new_jobs) - cap} وظيفة كمان في لوحة التحكم")
    return "".join(parts)


def notify(cfg, new_jobs, dry=False):
    if not new_jobs:
        return
    text = fmt_alert(new_jobs, cfg)
    plain = _html.unescape(text.replace("<b>", "").replace("</b>", "").replace("<i>", "")
                           .replace("</i>", "").replace("<code>", "").replace("</code>", ""))
    for name, fn, payload in (("Telegram", send_telegram, text), ("WhatsApp", send_whatsapp, plain)):
        if dry:
            log(f"[dry] {name}: {len(new_jobs)} وظيفة")
            continue
        ok, err = fn(cfg, payload)
        log(f"إشعار {name}: {'تم ✅' if ok else 'فشل ❌ ' + str(err)}")


def send_hello(cfg, note=""):
    """رسالة تأكيد إن البوت اشتغل — عشان تعرف إنه حي مش واقف."""
    text = ("✅ <b>البوت شغال دلوقتي</b>\n"
            f"🕒 {now_str()}\n"
            "بلف على LinkedIn · Bayt · Wuzzuf · تنقيب · إعلانات المدارس · قنوات تليجرام "
            "كل " + str(cfg.get("interval_minutes", 25)) + " دقيقة، وهبعتلك أي وظيفة جديدة فورًا.")
    if note:
        text += "\n" + note
    ok, _ = send_telegram(cfg, text)
    if ok:
        st_set("last_msg_at", now_str())
    return ok


def maybe_heartbeat(cfg, con):
    """لو مفيش أي رسالة اتبعتت من فترة، يطمنك إنه شغال + ملخص."""
    hours = float(cfg.get("heartbeat_hours", 8))
    last = st_get("last_msg_at", "")
    if last:
        try:
            dt = datetime.strptime(last, "%Y-%m-%d %H:%M").replace(tzinfo=CAIRO)
            if (datetime.now(CAIRO) - dt).total_seconds() < hours * 3600:
                return
        except Exception:
            pass
    if in_quiet_hours(cfg):
        return
    total = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    lastcyc = con.execute("SELECT MAX(first_seen) FROM jobs").fetchone()[0] or "—"
    cycles = st_get("cycle_times", [])
    text = ("💚 <b>كل حاجة تمام — البوت شغال</b>\n"
            f"🕒 {now_str()}\n"
            f"• آخر دورة فحص: {st_get('last_cycle', '—')}\n"
            f"• عدد الفحوصات في آخر 24 ساعة: {len(cycles)}\n"
            f"• وظائف محفوظة عندي: <b>{total}</b> (آخر وظيفة: {lastcyc})\n"
            "• مفيش جديد يستاهل يتبعت من آخر رسالة — أول ما ينزل هتعرف فورًا.")
    ok, _ = send_telegram(cfg, text)
    if ok:
        st_set("last_msg_at", now_str())
        log("اتبعتت نبضة الحالة")


def send_daily_sweep(cfg, force=False):
    """رسالة يومية فيها روابط المنصات المحجوبة عن البوت (Wuzzuf / Indeed / فيسبوك) + ملخص اليوم."""
    ds = cfg.get("daily_sweep", {})
    if not ds.get("enabled", True):
        return
    today = datetime.now(CAIRO).strftime("%Y-%m-%d")
    if not force:
        if st_get("last_sweep") == today:
            return
        if datetime.now(CAIRO).hour < int(ds.get("hour", 9)):
            return
    lines = ["🗂 <b>تشكيلة اليوم — وظائف القاهرة و6 أكتوبر</b>",
             "المنصات دي البوت مش بيسكرابها تقنيًا، بس اللينكات جاهزة بفلتر البحث الصح — دقيقة واحدة وتخلص:\n"]
    for name, url in ds.get("links", []):
        lines.append(f"• <a href=\"{url}\">{_html.escape(name)}</a>")
    wuzz = [j for j in []]
    lines.append("\n💡 نصيحة: فعّل إشعارات جروبات فيسبوك «وظائف مدارس» — أسرع مصدر فعلي في مصر.")
    ok, err = send_telegram(cfg, "\n".join(lines))
    if ok:
        st_set("last_sweep", today)
        log("اتبعتتش رسالة التشيك اليومي")
    else:
        log(f"التشيك اليومي فشل: {err}")


def in_quiet_hours(cfg):
    qh = cfg.get("quiet_hours") or []
    if len(qh) != 2:
        return False
    h = datetime.now(CAIRO).hour
    a, b = qh
    return (a <= h < b) if a <= b else (h >= a or h < b)


# ------------------------------------------------------------------ دورة البحث
def run_cycle(cfg, con, send_alerts=True):
    t0 = time.time()
    status = {"started": now_str(), "sources": {}, "errors": []}
    found = []

    # LinkedIn — بنلف على المناطق (3 مناطق في كل دورة عشان نغطي القاهرة كلها + أكتوبر)
    if cfg.get("sources", {}).get("linkedin", True):
        codes, n = [], 0
        locs = cfg.get("locations_linkedin", ["Cairo, Egypt"])
        win = int(cfg.get("locations_per_cycle", 3))
        idx = st_get("loc_idx", 0) % max(1, len(locs))
        picked = [locs[(idx + i) % len(locs)] for i in range(min(win, len(locs)))]
        st_set("loc_idx", (idx + win) % max(1, len(locs)))
        st_set("loc_window", picked)
        ens, ars = cfg.get("keywords_en", []), cfg.get("keywords_ar", [])
        ki = st_get("kw_idx", 0)
        kws = [ens[(ki + i) % len(ens)] for i in range(min(3, len(ens)))] + \
              [ars[(ki + i) % len(ars)] for i in range(min(2, len(ars)))] if ens and ars else ens[:5]
        st_set("kw_idx", (ki + 2) % max(1, len(ens)))
        for loc in picked:
            for kw in kws:
                try:
                    jobs, code = S.fetch_linkedin(kw, loc, timeout=cfg.get("request_timeout", 25))
                    for j in jobs:
                        j["location"] = j.get("location") or loc
                    codes.append(code)
                    found += jobs
                    n += len(jobs)
                except Exception as e:
                    status["errors"].append(f"linkedin: {e}")
                time.sleep(random.uniform(1.4, 2.6))
        # صفحة تانية للمصطلح الأساسي في أول منطقة (نتايج أعمق)
        try:
            jobs2, code2 = S.fetch_linkedin(kws[0] if kws else "social studies teacher", picked[0],
                                            timeout=cfg.get("request_timeout", 25), start=25)
            codes.append(code2)
            found += jobs2
            n += len(jobs2)
        except Exception as e:
            status["errors"].append(f"linkedin p2: {e}")
        ok = 200 in codes
        status["sources"]["LinkedIn"] = {"ok": ok, "found": n,
                                         "note": "شغال — المناطق: " + "، ".join(x.split(",")[0] for x in picked)}
        log(f"LinkedIn: {n} نتيجة (مناطق: {picked})")

    # Bayt — صفحات مخصصة لكل مادة (إنجليزي + عربي)
    if cfg.get("sources", {}).get("bayt", True):
        n, codes = 0, []
        slugs = cfg.get("bayt_slugs", ["social-studies-teacher", "history-teacher",
                                       "humanities-teacher", "geography-teacher"])
        tasks = [(x, "en") for x in slugs[:4]] + [("social-studies-teacher", "ar"), ("history-teacher", "ar")]
        for slug, lang in tasks:
            try:
                jobs, code = S.fetch_bayt(slug, lang, timeout=cfg.get("request_timeout", 25))
                codes.append(code)
                found += jobs
                n += len(jobs)
            except Exception as e:
                status["errors"].append(f"bayt: {e}")
            time.sleep(random.uniform(0.9, 1.8))
        ok = 200 in codes
        status["sources"]["Bayt"] = {"ok": ok, "found": n, "note": "شغال" if ok else f"خطأ {codes}"}
        log(f"Bayt: {n} نتيجة")

    # Google News
    if cfg.get("sources", {}).get("googlenews", True):
        n, codes = 0, []
        for q in cfg.get("news_queries", [])[:4]:
            try:
                jobs, code = S.fetch_googlenews(q, timeout=cfg.get("request_timeout", 25))
                codes.append(code)
                found += jobs
                n += len(jobs)
            except Exception as e:
                status["errors"].append(f"news: {e}")
            time.sleep(random.uniform(0.8, 1.8))
        status["sources"]["Google News"] = {"ok": 200 in codes, "found": n,
                                            "note": "شغال" if 200 in codes else "خطأ"}
        plats = {}
        for j in found:
            if j["source"] in ("Wuzzuf", "Tanqeeb"):
                plats[j["source"]] = plats.get(j["source"], 0) + 1
        for k, v in plats.items():
            status["sources"][k + " (عبر Google News)"] = {
                "ok": v > 0, "found": v, "note": "شغال عبر فهرسة Google"}
        log(f"Google News: {n} نتيجة")

    # Wuzzuf (بيتحاول كل دورة)
    if cfg.get("sources", {}).get("wuzzuf", True):
        n, code = 0, 0
        try:
            jobs, code = S.fetch_wuzzuf("social studies teacher", timeout=cfg.get("request_timeout", 25))
            found += jobs
            n = len(jobs)
        except Exception as e:
            status["errors"].append(f"wuzzuf: {e}")
        status["sources"]["Wuzzuf"] = {"ok": code == 200, "found": n,
                                       "note": "شغال" if code == 200 else "محجوب من السيرفر (Cloudflare)"}

    # تليجرام — قنوات عامة (بحث جوه القناة) + جروبات البوت عضو فيها
    if cfg.get("sources", {}).get("telegram", True):
        n, codes = 0, []
        max_age = int(cfg.get("telegram_max_age_days", 60))
        cutoff = (datetime.now(CAIRO) - timedelta(days=max_age)).strftime("%Y-%m-%d")
        for ch in cfg.get("telegram_channels", []):
            # (1) آخر بوستات القناة، (2) + بحث داخلي بكلمات الوظيفة
            for q in [None] + list(cfg.get("telegram_channel_queries", ["دراسات اجتماعية"])):
                try:
                    items, code = S.fetch_telegram_channel(ch, q, timeout=cfg.get("request_timeout", 25))
                    codes.append(code)
                    fresh = [x for x in items if (not x["posted"] or x["posted"] >= cutoff)]
                    found += fresh
                    n += len(fresh)
                except Exception as e:
                    status["errors"].append(f"telegram channel {ch}: {e}")
                time.sleep(random.uniform(0.6, 1.2))
        # جروبات/قنوات البوت عضو فيها (أقوى مصدر: انت اللي بتحدد الجروبات)
        gcount = 0
        if cfg.get("telegram_group_reading", True):
            token = cfg.get("notify", {}).get("telegram", {}).get("bot_token", "")
            if token:
                try:
                    msgs, new_off = S.fetch_bot_updates(token, st_get("tg_offset", 0),
                                                        timeout=cfg.get("request_timeout", 25))
                    st_set("tg_offset", new_off)
                    found += msgs
                    gcount = len(msgs)
                    # تنبيه أول مرة نشوف جروب/قناة جديدة
                    seen = set(st_get("tg_chats", []))
                    newchats = sorted({m["source"] for m in msgs} - seen)
                    if newchats:
                        st_set("tg_chats", sorted(seen | set(newchats)))
                        send_telegram(cfg, "✅ <b>جروب/قناة جديد تحت المراقبة</b>\n" +
                                      "\n".join("• " + _html.escape(c) for c in newchats) +
                                      "\n<br>من دلوقتي أي بوست فيه وظيفة تدريس فيه هيوصلك هنا.")
                except Exception as e:
                    status["errors"].append(f"telegram groups: {e}")
        status["sources"]["تليجرام"] = {"ok": 200 in codes or gcount > 0, "found": n + gcount,
                                        "note": f"قنوات: {len(cfg.get('telegram_channels', []))} · رسايل جروبات: {gcount}"}
        log(f"تليجرام: {n} من القنوات + {gcount} من الجروبات")

    # Jobs-Arab — موقع وظائف مصري محدّث يوميًا (فيه وظايف مدارس القاهرة كتير)
    if cfg.get("sources", {}).get("jobsarab", True):
        qs = cfg.get("jobsarab_queries", ["دراسات اجتماعية", "مدرس دراسات"])
        ji = st_get("ja_idx", 0)
        picked = [qs[(ji + i) % len(qs)] for i in range(min(2, len(qs)))]
        st_set("ja_idx", (ji + 2) % max(1, len(qs)))
        n, codes = 0, []
        for q in picked:
            try:
                jobs, code = S.fetch_jobsarab(q, timeout=cfg.get("request_timeout", 25))
                codes.append(code)
                found += jobs
                n += len(jobs)
            except Exception as e:
                status["errors"].append(f"jobsarab: {e}")
            time.sleep(random.uniform(6, 9))   # الموقع بيرفض الطلبات السريعة
        notes = []
        if 200 in codes:
            notes.append("شغال")
        if 429 in codes:
            notes.append("محدود مؤقتًا (429)")
        status["sources"]["Jobs-Arab"] = {"ok": 200 in codes, "found": n,
                                         "note": " · ".join(notes) or f"خطأ {codes}"}
        log(f"Jobs-Arab: {n} نتيجة ({picked})")

    # مواقع المدارس الدولية والخاصة (صفحات التوظيف) — فيسبوك مقفول، فبنقرا مواقعهم
    if cfg.get("sources", {}).get("schools", True):
        try:
            import schools as SC
            sch_jobs = SC.scan(max_schools=int(cfg.get("schools_per_cycle", 6)))
            found += sch_jobs
            data = SC.load()
            total = len(data.get("schools", []))
            withcareers = len([s for s in data.get("schools", []) if s.get("careers")])
            status["sources"]["مواقع المدارس"] = {
                "ok": True, "found": len(sch_jobs),
                "note": f"{withcareers}/{total} مدرسة بصفحة توظيف مقروءة"}
            log(f"مواقع المدارس: {len(sch_jobs)} إشارة توظيف ({withcareers}/{total} مدرسة)")
        except Exception as e:
            status["sources"]["مواقع المدارس"] = {"ok": False, "found": 0, "note": str(e)[:70]}
            log(f"مواقع المدارس: خطأ {str(e)[:70]}")

    # قراءة جروباتك بحسابك الشخصي (بدون أدمن ولا بوت)
    if cfg.get("sources", {}).get("userbot", True):
        ub_jobs, ub_note = run_userbot(cfg)
        cutoff = (datetime.now(CAIRO) - timedelta(days=int(cfg.get("userbot", {}).get("lookback_days", 3) + 2))
                  ).strftime("%Y-%m-%d")
        ub_jobs = [x for x in ub_jobs if not x.get("posted") or x["posted"] >= cutoff]
        found += ub_jobs
        status["sources"]["جروباتك (حسابك الشخصي)"] = {
            "ok": bool(ub_jobs) or ub_note.startswith(("0", "محتاج")),
            "found": len(ub_jobs), "note": ub_note}
        log(f"حسابك الشخصي: {len(ub_jobs)} رسالة ({ub_note})")

    # تصفية الصلة + الترتيب
    min_score = float(cfg.get("min_score", 2))
    kept = []
    for j in found:
        is_news = j["source"].startswith("أخبار")
        if is_news and not S.news_ok(j["title"], j.get("snippet", "")):
            continue
        sc = S.score_job(j["title"], j.get("company", ""), j.get("snippet", ""), j.get("location", ""))
        if sc >= min_score:
            j["score"] = sc
            j["area"] = S.detect_area(j["title"], j.get("company", ""), j.get("snippet", ""),
                                      j.get("location", ""))
            kept.append(j)
    # إزالة التكرار (نفس الوظيفة من أكتر من مصدر) — مع تفضيل النسخة اللي فيها اسم المدرسة
    uniq, by_title, seen = [], {}, set()
    for j in sorted(kept, key=lambda x: (-x["score"], -len(x.get("company", "")))):
        k = S.job_id(j["url"], j["title"])
        tk = S.norm(j["title"])[:50]
        ck = S.norm(j.get("company", ""))
        if k in seen:
            continue
        if tk in by_title:
            prev = by_title[tk]
            pk = S.norm(prev.get("company", ""))
            similar = (not ck) or (not pk) or ck == pk or ck.startswith(pk) or pk.startswith(ck)
            if similar:
                if len(j.get("company", "")) > len(prev.get("company", "")):
                    uniq[uniq.index(prev)] = j
                    by_title[tk] = j
                seen.add(k)
                continue
        seen.add(k)
        by_title[tk] = j
        uniq.append(j)
    uniq.sort(key=lambda x: -x["score"])

    new = save_jobs(con, uniq)
    log(f"دورة خلصت: {len(found)} خام → {len(uniq)} مناسب → {len(new)} جديد")

    if uniq:
        try:
            export_apply_queue(uniq, cfg)
        except Exception as e:
            log(f"تعذر تحديث طابور التقديم: {e}")

    if new and send_alerts and not in_quiet_hours(cfg):
        notify(cfg, new)
        mark_notified(con, [j["id"] for j in new])
        st_set("last_msg_at", now_str())
    elif new and in_quiet_hours(cfg):
        log(f"ساعات هدوء: {len(new)} وظيفة محفوظة بدون إشعار")

    st_set("last_cycle", now_str())
    ct = [x for x in st_get("cycle_times", []) if x >= (datetime.now(CAIRO) - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")]
    ct.append(now_str())
    st_set("cycle_times", ct[-100:])
    status["finished"] = now_str()
    status["duration_s"] = round(time.time() - t0, 1)
    status["raw_found"] = len(found)
    status["relevant"] = len(uniq)
    status["new"] = len(new)
    status["total_jobs"] = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    status["interval_minutes"] = cfg.get("interval_minutes", 30)
    status["next_run"] = (datetime.now(CAIRO) + timedelta(minutes=status["interval_minutes"])).strftime("%H:%M")
    try:
        with open(STATUS_PATH, "w", encoding="utf-8") as f:
            json.dump(status, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    return status


# ---------------------------------------------------------------- طابور التقديم
APPLY_QUEUE_PATH = os.path.join(BASE, "apply_queue.json")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_BAD_MAIL = ("example.com", "sentry.io", "gstatic", "wixpress", "domain.com",
             "email.com", "yourdomain", "sentry", "@2x", "noreply@linkedin",
             # إيميلات مواقع التوظيف نفسها — مش جهة التوظيف
             "@jobs-arab.com", "@bayt.com", "@linkedin.com", "@wuzzuf.net",
             "@careerjet", "@tanqeeb", "@forasna", "@jobzella", "@olx",
             "@indeed.com", "@jooble", "@glassdoor", "@facebook.com",
             "@google.com", "@cloudflare", "@akamai", "@gstatic",
             "@w3.org", "@schema.org", "@godaddy", "@namecheap")


def find_contact_email(url):
    """يستخرج إيميل التقديم من صفحة الوظيفة (hr@ / careers@ أولاً)."""
    try:
        body, status = S.http_get(url, timeout=20, retries=1)
    except Exception:
        return ""
    if status != 200 or not body:
        return ""
    cands = [e.lower().rstrip(".") for e in _EMAIL_RE.findall(body)]
    cands = [e for e in cands if not any(b in e for b in _BAD_MAIL)
             and not e.endswith((".png", ".jpg", ".gif", ".webp"))]
    if not cands:
        return ""
    pref = [e for e in cands if re.match(r"^(hr|careers?|jobs?|recruit|apply|vacanc|talent)",
                                         e.split("@")[0])]
    return (pref or cands)[0]


def export_apply_queue(new_jobs, cfg):
    """يكتب الوظائف الجديدة في apply_queue.json — بيقراها سكريبت جوجل ويقدّم أوتوماتيك."""
    try:
        old = json.load(open(APPLY_QUEUE_PATH, encoding="utf-8"))
        if isinstance(old, dict):
            old = old.get("jobs", [])
    except Exception:
        old = []
    have = {j.get("url") for j in old}
    added = 0
    for j in new_jobs:
        if j.get("url") in have:
            continue
        entry = {
            "id": j.get("id") or S.job_id(j["url"], j["title"]),
            "title": j.get("title", ""),
            "company": j.get("company", ""),
            "location": j.get("location", ""),
            "area": j.get("area", ""),
            "source": j.get("source", ""),
            "url": j["url"],
            "score": j.get("score", 0),
            "added": now_str(),
            "email": "",          # هيتحسب هنا لو الصفحة فيها إيميل
            "status": "pending",  # pending / applied / no_email / failed
        }
        try:
            entry["email"] = find_contact_email(j["url"])
        except Exception:
            entry["email"] = ""
        if not entry["email"]:
            entry["status"] = "no_email"
        old.append(entry)
        have.add(j["url"])
        added += 1
    old = old[-400:]
    try:
        with open(APPLY_QUEUE_PATH, "w", encoding="utf-8") as f:
            json.dump({"updated": now_str(), "count": len(old), "jobs": old},
                      f, ensure_ascii=False, indent=1)
    except Exception as e:
        log(f"apply_queue: {e}")
    if added:
        log(f"طابور التقديم: +{added} وظيفة (منها {sum(1 for x in old[-added:] if x['email'])} بإيميل)")
    return added


# ------------------------------------------------------------------------ CLI
def telegram_test(cfg):
    ok, err = send_telegram(cfg, "✅ البوت شغال! هبعتلك هنا كل وظيفة جديدة لمدرس دراسات اجتماعية/تاريخ في القاهرة.")
    print("تم الإرسال ✅" if ok else f"فشل ❌ {err}")
    if not ok:
        print("اتأكد إنك: 1) عملت بوت من @BotFather وحطيت التوكن في config.json\n"
              "           2) بعتّ /start للبوت\n"
              "           3) شغّلت: python3 bot.py --find-chat-id وحطيت الرقم")


def find_chat_id(cfg):
    token = cfg.get("notify", {}).get("telegram", {}).get("bot_token", "").strip()
    if not token:
        print("حط التوكن في config.json الأول")
        return
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getUpdates", timeout=20) as r:
            data = json.loads(r.read().decode())
    except Exception as e:
        print("خطأ:", e)
        return
    ids = []
    for u in data.get("result", []):
        msg = u.get("message") or u.get("edited_message") or {}
        ch = (msg.get("chat") or {})
        if ch.get("id"):
            ids.append((ch["id"], ch.get("username") or ch.get("first_name") or ""))
    if not ids:
        print("مفيش رسائل. افتح البوت في تليجرام وابعت /start وبعدين شغّل الأمر تاني.")
    for i, name in dict(ids).items():
        print(f"chat_id = {i}   ({name})  ← حطه في config.json")


def telegram_channels_report(cfg):
    """يفحص القنوات: شغالة؟ كام رسالة؟ كام منها عن وظائف تدريس؟"""
    chans = cfg.get("telegram_channels", [])
    if not chans:
        print("مفيش قنوات في config.json → telegram_channels")
        return
    for ch in chans:
        try:
            items, code = S.fetch_telegram_channel(ch, cfg.get("telegram_channel_queries", ["مدرس"])[0])
            print(f"@{ch:18s} status={code} رسائل={len(items):3d} "
                  f"{'✅' if items else '❌ (مفيش معاينة/مفيش نتايج)'}")
            for x in items[:2]:
                print("     •", x["posted"], "|", x["title"][:80])
        except Exception as e:
            print(f"@{ch:18s} خطأ: {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--no-notify", action="store_true")
    ap.add_argument("--interval", type=float)
    ap.add_argument("--telegram-test", action="store_true")
    ap.add_argument("--find-chat-id", action="store_true")
    ap.add_argument("--tg-channels", action="store_true")
    a = ap.parse_args()

    cfg = load_cfg()
    if a.interval:
        cfg["interval_minutes"] = a.interval
    if a.telegram_test:
        return telegram_test(cfg)
    if a.find_chat_id:
        return find_chat_id(cfg)
    if a.tg_channels:
        return telegram_channels_report(cfg)

    def _stop(sig, frm):
        global STOP
        STOP = True
        log("إشارة إيقاف — هقفل بعد الدورة الحالية")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    con = db_conn()
    log("=" * 60)
    log("البوت اشتغل — بحث مستمر عن وظائف مدرس دراسات اجتماعية/تاريخ (القاهرة الكبرى)")

    if a.once:
        run_cycle(cfg, con, send_alerts=not a.no_notify)
        if not a.no_notify:
            try:
                send_daily_sweep(cfg)      # تقرير 9 صباحًا (مرة كل يوم)
                maybe_heartbeat(cfg, con)  # نبضة اطمئنان كل 8 ساعات
            except Exception:
                log("خطأ في رسايل الحالة")
        return

    if not a.no_notify:
        try:
            send_hello(cfg)
        except Exception:
            pass

    while not STOP:
        try:
            run_cycle(cfg, con, send_alerts=not a.no_notify)
            if not a.no_notify:
                try:
                    send_daily_sweep(cfg)
                    maybe_heartbeat(cfg, con)
                except Exception:
                    log("خطأ في رسالة الحالة")
        except Exception:
            log("خطأ في الدورة (البوت مكمل):\n" + traceback.format_exc()[:900])
        mins = float(cfg.get("interval_minutes", 30))
        wait = mins * 60 + random.randint(0, 120)
        log(f"نوم {mins:.0f} دقيقة… (هصحى {now_str()[:10]} الساعة "
            f"{(datetime.now(CAIRO) + timedelta(seconds=wait)).strftime('%H:%M')})")
        slept = 0
        while slept < wait and not STOP:
            time.sleep(min(15, wait - slept))
            slept += 15
        cfg = load_cfg()  # إعادة تحميل الإعدادات لو اتغيرت
    log("البوت وقف.")


if __name__ == "__main__":
    main()
