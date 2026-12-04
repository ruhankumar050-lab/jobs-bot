#!/usr/bin/env bash
# تشغيل البوت + لوحة التحكم مع بعض
cd "$(dirname "$0")"
echo "▶ البوت شغال في الخلفية…"
nohup python3 bot.py >> bot.log 2>&1 &
echo $! > bot.pid
sleep 1
echo "▶ لوحة التحكم: http://localhost:8000"
python3 server.py
