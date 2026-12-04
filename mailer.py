#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mailer.py — إرسال التقديمات أوتوماتيك من حساب جيميلك (SMTP)
كل الشغل بيحصل على سيرفرات GitHub — 24 ساعة بدون أي جهاز عندك.

المطلوب مرة واحدة فقط: متغيرين في GitHub Secrets
  GMAIL_USER  = sultanhistory1@gmail.com
  GMAIL_APP_PASS = كلمة سر التطبيقات (16 حرف) من إعدادات جوجل
"""
import json, os, re, smtplib, ssl, sys, time
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

BASE = os.path.dirname(os.path.abspath(__file__))
QUEUE = os.path.join(BASE, "apply_queue.json")
STATE = os.path.join(BASE, "mailer_state.json")
CV_ATS = os.path.join(BASE, "assets", "CV_ATS.pdf")
CV_CREATIVE = os.path.join(BASE, "assets", "CV_Creative.pdf")

USER = os.environ.get("GMAIL_USER", "").strip()
PASS = os.environ.get("GMAIL_APP_PASS", "").strip()
TG_TOKEN = os.environ.get("TG_TOKEN", "").strip()
TG_CHAT = os.environ.get("TG_CHAT", "").strip()

REPLY_TO = "mhmdx97@gmail.com"
PORTFOLIO = "https://drive.google.com/file/d/13JO_01Ag_89K5m3qzuRhs8_aeZDut7_F/view"
PHONES = "+20 112 524 4998 · +20 101 667 8799"
MAX_PER_RUN = 6
MAX_PER_DAY = 20


def log(m):
    print(f"[{datetime.now():%Y-%m-%d %H:%M}] {m}", flush=True)


def tg(text):
    if not (TG_TOKEN and TG_CHAT):
        return
    try:
        import urllib.parse, urllib.request
        d = urllib.parse.urlencode({"chat_id": TG_CHAT, "text": text,
                                    "parse_mode": "HTML",
                                    "disable_web_page_preview": "true"}).encode()
        urllib.request.urlopen(urllib.request.Request(
            f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage", data=d), timeout=25)
    except Exception as e:
        log(f"tg: {e}")


def cover_letter(job):
    school = job.get("company") or "مدارسكم الكريمة"
    role = job.get("title") or "مدرس دراسات اجتماعية وتاريخ"
    return f"""السلام عليكم ورحمة الله وبركاته،

تحية طيبة وبعد،

أكتب إليكم للتقدم لوظيفة «{role}» في {school}.

أنا محمد مصطفى، مدرس دراسات اجتماعية وتاريخ بخبرة متصلة منذ 2021 في مدارس دولية وخاصة في القاهرة و٦ أكتوبر، وأعمل حاليًا في مدارس البخاري الأزهرية.

ما أضيفه للفصل:
• تدريس المناهج الوزارية والدولية (American / IGCSE) بخطط دروس واختبارات إلكترونية.
• دمج التكنولوجيا والذكاء الاصطناعي في التعليم — دبلوم STEAM، ICDL، وشهادة AI in Education.
• تصميم ألعاب تعليمية وخرائط تفاعلية تجعل التاريخ والجغرافيا مادة محبوبة لدى الطلاب.
• بكالوريوس آداب (تاريخ) جامعة حلوان + دبلوم تربوي بتقدير امتياز.
• خدمة عامة مكتملة — متاح للعمل فورًا، وأسكن القاهرة.

أرفق لكم السيرتين: المختصرة، والمرئية (بورتفوليو مصوّر).
فيديو بورتفوليو: {PORTFOLIO}

يشرفني أن ألتقي بكم في مقابلة في أي وقت يناسبكم.

وتفضلوا بقبول فائق الاحترام،
محمد مصطفى
مدرس دراسات اجتماعية وتاريخ
{PHONES}
{REPLY_TO}

---

Dear Recruitment Team,

I am applying for the position of {role} at {school}.

I am a Social Studies & History teacher with continuous experience since 2021 in international and private schools in Cairo and 6 October, currently at Al-Bukhari Al-Azharia. I teach both national and international curricula (American / IGCSE) with modern e-assessment, hold a BA in History (Helwan University) and an Education Diploma with distinction, plus a STEAM diploma, ICDL and an AI in Education certificate.

Attached: my ATS CV and my visual portfolio CV.
Portfolio video: {PORTFOLIO}

Available for an interview at your convenience.

Best regards,
Mohamed Mostafa
{PHONES}
{REPLY_TO}"""


def build(job):
    msg = EmailMessage()
    msg["Subject"] = f"التقدم لوظيفة {job.get('title','مدرس دراسات اجتماعية')}" + (
        f" — {job['company']}" if job.get("company") else "") + " | محمد مصطفى"
    msg["From"] = formataddr(("محمد مصطفى — مدرس دراسات اجتماعية وتاريخ", USER))
    msg["To"] = job["email"]
    msg["Reply-To"] = REPLY_TO
    msg["Message-ID"] = make_msgid(domain="gmail.com")
    msg.set_content(cover_letter(job))
    for path, name in ((CV_ATS, "Mohamed_Mostafa_CV_Social_Studies.pdf"),
                       (CV_CREATIVE, "Mohamed_Mostafa_Portfolio_CV.pdf")):
        if os.path.exists(path):
            with open(path, "rb") as f:
                msg.add_attachment(f.read(), maintype="application", subtype="pdf", filename=name)
    return msg


def main():
    if not (USER and PASS):
        log("مفيش GMAIL_USER/GMAIL_APP_PASS — الإرسال متوقف (اختبرت المسار بس)")
        return 0
    state = {}
    if os.path.exists(STATE):
        try:
            state = json.load(open(STATE, encoding="utf-8"))
        except Exception:
            state = {}
    day = datetime.now().strftime("%Y-%m-%d")
    if state.get("day") != day:
        state = {"day": day, "sent_today": 0, "ids": state.get("ids", [])}
    sent_ids = set(state.get("ids", []))

    data = json.load(open(QUEUE, encoding="utf-8"))
    jobs = data.get("jobs", [])
    todo = [j for j in jobs if j.get("email") and j.get("status") == "pending"
            and j.get("id") not in sent_ids]
    log(f"طابور: {len(jobs)} | جاهز للإرسال: {len(todo)}")

    if not todo:
        # بلّغ عن الوظائف اللي محتاجة تقديم يدوي (مرة واحدة لكل وظيفة)
        pending_manual = [j for j in jobs if not j.get("email")
                          and j.get("status") == "no_email" and j.get("id") not in sent_ids]
        if pending_manual:
            lines = ["🔔 <b>وظائف محتاجة تقديم يدوي</b> (مفيش إيميل في الإعلان)\n"]
            for j in pending_manual[:10]:
                lines.append(f"• {j.get('title','')[:60]}\n  {j.get('company','')}\n  <a href=\"{j['url']}\">افتح وقدم</a>")
                sent_ids.add(j.get("id"))
            tg("\n".join(lines))
            state["ids"] = list(sent_ids)
            json.dump(state, open(STATE, "w", encoding="utf-8"), indent=1)
        log("مفيش جديد يستاهل إرسال")
        return 0

    ctx = ssl.create_default_context()
    sent = 0
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=60) as s:
            s.login(USER, PASS)
            for j in todo:
                if sent >= MAX_PER_RUN or state["sent_today"] >= MAX_PER_DAY:
                    break
                try:
                    s.send_message(build(j))
                    j["status"] = "applied"
                    j["applied_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                    j["applied_to"] = j["email"]
                    sent_ids.add(j.get("id"))
                    sent += 1
                    state["sent_today"] += 1
                    log(f"✅ {j['title'][:45]} → {j['email']}")
                    tg(f"✅ <b>قدّمت أوتوماتيك</b>\n📌 {j.get('title','')}\n🏫 {j.get('company','')}\n📧 {j['email']}")
                    time.sleep(25)
                except Exception as e:
                    j["status"] = "failed"
                    log(f"❌ {j.get('title','')[:40]}: {e}")
    except Exception as e:
        log(f"فشل الاتصال بجيميل: {e}")
        tg("⚠️ البوت مش قادر يدخل على جيميل — راجع GMAIL_APP_PASS")
        return 1

    data["jobs"] = jobs
    data["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    json.dump(data, open(QUEUE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    state["ids"] = list(sent_ids)
    json.dump(state, open(STATE, "w", encoding="utf-8"), indent=1)
    log(f"خلصت: {sent} تقديم")
    return 0


if __name__ == "__main__":
    sys.exit(main())
