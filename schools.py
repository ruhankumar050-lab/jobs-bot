#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
schools.py — متابعة صفحات التوظيف على مواقع المدارس الدولية والخاصة في القاهرة الكبرى.

الفكرة: فيسبوك مقفول (تسجيل دخول إجباري)، لكن كل المدارس الكبيرة عندها صفحة
"وظائف / Careers / Vacancies" على موقعها — ودي متاحة للقراءة، وبنقراها كل دورة.

  python3 schools.py --discover   # يكتشف صفحات التوظيف ويحفظها في schools.json
  python3 schools.py --check      # يقرأ الصفحات ويطلع أي وظيفة تدريس
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse

import sources as S

BASE = os.path.dirname(os.path.abspath(__file__))
SCHOOLS_PATH = os.path.join(BASE, "schools.json")

# المدارس اللي اتأكدنا من مواقعها (تحقق HTTP 200 + عنوان الموقع صح)
SCHOOLS = [
    {"name": "British International School Cairo (BISC)", "site": "https://www.bisc.edu.eg", "area": "6 أكتوبر"},
    {"name": "Modern English School Cairo (MES)", "site": "https://www.mescairo.com", "area": "التجمع/القاهرة الجديدة"},
    {"name": "El Alsson British & American", "site": "https://www.alsson.com", "area": "الجيزة"},
    {"name": "Repton Cairo", "site": "https://www.reptoncairo.com", "area": "التجمع/القاهرة الجديدة"},
    {"name": "Global Paradigm International School", "site": "https://www.globalparadigmschools.com", "area": "التجمع/القاهرة الجديدة"},
    {"name": "Canadian International School of Egypt (CISE)", "site": "https://www.cise-egypt.com", "area": "التجمع/القاهرة الجديدة"},
    {"name": "Maadi British International School (MBIS)", "site": "https://www.mbisegypt.com", "area": "المعادي"},
    {"name": "SABIS / International School of Choueifat Cairo", "site": "https://www.sabis.net", "area": "التجمع/القاهرة الجديدة"},
    {"name": "Notion International School", "site": "https://www.notionis.com", "area": "التجمع/القاهرة الجديدة"},
    {"name": "Modern Education Schools (MES)", "site": "https://www.mes.edu.eg", "area": "التجمع/القاهرة الجديدة"},
    {"name": "Cairo American College (CAC)", "site": "https://www.cacegypt.org", "area": "المعادي"},
    {"name": "Hayah International Academy", "site": "https://www.hayahacademy.com", "area": "التجمع/القاهرة الجديدة"},
    {"name": "Leaders International College", "site": "https://www.leadersinternationalcollege.com", "area": "التجمع/القاهرة الجديدة"},
    {"name": "Malvern College Egypt", "site": "https://malverncollege.edu.eg", "area": "التجمع/القاهرة الجديدة"},
    {"name": "Bedayia International School", "site": "https://www.bedayia.com", "area": "التجمع/القاهرة الجديدة"},
]

CAREER_WORDS = ["career", "careers", "vacanc", "vacancy", "job", "jobs", "recruit", "employment",
                "work-with-us", "workwithus", "join-us", "joinus", "توظيف", "وظائف", "الوظائف"]
LINK_RE = re.compile(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', re.S | re.I)

ROLE_RE = re.compile(
    r"(social\s*studies|humanities|history|geography|social\s*science|business\s*studies|"
    r"دراسات\s*اجتماعي|اجتماعيات|تاريخ|جغرافي)", re.I)
TEACH_RE = re.compile(r"(teacher|instructor|faculty|tutor|مدرس|معلم|محاضر|هيئة\s*التدريس)", re.I)


def load():
    if os.path.exists(SCHOOLS_PATH):
        try:
            with open(SCHOOLS_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"schools": [dict(x, careers="") for x in SCHOOLS]}


def save(data):
    with open(SCHOOLS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def discover(verbose=True):
    """يدور على صفحة التوظيف جوه موقع كل مدرسة."""
    data = load()
    for sch in data["schools"]:
        if sch.get("careers"):
            continue
        base = sch["site"].rstrip("/")
        found = ""
        body, status = S.http_get(base, retries=1)
        if status == 200:
            for href, text in LINK_RE.findall(body):
                blob = (href + " " + text).lower()
                if any(w in blob for w in CAREER_WORDS):
                    if href.startswith("http"):
                        cand = href
                    else:
                        cand = urllib.parse.urljoin(base + "/", href)
                    if cand.startswith("http") and sch["site"].split("//")[1].split("/")[0].replace("www.", "") in cand:
                        found = cand
                        break
        if not found:
            # مسارات شائعة
            for path in ("/careers", "/careers/", "/en/careers", "/about/careers", "/vacancies",
                         "/jobs", "/work-with-us", "/ar/careers", "/توظيف"):
                b, st = S.http_get(base + path, retries=1)
                if st == 200 and any(w in b.lower()[:6000] for w in CAREER_WORDS):
                    found = base + path
                    break
        sch["careers"] = found
        if verbose:
            print(("✅ " if found else "—  ") + sch["name"][:42].ljust(44) + (found or "مفيش صفحة توظيف ظاهرة"))
        save(data)
        time.sleep(0.7)
    return data


def scan(max_schools=6, rotate_key="schools_idx"):
    """يقرأ صفحات التوظيف (بالتبادل) ويطلع الوظائف المناسبة."""
    data = load()
    schools = [s for s in data["schools"] if s.get("careers")]
    out = []
    if not schools:
        return out
    start = 0
    try:
        with open(os.path.join(BASE, "state.json"), encoding="utf-8") as f:
            start = json.load(f).get(rotate_key, 0)
    except Exception:
        pass
    picked = [schools[(start + i) % len(schools)] for i in range(min(max_schools, len(schools)))]
    try:
        st = {}
        p = os.path.join(BASE, "state.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                st = json.load(f)
        st[rotate_key] = (start + max_schools) % max(1, len(schools))
        with open(p, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
    except Exception:
        pass

    for sch in picked:
        body, status = S.http_get(sch["careers"], retries=1)
        if status != 200:
            continue
        text = S.clean(body)
        # نقسم لجمل/سطور ونشوف سطر فيه المادة + كلمة تدريس
        chunks = re.split(r"(?<=[.!؟\n])\s+|\s{3,}", text)
        hits = [c.strip() for c in chunks if ROLE_RE.search(c) and TEACH_RE.search(c) and len(c) < 400]
        if not hits:
            continue
        for h in hits[:3]:
            out.append({
                "source": "موقع المدرسة",
                "title": f"{sch['name']} — {h[:110]}",
                "company": sch["name"],
                "location": sch.get("area", ""),
                "url": sch["careers"],
                "posted": "",
                "snippet": h[:300],
            })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--discover", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.discover:
        d = discover()
        n = len([x for x in d["schools"] if x.get("careers")])
        print(f"\n{n}/{len(d['schools'])} مدرسة عندها صفحة توظيف مقروءة → schools.json")
    elif a.check:
        items = scan(max_schools=15)
        print(f"\n{len(items)} وظيفة/إشارة توظيف:")
        for it in items:
            print(" •", it["title"][:100], "|", it["url"])
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
