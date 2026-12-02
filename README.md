# Bratishka — Telegram AI Yordamchi Bot

Bu loyiha Python va Gemini AI yordamida ishlaydigan o'zbek tilidagi hazilkash Telegram botdir.

## Ishga tushirish qadamlari

### 1. Virtual muhit (venv) ochish va faollashtirish
Terminalni loyiha papkasida ochib, quyidagi buyruqlarni bajaring:

**Windows (PowerShell):**
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**Linux / macOS:**
```bash
python3 -m venv venv
source venv/bin/activate
```

### 2. Kerakli kutubxonalarni o'rnatish
```bash
pip install -r requirements.txt
```

### 3. `.env` faylini to'ldirish
`.env` faylini ochib, o'zingizning maxfiy kalitlaringizni yozing:
- `TELEGRAM_BOT_TOKEN` — Telegram'da `@BotFather` dan olingan bot tokeni
- `GEMINI_API_KEY` — [aistudio.google.com](https://aistudio.google.com) dan olingan Gemini API kaliti

### 4. Botni ishga tushirish
```bash
python bot.py
```

## Xavfsizlik qoidalari
- `.env` faylini hech kimga yubormang va GitHub'ga yuklamang (`.gitignore` uni avtomatik yashiradi).
- Agar bot tokeningiz tasodifan ochilib qolsa, darhol Telegram'da `@BotFather` ga kirib `/revoke` buyrug'i orqali eski tokenni bekor qiling va yangi token oling.
