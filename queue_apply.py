#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
queue_apply.py — تجهيز طابور التقديم (يشتغل مع الوكيل اللي عنده صلاحية جيميل)

بيقرا apply_queue.json من المستودع، وبيحاول يلاقي إيميل التوظيف لأي وظيفة
ملهاش إيميل، عن طريق تجربة صناديق البريد المعتادة على دومين الشركة
والتأكد منها بـ SMTP (مش تخمين).

الاستخدام:
  python3 queue_apply.py            # يعرض اللي محتاج تقديم
  python3 queue_apply.py --update   # يحدّث الإيميلات اللي اتأكدت في الطابور
"""
import json, re, sys, argparse, urllib.request
import concurrent.futures as cf
import smtplib
import dns.resolver

RAW = "https://raw.githubusercontent.com/ruhankumar050-lab/jobs-bot/main/apply_queue.json"
BOXES = ["hr", "careers", "recruitment", "recruit", "jobs", "vacancies", "apply", "info", "admin"]

# خرائط نتأكد منها يدويًا (اسم شركة → دومين)
KNOWN_DOMAINS = {
    "egypt education platform eep": ["eep-eg.com"],
    "eep": ["eep-eg.com"],
    "prime international school": ["eep-eg.com", "primeschools.com"],
    "gems": ["gemseducation.com"],
    "hayah": ["hayahacademy.com"],
    "sabis": ["sabis.net"],
    "bedayia": ["bedayia.com"],
}

res = dns.resolver.Resolver(); res.timeout = 4; res.lifetime = 6


def domain_alive(d):
    try:
        res.resolve(d, "MX"); return True
    except Exception:
        return False


def smtp_ok(addr):
    dom = addr.split("@")[-1]
    try:
        mx = sorted([(r.preference, str(r.exchange).rstrip(".")) for r in res.resolve(dom, "MX")])[0][1]
        s = smtplib.SMTP(timeout=12); s.connect(mx, 25); s.ehlo("mail.sultanhistory.com")
        try: s.starttls(); s.ehlo("mail.sultanhistory.com")
        except Exception: pass
        c, _ = s.mail("sultanhistory1@gmail.com")
        if c >= 400: s.quit(); return False
        c, _ = s.rcpt(addr); s.quit()
        return c in (250, 251)
    except Exception:
        return False


def candidates(company):
    """دومينات مرشحة من اسم الشركة"""
    key = company.strip().lower()
    if key in KNOWN_DOMAINS:
        return KNOWN_DOMAINS[key]
    words = [w for w in re.split(r"[^a-zA-Z0-9]+", company) if len(w) > 2 and
             w.lower() not in ("school", "schools", "academy", "international", "the", "and", "ltd", "for")]
    out = []
    if words:
        j = "".join(w.lower() for w in words[:3])
        out += [f"{j}.com", f"{j}.com.eg", f"{j}.edu.eg"]
    return out


def find_emails(company):
    found = []
    for dom in candidates(company):
        if not domain_alive(dom):
            continue
        with cf.ThreadPoolExecutor(max_workers=6) as ex:
            futs = {ex.submit(smtp_ok, f"{b}@{dom}"): f"{b}@{dom}" for b in BOXES[:6]}
            for f in cf.as_completed(futs):
                if f.result():
                    found.append(futs[f])
        if found:
            break
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--update", action="store_true")
    a = ap.parse_args()

    data = json.loads(urllib.request.urlopen(RAW, timeout=30).read().decode())
    jobs = data.get("jobs", [])
    pending = [j for j in jobs if j.get("status") in ("pending", "no_email") and not j.get("email")]
    print(f"الطابور: {len(jobs)} وظيفة | محتاجة شغل: {len(pending)}\n")

    updated = 0
    for j in pending:
        comp = j.get("company") or ""
        print(f"• {j['title'][:60]}")
        print(f"  {comp or '(من غير اسم شركة)'}")
        em = find_emails(comp) if comp else []
        if em:
            print(f"  ✅ إيميل متأكد: {', '.join(em)}")
            if a.update:
                j["email"] = em[0]; j["status"] = "pending"; updated += 1
        else:
            print("  ❌ مالقيش إيميل — محتاج تقديم من اللينك")
        print()

    if a.update and updated:
        data["jobs"] = jobs
        json.dump(data, open("apply_queue.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"اتحدّث {updated} وظيفة في apply_queue.json — ارفعه للمستودع")


if __name__ == "__main__":
    main()
