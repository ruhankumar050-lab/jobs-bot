#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sources.py — مجمّع مصادر الوظائف (بدون أي مكتبات خارجية).
كل مصدر بيرجع ليستة dicts بالشكل:
  {source, title, company, location, url, posted, snippet, score}
"""
import gzip
import hashlib
import html
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

UA_LIST = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:122.0) Gecko/20100101 Firefox/122.0",
]

_ua_i = 0


# ---------------------------------------------------------------- HTTP helpers
def http_get(url, timeout=25, retries=3, referer=None):
    """GET مع إعادة محاولة + فك ضغط gzip. يرجّع (نص, status)."""
    global _ua_i
    last = ("", 0)
    for attempt in range(retries):
        ua = UA_LIST[_ua_i % len(UA_LIST)]
        _ua_i += 1
        headers = {
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ar,en-US;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "close",
            "Upgrade-Insecure-Requests": "1",
        }
        if referer:
            headers["Referer"] = referer
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                enc = (r.headers.get("Content-Encoding") or "").lower()
                if "gzip" in enc:
                    try:
                        raw = gzip.decompress(raw)
                    except Exception:
                        raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
                elif "deflate" in enc:
                    try:
                        raw = zlib.decompress(raw)
                    except Exception:
                        raw = zlib.decompress(raw, -zlib.MAX_WBITS)
                charset = r.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, errors="replace"), r.status
        except urllib.error.HTTPError as e:
            last = ("", e.code)
            if e.code in (429, 503, 500, 502, 504):
                time.sleep(2 + attempt * 4)  # backoff
                continue
            return "", e.code
        except Exception:
            last = ("", 0)
            time.sleep(1 + attempt * 2)
    return last


def clean(txt):
    if not txt:
        return ""
    txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", html.unescape(txt)).strip()


# ------------------------------------------------------- تصنيف/تصفية الصلة
AR_NORM = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})

CORE_STRONG = ["social studies", "social-studies", "دراسات اجتماعي", "اجتماعيات", "humanities",
               "دراسات", "social science", "علوم اجتماعيه"]
CORE_MED = ["history", "تاريخ", "geography", "جغرافي", "جغرافيا"]
CORE_TEACH = ["teacher", "instructor", "tutor", "مدرس", "معلم", "معلمه", "مدرسه",
              "تدريس", "محاضر", "vacancy", "مطلوب", "وظيفه", "وظائف", "فرصه عمل", "فرص عمل", "تعيين"]

EXCLUDE = ["نائب مدرس", "سكرتير", "sales", "مبيعات", "accountant", "محاسب", "driver", "سائق",
           "nurse", "ممرض", "security", "امن", "barista", "كول سنتر", "call center"]


def norm(s):
    return (s or "").lower().translate(AR_NORM)


NEWS_BAD = ["نتيجه", "امتحان", "استعلام", "درجات", "مراجعه", "شرح", "ملخص", "تحميل", "اجابه",
            "تسريب", "موعد المقابله", "حافز", "رواتب المتقاعدين", "مذكره", "بحث", "pdf", "بتاريخ"]


def news_ok(title, snippet=""):
    """أخبار: لازم تبقى إعلان توظيف فعلي + عن المادة نفسها (مش نتيجة مسابقة أو مراجعة)."""
    t = norm(title + " " + snippet)
    tt = norm(title)
    if any(norm(x) in tt for x in NEWS_BAD):
        return False
    subject = ["دراسات اجتماعي", "اجتماعيات", "تاريخ", "جغرافي", "جغرافيا",
               "social studies", "history", "geography", "humanities"]
    if not any(norm(x) in tt for x in subject):
        return False
    good = ["وظائف", "وظيفه", "مطلوب", "فرص عمل", "تعلن", "حاجه الي", "حاجتها", "تعيين",
            "توظيف", "مسابقه", "vacancy", "hiring", "recruit"]
    return any(norm(g) in t for g in good)


FOREIGN = ["السعوديه", "الرياض", "جده", "مكه", "المدينه المنوره", "الدمام", "الامارات", "دبي", "ابوظبي",
           "الشارقه", "الكويت", "قطر", "الدوحه", "البحرين", "مسقط", "عمان", "الاردن", "لبنان", "بيروت",
           "بغداد", "العراق", "المغرب", "تونس", "الجزائر", "تركيا", "استانبول", "saudi", "riyadh",
           "jeddah", "jizan", "jazan", "dubai", "abu dhabi", "sharjah", "kuwait", "qatar", "doha",
           "bahrain", "muscat", "amman", "beirut", "baghdad", "istanbul", "libya", "sudan"]
EGYPT = ["مصر", "القاهره", "الجيزه", "الاسكندريه", "المعادي", "مدينه نصر", "التجمع", "اكتوبر", "الشيخ زايد",
         "المقطم", "شبرا", "حلوان", "طنطا", "المنصوره", "cairo", "giza", "egypt", "maadi", "nasr city",
         "new cairo", "6th of october", "sheikh zayed", "alexandria", "katameya", "heliopolis"]


AREAS = [
    ("6 أكتوبر", ["اكتوبر", "أكتوبر", "october", "حدائق اكتوبر", "غرب سوميد", "الحى المتميز", "الحي المتميز"]),
    ("الشيخ زايد", ["زايد", "zayed", "green belt"]),
    ("التجمع/القاهرة الجديدة", ["التجمع", "القاهرة الجديدة", "new cairo", "5th settlement", "الحي الاول", "الحي الخامس"]),
    ("المعادي", ["المعادي", "المعادى", "maadi"]),
    ("مدينة نصر", ["مدينة نصر", "مدينه نصر", "nasr city"]),
    ("مصر الجديدة/هليوبوليس", ["مصر الجديدة", "هليوبوليس", "heliopolis", "مصر الجديده", "الشيراتون"]),
    ("الجيزة", ["الجيزة", "الجيزه", "giza", "الهرم", "فيصل", "الدقي", "المهندسين", "dokki", "mohandessin"]),
    ("القاهرة", ["القاهرة", "القاهره", "cairo", "شبرا", "حلوان", "المقطم", "العباسية", "وسط البلد"]),
]


def detect_area(*texts):
    blob = norm(" ".join([t or "" for t in texts]))
    for label, keys in AREAS:
        if any(norm(k) in blob for k in keys):
            return label
    return ""


# مدن مصرية برّه القاهرة الكبرى (البوت مابيبلغش عنها)
OUTSIDE = ["المنيا", "مغاغه", "مغاغة", "اسيوط", "أسيوط", "سوهاج", "قنا", "الاقصر", "الأقصر", "اسوان", "أسوان",
           "دمياط", "بورسعيد", "الاسماعيليه", "الإسماعيلية", "السويس", "طنطا", "المنصوره", "المنصورة",
           "الزقازيق", "الشرقيه", "الشرقية", "البحيره", "البحيرة", "كفر الشيخ", "الفيوم", "بني سويف",
           "شبين", "دمنهور", "المحله", "المحلة", "مرسى مطروح", "العريش", "الغردقه", "الغردقة",
           "شرم الشيخ", "بنها", "شبين الكوم", "minya", "assiut", "sohag", "luxor", "aswan", "damietta",
           "portsaid", "ismailia", "suez", "tanta", "mansoura", "zagazig", "fayoum", "beni suef",
           "damanhour", "mahalla", "hurghada", "sharm el sheikh", "marsa matrouh", "banha"]
CORE_CAIRO = ["القاهره", "القاهرة", "الجيزه", "الجيزة", "اكتوبر", "أكتوبر", "زايد", "التجمع", "المعادي",
              "المعادى", "مدينه نصر", "مدينة نصر", "مصر الجديده", "مصر الجديدة", "حلوان", "المقطم", "شبرا",
              "العبور", "الشروق", "بدر", "أوسيم", "اوسيم", "منشيه ناصر", "الوراق", "امبابه", "إمبابة",
              "cairo", "giza", "october", "zayed", "new cairo", "maadi", "nasr city", "heliopolis",
              "shorouk", "obour", "badr city", "heliwan"]


def outside_cairo(blob):
    """وظيفة في محافظة تانية غير القاهرة الكبرى؟"""
    return any(norm(x) in blob for x in OUTSIDE) and not any(norm(x) in blob for x in CORE_CAIRO)


def is_foreign(blob):
    return any(norm(x) in blob for x in FOREIGN) and not any(norm(x) in blob for x in EGYPT)


def score_job(title, company="", snippet="", location=""):
    """0 = مش مناسب، 4 = مناسب جدًا."""
    blob = norm(" ".join([title, company, snippet, location]))
    if is_foreign(blob) or outside_cairo(blob):
        return 0
    if any(norm(x) in blob for x in EXCLUDE):
        # لو كلمة تاريخ جوه وصف شركة مبيعات، ارفض
        if not any(norm(x) in norm(title) for x in CORE_STRONG):
            return 0
    has_teach = any(norm(x) in blob for x in CORE_TEACH)
    if not has_teach:
        return 0
    s = 0
    if any(norm(x) in blob for x in CORE_STRONG):
        s = 3
    elif any(norm(x) in blob for x in CORE_MED):
        s = 2
    if s and has_teach:
        s += 1
    if any(norm(x) in blob for x in ["cairo", "قاهره", "giza", "جيزه", "الجيزه", "october", "اكتوبر",
                                     "new cairo", "التجمع", "زايد", "egypt", "مصر"]):
        s += 0.5
    if detect_area(title, company, snippet, location) in ("6 أكتوبر", "الشيخ زايد"):
        s += 0.5
    return min(4, s)


def job_id(url, title):
    return hashlib.sha1((url.strip().lower() + "|" + norm(title)).encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------- LinkedIn
LI_RE = re.compile(r'data-entity-urn="urn:li:jobPosting:(\d+)"')


def fetch_linkedin(keyword, location, timeout=25, start=0):
    q = urllib.parse.quote(keyword)
    loc = urllib.parse.quote(location)
    url = (f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
           f"?keywords={q}&location={loc}&f_TPR=r2592000&start={start}")
    body, status = http_get(url, timeout=timeout, retries=2, referer="https://www.linkedin.com/jobs/")
    out = []
    if status != 200 or "<li" not in body:
        return out, status
    # نقسم على كل كارت وظيفة
    parts = re.split(r'(?=<li>)', body)
    for p in parts:
        if "jobPosting:" not in p:
            continue
        m_title = re.search(r'class="base-search-card__title"[^>]*>(.*?)</h3>', p, re.S)
        m_url = re.search(r'class="base-card__full-link[^"]*"\s+href="([^"]+)"', p, re.S)
        m_comp = re.search(r'class="base-search-card__subtitle"[^>]*>(.*?)</h4>', p, re.S)
        m_loc = re.search(r'class="job-search-card__location"[^>]*>(.*?)</span>', p, re.S)
        m_date = re.search(r'<time[^>]*datetime="([^"]+)"', p)
        m_id = re.search(r'urn:li:jobPosting:(\d+)', p)
        title = clean(m_title.group(1)) if m_title else ""
        link = html.unescape(m_url.group(1)).split("?")[0] if m_url else ""
        if not link and m_id:
            link = f"https://www.linkedin.com/jobs/view/{m_id.group(1)}"
        if not title or not link:
            continue
        out.append({
            "source": "LinkedIn",
            "title": title,
            "company": clean(m_comp.group(1)) if m_comp else "",
            "location": clean(m_loc.group(1)) if m_loc else location,
            "url": link,
            "posted": m_date.group(1)[:10] if m_date else "",
            "snippet": "",
        })
    return out, status


# ----------------------------------------------------------------------- Bayt
def fetch_bayt(role_slug, lang="en", timeout=25):
    """Bayt صفحات مخصصة لكل وظيفة (أدق بكتير من البحث العام).
    role_slug مثل: social-studies-teacher / history-teacher / humanities-teacher"""
    pref = "ar" if lang == "ar" else "en"
    url = f"https://www.bayt.com/{pref}/egypt/jobs/{role_slug}-jobs/"
    body, status = http_get(url, timeout=timeout, retries=2, referer="https://www.bayt.com/")
    out = []
    if status != 200:
        return out, status
    for blk in body.split("<li data-js-job")[1:]:
        m_url = re.search(r'data-js-aid="jobID"[^>]*href="([^"]+)"[^>]*title="([^"]*)"', blk)
        if not m_url:
            continue
        link = m_url.group(1)
        if link.startswith("/"):
            link = "https://www.bayt.com" + link
        title = html.unescape(m_url.group(2)) or ""
        m_comp = re.search(r'job-company-location-wrapper">\s*<div>\s*<a[^>]*>(.*?)</a>', blk, re.S)
        if not m_comp:
            m_comp = re.search(r'href="/[a-z]{2}/company/[^"]*"[^>]*>(.*?)</a>', blk, re.S)
        if not m_comp:
            m_comp = re.search(r'class="jb-logo[^"]*"[^>]*title="([^"]*)"', blk)
        m_loc = re.search(r'jb-label-location[^>]*>(.*?)</dt>', blk, re.S)
        m_desc = re.search(r'class="jb-descr[^"]*"[^>]*>(.*?)</div>', blk, re.S)
        m_ts = re.search(r'data-automation-jobActiveDate="(\d+)"', blk)
        posted = ""
        if m_ts:
            try:
                posted = time.strftime("%Y-%m-%d", time.gmtime(int(m_ts.group(1))))
            except Exception:
                posted = ""
        if not title:
            continue
        out.append({
            "source": "Bayt",
            "title": title,
            "company": clean(m_comp.group(1)) if m_comp else "",
            "location": clean(m_loc.group(1)) if m_loc else "Egypt",
            "url": link,
            "posted": posted,
            "snippet": clean(m_desc.group(1))[:220] if m_desc else "",
        })
    return out, status


# ---------------------------------------------------------------- Google News
WZ_RE = re.compile(r"^(.*?)\s+job at\s+(.*?)\s+in\s+(.*?)\s*[-–]\s*Wuzzuf\s*$", re.I)
WZ_AR = re.compile(r"^وظيفة\s+(.*?)\s+في\s+(.*?)\s+في\s+(.*?)\s*[-–]\s*.*Wuzzuf\s*$")


def parse_news_item(title, source=""):
    """يستخرج (العنوان، الشركة، المكان، المصدر) من عناوين وظائف المنصات المزروعة في Google News."""
    t = re.sub(r"\s*[-–]\s*Wuzzuf\s*$", "", title).strip()
    m = WZ_RE.match(title) or WZ_AR.match(title)
    comp, loc = "", ""
    if m:
        t, comp, loc = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
    low = (title + " " + source).lower()
    src = "Wuzzuf" if "wuzzuf" in low else source
    if "tanqeeb" in low or "تنقيب" in (title + source):
        src = "Tanqeeb"
    return t, comp, loc, src


def fetch_googlenews(query, timeout=25):
    q = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={q}&hl=ar&gl=EG&ceid=EG:ar"
    body, status = http_get(url, timeout=timeout, retries=2)
    out = []
    if status != 200:
        return out, status
    for it in re.findall(r"<item>(.*?)</item>", body, re.S):
        m_t = re.search(r"<title>(.*?)</title>", it, re.S)
        m_l = re.search(r"<link>(.*?)</link>", it, re.S)
        m_d = re.search(r"<pubDate>(.*?)</pubDate>", it, re.S)
        m_s = re.search(r"<source[^>]*>(.*?)</source>", it, re.S)
        if not (m_t and m_l):
            continue
        raw_title = clean(m_t.group(1))
        raw_src = clean(m_s.group(1)) if m_s else "Google News"
        tt, comp, loc, src = parse_news_item(raw_title, raw_src)
        is_platform = src in ("Wuzzuf", "Tanqeeb")
        out.append({
            "source": src if is_platform else "أخبار/" + raw_src[:26],
            "title": tt if is_platform else raw_title,
            "company": comp,
            "location": loc or "مصر",
            "url": html.unescape(m_l.group(1)),
            "posted": "",
            "snippet": "",
            "pub": clean(m_d.group(1)) if m_d else "",
        })
    return out, status


# --------------------------------------------------------------------- Wuzzuf
def fetch_wuzzuf(query, timeout=25):
    """بيتحاول دايمًا؛ Cloudflare بيرفض من السيرفرات. لو اشتغل من شبكتك هتلاقيه شغال."""
    q = urllib.parse.quote(query)
    url = f"https://wuzzuf.net/search/jobs/?q={q}&l=cairo"
    body, status = http_get(url, timeout=timeout, retries=1, referer="https://wuzzuf.net/")
    out = []
    if status != 200 or "Just a moment" in body:
        return out, status if status else 0
    for blk in body.split('<div class="css-1gatmva')[1:]:
        m_t = re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        m_c = re.search(r'class="css-92r8pb"[^>]*>(.*?)</a>', blk, re.S)
        m_l = re.search(r'class="css-5wys0k"[^>]*>(.*?)</span>', blk, re.S)
        if not m_t:
            continue
        link = m_t.group(1)
        if link.startswith("/"):
            link = "https://wuzzuf.net" + link
        out.append({
            "source": "Wuzzuf",
            "title": clean(m_t.group(2)),
            "company": clean(m_c.group(1)) if m_c else "",
            "location": clean(m_l.group(1)) if m_l else "Cairo",
            "url": link,
            "posted": "",
            "snippet": "",
        })
    return out, status


# ------------------------------------------------------------------ Telegram
def fetch_telegram_channel(channel, query=None, timeout=25):
    """يقرأ قناة تليجرام عامة (اللي عندها معاينة ويب t.me/s/) — وبيقدر يبحث جواها بكلمة.
    بيرجع (items, status)."""
    url = f"https://t.me/s/{channel.lstrip('@')}"
    if query:
        url += "?q=" + urllib.parse.quote(query)
    body, status = http_get(url, timeout=timeout, retries=2)
    out = []
    if status != 200 or "tgme_widget_message_wrap" not in body:
        return out, status
    blocks = body.split('class="tgme_widget_message_wrap')
    for blk in blocks[1:]:
        m_post = re.search(r'data-post="([^"]+)"', blk)
        if not m_post:
            continue
        post = m_post.group(1)
        mid = post.split("/")[-1]
        # نص الرسالة
        i = blk.find('class="tgme_widget_message_text')
        text = ""
        if i > 0:
            k = blk.find('>', i)
            j = blk.find('<div class="tgme_widget_message_footer', k)
            chunk = blk[k + 1:j if j > 0 else k + 4000]
            chunk = re.sub(r'<br\s*/?>', '\n', chunk)
            chunk = re.sub(r'</p>', '\n', chunk)
            text = clean(chunk)
        if not text:
            continue
        m_time = re.search(r'<time datetime="([^"]+)"', blk)
        lines = [x.strip() for x in text.split("\n") if x.strip()]
        title = (lines[0] if lines else text)[:110]
        # عنوان أطول شوية لو أول سطر قصير
        if len(title) < 25 and len(lines) > 1:
            title = (lines[0] + " — " + lines[1])[:110]
        out.append({
            "source": "تليجرام/@" + channel.lstrip("@"),
            "title": title,
            "company": "",
            "location": "",
            "url": f"https://t.me/{post}",
            "posted": (m_time.group(1)[:10] if m_time else ""),
            "snippet": text[:400],
        })
    return out, status


def fetch_bot_updates(token, offset=0, timeout=25):
    """رسايل الجروبات/القنوات اللي البوت عضو فيها (Bot API getUpdates)."""
    url = (f"https://api.telegram.org/bot{token}/getUpdates"
           f"?offset={offset}&limit=100&timeout=0&allowed_updates=%5B%22message%22%2C%22channel_post%22%5D")
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            data = json.loads(r.read().decode())
    except Exception:
        return [], offset
    out, last = [], offset
    for u in data.get("result", []):
        last = max(last, u.get("update_id", 0) + 1)
        msg = u.get("message") or u.get("channel_post") or {}
        chat = msg.get("chat") or {}
        text = msg.get("text") or msg.get("caption") or ""
        if not text or not chat.get("id"):
            continue
        ctype = chat.get("type")
        # جروبات/قنوات، + أي بوست حد يبعته أو يعمله forward للبوت نفسه
        if ctype not in ("group", "supergroup", "channel"):
            if ctype != "private" or len(text) < 40:
                continue
        user = chat.get("username")
        mid = msg.get("message_id")
        if user:
            link = f"https://t.me/{user}/{mid}"
        else:
            cid = str(chat.get("id")).replace("-100", "")
            link = f"https://t.me/c/{cid}/{mid}"
        lines = [x.strip() for x in text.split("\n") if x.strip()]
        out.append({
            "source": "تليجرام/" + (chat.get("title") or "جروب")[:22],
            "title": (lines[0] if lines else text)[:110],
            "company": "",
            "location": "",
            "url": link,
            "posted": "",
            "snippet": text[:400],
        })
    return out, last


# ----------------------------------------------------------------- Jobs-Arab
AR_MONTHS = {"يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "مايو": 5, "يونيو": 6,
             "يوليو": 7, "أغسطس": 8, "اغسطس": 8, "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10,
             "نوفمبر": 11, "ديسمبر": 12}


def _ar_date(txt):
    """'24 نوفمبر 2026' → '2026-11-24'"""
    m = re.search(r"(\d{1,2})\s*([^\s\d]+)\s*(\d{4})", txt or "")
    if not m:
        return ""
    d, mon, y = int(m.group(1)), AR_MONTHS.get(m.group(2).strip(), 0), int(m.group(3))
    if not mon:
        return ""
    return f"{y:04d}-{mon:02d}-{d:02d}"


def fetch_jobsarab(query, timeout=25):
    """jobs-arab.com — موقع وظائف مصري محدّث يوميًا وفيه وظايف تدريس كتير في القاهرة."""
    url = "https://www.jobs-arab.com/eg/?s=" + urllib.parse.quote(query)
    body, status = http_get(url, timeout=timeout, retries=2)
    out = []
    if status != 200:
        return out, status
    for blk in body.split('<li class="job">')[1:]:
        m_t = re.search(r'class="job-title">\s*<a href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        if not m_t:
            continue
        m_ex = re.search(r'class="job-excerpt">(.*?)</p>', blk, re.S)
        m_loc = re.search(r'class="job-location">(.*?)</div>', blk, re.S)
        m_date = re.search(r'class="job-date">(.*?)</div>', blk, re.S)
        out.append({
            "source": "Jobs-Arab",
            "title": clean(m_t.group(2)),
            "company": "",
            "location": clean(m_loc.group(1)) if m_loc else "",
            "url": html.unescape(m_t.group(1)),
            "posted": _ar_date(clean(m_date.group(1))) if m_date else "",
            "snippet": clean(m_ex.group(1))[:300] if m_ex else "",
        })
    return out, status
