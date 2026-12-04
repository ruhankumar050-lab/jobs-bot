#!/usr/bin/env bash
# تثبيت البوت على سيرفر لينكس (Ubuntu/Debian) كخدمة تشتغل 24/7 وتقوم لوحدها بعد أي ريستارت
# الاستخدام:  sudo bash deploy/install_vps.sh
set -e
APP_DIR="/opt/jobs-bot"
SRC_DIR="$(cd "$(dirname "$0")/.." && pwd)"

echo "▶ تحديث النظام وتثبيت Python…"
apt-get update -y -qq
apt-get install -y -qq python3 python3-pip curl

echo "▶ نسخ ملفات المشروع إلى $APP_DIR …"
mkdir -p "$APP_DIR"
cp -r "$SRC_DIR"/. "$APP_DIR"/

if [ ! -f "$APP_DIR/config.json" ]; then echo "❌ config.json مش موجود"; exit 1; fi

echo "▶ إنشاء خدمة systemd للبوت…"
cat > /etc/systemd/system/jobs-bot.service <<UNIT
[Unit]
Description=Jobs Bot - social studies/history teacher search
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$APP_DIR
ExecStart=/usr/bin/python3 -u $APP_DIR/bot.py
Restart=always
RestartSec=10
StandardOutput=append:$APP_DIR/bot.log
StandardError=append:$APP_DIR/bot.log

[Install]
WantedBy=multi-user.target
UNIT

echo "▶ إنشاء خدمة اللوحة…"
cat > /etc/systemd/system/jobs-dashboard.service <<UNIT
[Unit]
Description=Jobs Bot Dashboard
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$APP_DIR
Environment=PORT=8000
ExecStart=/usr/bin/python3 $APP_DIR/server.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable jobs-bot jobs-dashboard >/dev/null 2>&1
systemctl restart jobs-bot jobs-dashboard

sleep 2
echo
echo "✅ تم! البوت شغال 24/7 وهيرجع لوحده بعد أي ريستارت."
echo "   • متابعة اللوج:   tail -f $APP_DIR/bot.log"
echo "   • حالة الخدمة:    systemctl status jobs-bot --no-pager"
echo "   • اللوحة:         http://$(curl -s ifconfig.me 2>/dev/null || echo SERVER-IP):8000"
echo "   • إيقاف مؤقت:     systemctl stop jobs-bot"
