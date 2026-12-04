#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""server.py — لوحة تحكم بسيطة لعرض الوظائف اللي البوت لاقاها (بدون مكتبات خارجية)."""
import json
import os
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "jobs.db")
STATUS_PATH = os.path.join(BASE, "status.json")
CFG_PATH = os.path.join(BASE, "config.json")
PORT = int(os.environ.get("PORT", 8000))


def read_jobs(limit=500):
    if not os.path.exists(DB_PATH):
        return []
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT source,title,company,location,area,url,posted,snippet,score,first_seen "
        "FROM jobs ORDER BY score DESC, first_seen DESC LIMIT ?", (limit,)).fetchall()
    con.close()
    return [dict(r) for r in rows]


def read_status():
    try:
        with open(STATUS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"sources": {}, "started": "—"}


def read_cfg():
    try:
        with open(CFG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


PAGE = """<!DOCTYPE html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>بوت وظائف مدرس الدراسات الاجتماعية والتاريخ — القاهرة و6 أكتوبر</title>
<style>
*{box-sizing:border-box}
body{margin:0;font-family:'Segoe UI',Tahoma,Arial,sans-serif;background:#0e1521;color:#e8eef7}
header{padding:18px 20px;background:linear-gradient(135deg,#12283f,#1b3f66);border-bottom:1px solid #24405f}
h1{margin:0;font-size:19px}
.sub{color:#93a7bf;font-size:13px;margin-top:5px}
.wrap{max-width:1180px;margin:0 auto;padding:18px 16px 60px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:16px 0}
.card{background:#16202e;border:1px solid #24334a;border-radius:12px;padding:12px 14px}
.card .k{color:#8fa4bd;font-size:12px}
.card .v{font-size:20px;font-weight:700;margin-top:4px}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-inline-end:6px}
.ok{background:#28c76f}.bad{background:#ff5b5b}.warn{background:#ffb020}
.bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:14px 0 6px}
input,select,button{background:#16202e;color:#e8eef7;border:1px solid #2a3d58;border-radius:9px;padding:9px 12px;font-size:14px;font-family:inherit}
button{cursor:pointer;background:#1f6feb;border-color:#1f6feb;font-weight:600}
button:hover{background:#2a7dfa}
table{width:100%;border-collapse:collapse;margin-top:10px;font-size:14px}
th,td{text-align:right;padding:11px 10px;border-bottom:1px solid #1e2b3d;vertical-align:top}
th{color:#8fa4bd;font-weight:600;font-size:12.5px;position:sticky;top:0;background:#0e1521}
tr:hover td{background:#141e2b}
a.j{color:#9ecbff;text-decoration:none;font-weight:600}
a.j:hover{text-decoration:underline}
.tag{font-size:11px;padding:2px 8px;border-radius:20px;background:#1e3a5f;color:#a9c7ea;white-space:nowrap}
.hot{background:#4a2a12;color:#ffc078}
.meta{color:#8fa4bd;font-size:12px;margin-top:3px}
.empty{padding:40px;text-align:center;color:#8fa4bd}
.banner{background:#2a1f0e;border:1px solid #6b4a15;color:#ffcf7a;padding:12px 14px;border-radius:10px;margin:14px 0;font-size:13.5px;line-height:1.7}
.banner code{background:#0e1521;padding:2px 6px;border-radius:5px;color:#ffd99a}
</style></head><body>
<header>
  <h1>🎓 بوت وظائف «مدرس دراسات اجتماعية / تاريخ» — القاهرة الكبرى + 6 أكتوبر</h1>
  <div class="sub" id="sub">جاري التحميل…</div>
</header>
<div class="wrap">
  <div id="banner"></div>
  <div class="cards" id="cards"></div>
  <div class="bar">
    <input id="q" placeholder="بحث بالاسم أو المدرسة أو المصدر…" style="flex:1;min-width:220px">
    <select id="src"><option value="">كل المصادر</option></select>
    <select id="area"><option value="">كل المناطق</option></select>
    <select id="sc"><option value="">كل الدرجات</option><option value="3">🔥 مناسب جدًا</option><option value="2">✅ مناسب</option><option value="1">• قريب</option></select>
    <button onclick="load()">تحديث</button>
  </div>
  <div id="list"></div>
</div>
<script>
let JOBS=[];
function esc(s){return (s||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function stars(s){return s>=3.5?'hot':''}
function render(){
  const q=document.getElementById('q').value.trim().toLowerCase();
  const src=document.getElementById('src').value, sc=document.getElementById('sc').value;
  const ar=document.getElementById('area').value;
  let rows=JOBS.filter(j=>{
    if(src && j.source!==src) return false;
    if(ar && (j.area||'')!==ar) return false;
    if(sc && j.score < parseFloat(sc)) return false;
    if(q && !((j.title||'')+' '+(j.company||'')+' '+(j.location||'')+' '+j.source).toLowerCase().includes(q)) return false;
    return true;
  });
  if(!rows.length){document.getElementById('list').innerHTML='<div class="empty">مفيش وظائف مطابقة لحد الآن — البوت لسه بيدور، سيب الصفحة مفتوحة.</div>';return}
  let h='<table><thead><tr><th>الوظيفة</th><th>المدرسة/الشركة</th><th>المنطقة</th><th>المصدر</th><th>اتلاقت</th></tr></thead><tbody>';
  for(const j of rows){
    h+=`<tr><td><a class="j" href="${esc(j.url)}" target="_blank" rel="noopener">${esc(j.title)}</a>
        ${j.snippet?`<div class="meta">${esc(j.snippet.slice(0,120))}…</div>`:''}</td>
        <td>${esc(j.company)||'—'}</td><td>${esc(j.area)||esc(j.location)||'—'}</td>
        <td><span class="tag ${stars(j.score)}">${esc(j.source)}${j.score>=3.5?' 🔥':''}</span></td>
        <td class="meta">${esc(j.first_seen)||''}</td></tr>`;
  }
  document.getElementById('list').innerHTML=h+'</tbody></table>';
}
function load(){
  fetch('/api/jobs').then(r=>r.json()).then(d=>{
    JOBS=d.jobs||[];
    const sels=document.getElementById('src');
    const cur=sels.value; const set=[...new Set(JOBS.map(j=>j.source))].sort();
    sels.innerHTML='<option value="">كل المصادر</option>'+set.map(s=>`<option ${s===cur?'selected':''}>${esc(s)}</option>`).join('');
    const asel=document.getElementById('area'), acur=asel.value;
    const areas=[...new Set(JOBS.map(j=>j.area).filter(Boolean))].sort();
    asel.innerHTML='<option value="">كل المناطق</option>'+areas.map(a=>`<option ${a===acur?'selected':''}>${esc(a)}</option>`).join('');
    render();
  });
  fetch('/api/status').then(r=>r.json()).then(st=>{
    const srcs=st.sources||{};
    const nsrc=Object.keys(srcs).length, ok=Object.values(srcs).filter(x=>x.ok).length;
    document.getElementById('sub').textContent =
      `آخر دورة: ${st.finished||'—'} · ${st.total_jobs||0} وظيفة في القاعدة · الدورة الجاية: ${st.next_run||'—'} · كل ${st.interval_minutes||30} دقيقة`;
    document.getElementById('cards').innerHTML = `
      <div class="card"><div class="k">وظائف في القاعدة</div><div class="v">${st.total_jobs||JOBS.length||0}</div></div>
      <div class="card"><div class="k">جديد آخر دورة</div><div class="v">${st.new||0}</div></div>
      <div class="card"><div class="k">مصادر شغالة</div><div class="v"><span class="dot ${ok?'ok':'bad'}"></span>${ok}/${nsrc}</div></div>
      <div class="card"><div class="k">مدة آخر دورة</div><div class="v">${st.duration_s||0}s</div></div>`;
    const srcHtml=Object.entries(srcs).map(([k,v])=>
      `<div class="meta"><span class="dot ${v.ok?'ok':'warn'}"></span><b>${esc(k)}</b> — ${esc(v.note||'')} (${v.found||0} نتيجة)</div>`).join('');
    const cfg=st.telegram_configured;
    let b='';
    if(cfg===false) b=`<div class="banner">⚠️ <b>الإشعارات مش متفعلة بعد.</b> عشان توصلك رسالة تليجرام على موبايلك أول ما تنزل وظيفة:
      افتح <code>@BotFather</code> في تليجرام → <code>/newbot</code> → هات التوكن → حطه في <code>config.json</code> في <code>bot_token</code>،
      ابعت <code>/start</code> للبوت بتاعك، وبعدين شغّل <code>python3 bot.py --find-chat-id</code> وحط الرقم في <code>chat_id</code>.
      <br>الخطوات بالتفصيل في ملف <code>SETUP-AR.md</code>.</div>`;
    document.getElementById('banner').innerHTML=b+(srcHtml?`<div class="card" style="margin-bottom:6px"><div class="k">حالة المصادر</div>${srcHtml}</div>`:'');
  });
}
load(); setInterval(load,60000);
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        b = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = urlparse(self.path).path
        if p in ("/", "/index.html"):
            st = read_status()
            cfg = read_cfg()
            tg = cfg.get("notify", {}).get("telegram", {})
            st["telegram_configured"] = bool(tg.get("bot_token") and tg.get("chat_id"))
            page = PAGE
            return self._send(200, page)
        if p == "/api/jobs":
            return self._send(200, json.dumps({"jobs": read_jobs()}, ensure_ascii=False),
                              "application/json; charset=utf-8")
        if p == "/api/status":
            st = read_status()
            cfg = read_cfg()
            tg = cfg.get("notify", {}).get("telegram", {})
            st["telegram_configured"] = bool(tg.get("bot_token") and tg.get("chat_id"))
            return self._send(200, json.dumps(st, ensure_ascii=False),
                              "application/json; charset=utf-8")
        if p == "/health":
            return self._send(200, "ok", "text/plain")
        return self._send(404, "<h1>404</h1>")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"لوحة التحكم شغالة على المنفذ {PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
