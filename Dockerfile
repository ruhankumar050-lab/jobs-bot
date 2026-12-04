FROM python:3.12-slim
WORKDIR /app
COPY . .
ENV PORT=8000
# البوت + اللوحة في نفس الحاوية
CMD ["sh","-c","python3 bot.py & python3 server.py"]
