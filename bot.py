import os
import time
import logging
import sqlite3
import threading
import xml.etree.ElementTree as ET
import base64
import hashlib
import secrets
import ast
import math
import re
import random
import html
import string
import functools
import re
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from io import BytesIO
from collections import defaultdict, deque
from datetime import datetime, timedelta
from urllib.parse import quote, quote_plus
import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import types
from telegram import (
    Update,
    BotCommand,
    MenuButtonCommands,
    MenuButtonWebApp,
    WebAppInfo,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.constants import ChatType
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    CallbackQueryHandler,
    filters,
)
import games

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

load_dotenv()
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb")

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
WEBAPP_URL = os.getenv("WEBAPP_URL", "")

if not TELEGRAM_TOKEN or not GEMINI_API_KEY:
    raise ValueError("XATO: .env faylida TELEGRAM_BOT_TOKEN yoki GEMINI_API_KEY topilmadi!")

with open("persona.txt", "r", encoding="utf-8") as f:
    PERSONA = f.read().strip()

gemini_client = genai.Client(api_key=GEMINI_API_KEY, http_options={"api_version": "v1beta"})
MODEL_ID = "gemini-2.5-flash"

FALLBACK_PROVIDERS = [
    {"name": "Groq", "base_url": "https://api.groq.com/openai/v1", "api_key": GROQ_API_KEY, "model": "llama-3.3-70b-versatile"},
    {"name": "OpenAI", "base_url": "https://api.openai.com/v1", "api_key": OPENAI_API_KEY, "model": "gpt-4o-mini"},
    {"name": "OpenRouter", "base_url": "https://api.openrouter.ai/api/v1", "api_key": OPENROUTER_API_KEY, "model": "google/gemini-2.0-flash-001"},
]

# ---- Ma'lumotlar bazasi (SQLite) ----
DB_PATH = "bratishka.db"
db_lock = threading.Lock()
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
conn.row_factory = sqlite3.Row
with db_lock:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER, role TEXT, content TEXT, ts REAL
        );
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER, amount REAL, category TEXT, ts REAL
        );
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER, text TEXT, due REAL
        );
        CREATE TABLE IF NOT EXISTS settings (
            chat_id INTEGER PRIMARY KEY, lang TEXT
        );
        CREATE TABLE IF NOT EXISTS clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER, name TEXT, info TEXT, ts REAL
        );
        CREATE TABLE IF NOT EXISTS todos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER, task TEXT, done INTEGER DEFAULT 0, ts REAL
        );
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER, text TEXT, ts REAL
        );
        """
    )
    conn.commit()

# ---- Xotira (DB'dan yuklanadi) ----
chat_histories: dict[int, deque] = {}
user_timestamps: dict[int, deque] = defaultdict(lambda: deque(maxlen=5))
voice_enabled_chats: set[int] = set()
google_enabled_chats: set[int] = set()
last_bot_message: dict[int, int] = {}

LANG_DIRECTIVE = {
    "uz": "Foydalanuvchiga o'zbek tilida (lotin yozuvida) javob ber.",
    "ru": "Отвечай пользователю на русском языке.",
    "en": "Reply to the user in English.",
}
LANG_NAME = {"uz": "O'zbek", "ru": "Rus", "en": "Ingliz"}


def get_lang(chat_id: int) -> str:
    with db_lock:
        row = conn.execute("SELECT lang FROM settings WHERE chat_id=?", (chat_id,)).fetchone()
    return row["lang"] if row and row["lang"] else "uz"


def set_lang(chat_id: int, lang: str) -> None:
    with db_lock:
        conn.execute(
            "INSERT INTO settings(chat_id, lang) VALUES(?,?) "
            "ON CONFLICT(chat_id) DO UPDATE SET lang=excluded.lang",
            (chat_id, lang),
        )
        conn.commit()


def build_system_instruction(chat_id: int) -> str:
    return PERSONA + "\n" + LANG_DIRECTIVE.get(get_lang(chat_id), LANG_DIRECTIVE["uz"])


def get_history(chat_id: int) -> deque:
    if chat_id in chat_histories:
        return chat_histories[chat_id]
    with db_lock:
        rows = conn.execute(
            "SELECT role, content FROM history WHERE chat_id=? ORDER BY id DESC LIMIT 10",
            (chat_id,),
        ).fetchall()
    dq: deque = deque(maxlen=10)
    for row in reversed(rows):
        dq.append(types.Content(role=row["role"], parts=[types.Part.from_text(text=row["content"])]))
    chat_histories[chat_id] = dq
    return dq


def add_history(chat_id: int, role: str, content: str) -> None:
    dq = get_history(chat_id)
    dq.append(types.Content(role=role, parts=[types.Part.from_text(text=content)]))
    with db_lock:
        conn.execute(
            "INSERT INTO history(chat_id, role, content, ts) VALUES(?,?,?,?)",
            (chat_id, role, content, time.time()),
        )
        conn.execute(
            "DELETE FROM history WHERE chat_id=? AND id NOT IN "
            "(SELECT id FROM history WHERE chat_id=? ORDER BY id DESC LIMIT 10)",
            (chat_id, chat_id),
        )
        conn.commit()


def is_rate_limited(user_id: int) -> bool:
    now = time.time()
    timestamps = user_timestamps[user_id]
    while timestamps and now - timestamps[0] > 60:
        timestamps.popleft()
    if len(timestamps) >= 5:
        return True
    timestamps.append(now)
    return False


# ---- AI ----
async def call_fallback_ai(chat_id: int) -> str | None:
    messages = [{"role": "system", "content": build_system_instruction(chat_id)}]
    for item in get_history(chat_id):
        role = "assistant" if item.role == "model" else "user"
        text = "".join(part.text or "" for part in (item.parts or []))
        messages.append({"role": role, "content": text})
    for provider in FALLBACK_PROVIDERS:
        if not provider["api_key"]:
            continue
        url = provider["base_url"].rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {provider['api_key']}", "Content-Type": "application/json"}
        payload = {"model": provider["model"], "messages": messages}
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
                if resp.status_code == 200:
                    content = resp.json()["choices"][0]["message"]["content"]
                    if content:
                        logger.info("Zaxira AI (%s) ishladi", provider["name"])
                        return content
                logger.error("%s xatosi (%s): %s", provider["name"], resp.status_code, resp.text[:300])
        except Exception as e:
            logger.error("%s ulanish xatosi: %s", provider["name"], e)
    return None


async def ask_ai(chat_id: int, prompt: str) -> str:
    """Umumiy AI savol (buyruqlar uchun) — Gemini, so'ng zaxira."""
    try:
        resp = gemini_client.models.generate_content(
            model=MODEL_ID,
            contents=[types.Content(role="user", parts=[types.Part.from_text(text=prompt)])],
            config=types.GenerateContentConfig(system_instruction=build_system_instruction(chat_id)),
        )
        if resp.text:
            return resp.text
    except Exception as e:
        logger.error("Gemini (buyruq) xatosi: %s", e)
    return await call_fallback_ai(chat_id) or "hozir javob bera olmadim"


# ---- Bepul tashqi API'lar ----
async def get_weather(city: str) -> str | None:
    try:
        async with httpx.AsyncClient(timeout=20.0) as c:
            g = await c.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city, "count": 1, "language": "en", "format": "json"},
            )
            results = g.json().get("results")
            if not results:
                return None
            loc = results[0]
            w = await c.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": loc["latitude"],
                    "longitude": loc["longitude"],
                    "current": "temperature_2m,wind_speed_10m",
                },
            )
            cur = w.json().get("current", {})
            temp = cur.get("temperature_2m")
            wind = cur.get("wind_speed_10m")
            if temp is None:
                return None
            return f"{loc['name']}: {temp}°C, shamol {wind} km/soat"
    except Exception as e:
        logger.error("Ob-havo xatosi: %s", e)
        return None


async def get_currency() -> str:
    try:
        async with httpx.AsyncClient(timeout=20.0) as c:
            r = await c.get("https://open.er-api.com/v6/latest/USD")
            rates = r.json().get("rates", {})
            uzs = rates.get("UZS")
            eur = rates.get("EUR")
            rub = rates.get("RUB")
            if not uzs:
                return "valyuta ma'lumotini olmadim"
            eur_uzs = uzs / eur if eur else 0
            rub_uzs = uzs / rub if rub else 0
            return (
                f"1 USD = {uzs:.2f} UZS\n"
                f"1 EUR = {eur_uzs:.2f} UZS\n"
                f"1 RUB = {rub_uzs:.2f} UZS"
            )
    except Exception as e:
        logger.error("Valyuta xatosi: %s", e)
        return "valyuta ma'lumotini olmadim"


async def get_prayer_times(city: str) -> str | None:
    try:
        async with httpx.AsyncClient(timeout=20.0) as c:
            g = await c.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city, "count": 1, "language": "en", "format": "json"},
            )
            results = g.json().get("results")
            if not results:
                return None
            loc = results[0]
            date_str = datetime.now().strftime("%d-%m-%Y")
            r = await c.get(
                f"https://api.aladhan.com/v1/timings/{date_str}",
                params={"latitude": loc["latitude"], "longitude": loc["longitude"], "method": 3},
            )
            t = r.json()["data"]["timings"]
            return (
                f"{loc['name']} namoz vaqtlari:\n"
                f"Bomdod {t['Fajr']}\nQuyosh {t['Sunrise']}\nPeshin {t['Dhuhr']}\n"
                f"Asr {t['Asr']}\nMagrib {t['Maghrib']}\nIshoning {t['Isha']}"
            )
    except Exception as e:
        logger.error("Namoz vaqtlari xatosi: %s", e)
        return None


async def generate_image(prompt: str) -> bytes | None:
    try:
        url = f"https://image.pollinations.ai/prompt/{quote(prompt)}?width=1024&height=1024&nologo=true"
        async with httpx.AsyncClient(timeout=120.0) as c:
            r = await c.get(url)
            if r.status_code == 200:
                return r.content
            logger.error("Rasm xatosi (%s)", r.status_code)
    except Exception as e:
        logger.error("Rasm yaratish xatosi: %s", e)
    return None


# ---- Yordamchi ----
def is_group(chat_type: str) -> bool:
    return chat_type in (ChatType.GROUP, ChatType.SUPERGROUP)


async def send_reply(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, as_voice: bool = False):
    message = update.effective_message
    if as_voice:
        audio_bytes = await text_to_speech(text)
        if audio_bytes:
            voice_file = BytesIO(audio_bytes)
            voice_file.name = "bratishka.mp3"
            if update.business_message and message.business_connection_id:
                return await context.bot.send_voice(chat_id=update.effective_chat.id, voice=voice_file, business_connection_id=message.business_connection_id)
            else:
                return await message.reply_voice(voice=voice_file)
    if update.business_message and message.business_connection_id:
        return await context.bot.send_message(chat_id=update.effective_chat.id, text=text, business_connection_id=message.business_connection_id, reply_markup=delete_button())
    else:
        return await message.reply_text(text, reply_markup=delete_button())


def delete_button() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("O'chir", callback_data="del")]])


async def respond(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, **kwargs):
    """Javob yuboradi va oxirgi bot xabarini eslab qoladi (/ochir, /tahrir uchun)."""
    kwargs.setdefault("reply_markup", delete_button())
    msg = await update.message.reply_text(text, **kwargs)
    if update.effective_chat:
        last_bot_message[update.effective_chat.id] = msg.message_id
    return msg


async def text_to_speech(text: str) -> bytes | None:
    if not ELEVENLABS_API_KEY:
        return None
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
    headers = {"xi-api-key": ELEVENLABS_API_KEY, "Content-Type": "application/json"}
    payload = {"text": text, "model_id": "eleven_multilingual_v2"}
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code == 200:
                return resp.content
            logger.error("ElevenLabs xatosi (%s): %s", resp.status_code, resp.text)
    except Exception as e:
        logger.error("ElevenLabs ulanish xatosi: %s", e)
    return None


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Qidiruv", callback_data="menu:search"), InlineKeyboardButton("Ovoz", callback_data="menu:voice")],
            [InlineKeyboardButton("Til", callback_data="menu:lang"), InlineKeyboardButton("Yordam", callback_data="menu:help")],
        ]
    )


# ---- Buyruqlar ----
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "Salom! Men Bratishkaman — AI yordamching.\n\n"
        "Quyidagi buyruqlardan foydalanishing mumkin:\n"
        "/google — internetdan qidirish\n/nogoogle — qidiruvni o'chirish\n"
        "/ovoz — ovozli javob\n/til — tanlangan til (uz, ru, en)\n"
        "/havo <shahar> — ob-havo\n/valyuta — valyuta kursi\n"
        "/namoz <shahar> — namoz vaqtlari\n/duo — duo\n"
        "/post <mavzu> — post matni\n/rastm <tavsif> — rasm yaratish\n"
        "/video-idea — video syujet\n/caption — rasm izohi\n"
        "/sorov — so'rovnoma (poll)\n/tabrik — tabrik yozish\n"
        "/eslatma <vaqt> <ish> — eslatma\n/bugun — bugungi reja\n"
        "/hisob — xarajatlar\n/tanlov — maslahat\n"
        "/ochir — oxirgi javobni o'chirish\n/tozala — xotirani tozalash\n\n"
        "Qo'shimcha:\n"
        "/qidir <so'z> — Google+YouTube havolasi\n/ovozlash <matn> — matnni ovoz qilish\n"
        "/qisqartir <link> — havolani qisqartirish\n/soglik <shahar> — havo sifati\n"
        "/qimmat oltin|bitcoin — qimmat/xabar\n/futbol <jamoa> — futbol natijalari\n"
        "/yanglik [mavzu] — so'nggi 10 ta yanglik\n"
        "/reja <mavzu> — biznes reja\n/xarajat_hisobot — oylik hisobot\n"
        "/mijoz <ism> <izoh> — mijoz qo'shish\n/mijozlar — mijozlar ro'yxati\n"
        "/hikoya — hikoya\n/topishmoq — topishmoq\n/kinopoisk — film tavsiyasi\n"
        "/podkast <mavzu> — podkast\n/stat — statistika\n\n"
        "O'lamshumul funksiyalar:\n"
        "/translate /wiki /define /quran /hijri /crypto /convert\n"
        "/quote /fact /joke /advice /trivia /qr /time /sun\n"
        "/password /hash /base64 /calc /dice /coin /eightball /choose\n"
        "/age /countdown /todo /note /poem /summary /tahlil\n"
        "/game — 22 ta o'yin (retro, simulyator, sport, puzzle, quiz, cards)\n\n"
        "Rasm yuborsang — tahlil qilaman. Pastdagi tugmalar orqali ham foydalanish mumkin."
    )
    await respond(update, context, text, reply_markup=main_menu_keyboard())


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    if query.data == "del":
        try:
            await query.delete_message()
        except Exception as e:
            logger.error("Tugma orqali o'chirish xatosi: %s", e)
        return
    action = query.data.split(":", 1)[1]
    chat_id = update.effective_chat.id
    if action == "search":
        google_enabled_chats.add(chat_id)
        await query.edit_message_text("Web qidiruv yoqildi! Endi /google yoqilgan holatda savol yoz.")
    elif action == "voice":
        if chat_id in voice_enabled_chats:
            voice_enabled_chats.remove(chat_id)
            await query.edit_message_text("Ovozli rejim o'chirildi.")
        else:
            voice_enabled_chats.add(chat_id)
            await query.edit_message_text("Ovozli rejim yoqildi!")
    elif action == "lang":
        cur = get_lang(chat_id)
        nxt = {"uz": "ru", "ru": "en", "en": "uz"}[cur]
        set_lang(chat_id, nxt)
        await query.edit_message_text(f"Til o'zgartirildi: {LANG_NAME[nxt]}")
    elif action == "help":
        await query.edit_message_text(
            "Buyruqlar: /google /nogoogle /ovoz /til /havo /valyuta /namoz /duo "
            "/post /rastm /video_idea /caption /sorov /tabrik /eslatma /bugun /hisob /tanlov /ochir /tozala"
        )


async def clear_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    chat_histories.pop(chat_id, None)
    with db_lock:
        conn.execute("DELETE FROM history WHERE chat_id=?", (chat_id,))
        conn.commit()
    await respond(update, context, "Bo'ldi, bu chatdagi eski gaplarni unutdim!")


async def voice_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if chat_id in voice_enabled_chats:
        voice_enabled_chats.remove(chat_id)
        await respond(update, context, "Ovozli rejim o'chirildi.")
    else:
        voice_enabled_chats.add(chat_id)
        await respond(update, context, "Ovozli rejim yoqildi!")


async def google_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    google_enabled_chats.add(update.effective_chat.id)
    await respond(update, context, "Web qidiruv yoqildi!")


async def nogoogle_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    google_enabled_chats.discard(update.effective_chat.id)
    await respond(update, context, "Web qidiruv o'chirildi.")


async def lang_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if not context.args:
        await respond(update, context, f"Hozirgi til: {LANG_NAME[get_lang(chat_id)]}\n/til uz yoki /til ru yoki /til en")
        return
    lang = context.args[0].lower()
    if lang not in LANG_DIRECTIVE:
        await respond(update, context, "Mavjud tillar: uz, ru, en")
        return
    set_lang(chat_id, lang)
    await respond(update, context, f"Til o'zgartirildi: {LANG_NAME[lang]}")


async def weather_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await respond(update, context, "/havo Toshkent")
        return
    city = " ".join(context.args)
    info = await get_weather(city)
    await respond(update, context, info or "shahar topilmadi")


async def currency_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await respond(update, context, await get_currency())


async def prayer_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await respond(update, context, "/namoz Toshkent")
        return
    city = " ".join(context.args)
    info = await get_prayer_times(city)
    await respond(update, context, info or "ma'lumot topilmadi")


DUOS = [
    "Ey Robbimiz! Dunyoda ham, oxiratda ham yaxshilik ato et, do'zonx azobidan saqla. (Baqara 201)",
    "Ey Robbim! Menga hikmat ato et va meni solihlar zinasiga qo'sh. (Naml 27)",
    "Ey Robbim! Men o'zimga zug'lat etilgan ishlarda xatoga yo'l qo'ysam, meni kechir. (Baqara 286)",
    "Ey Robbimiz! Bizga sabr ato et, oyoqlarimizni mahkam qil va kofir qawmga qarshi bizga yordam ber. (Baqara 286)",
]

PROVERBS = [
    "Yetti o'lchab, bir kes.",
    "Dala dastasi, jona dastasi.",
    "Mehnat qilsang — rohat ko'rasan.",
    "Ilm — yorug'lik, jaholat — zulmat.",
    "Sabring chidamli bo'lsin, ishning bajarilishiga ishonch hosil qil.",
    "Ota — bolaga, bola — elga o'xshasin.",
    "Harakatda baraka bor.",
    "Vaqting ketar — baxting ketar.",
]


async def duo_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    import random
    await respond(update, context, random.choice(DUOS))


async def post_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    topic = " ".join(context.args) or "umumiy mavzu"
    text = await ask_ai(update.effective_chat.id, f"{topic} haqida Instagram/Telegram uchun qisqa, jozibali post yoz, oxirida 5 ta mos hashtag qo'sh.")
    await respond(update, context, text)


async def image_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    prompt = " ".join(context.args)
    if not prompt:
        await respond(update, context, "/rastm quyosh botgan tog' manzarasi")
        return
    await respond(update, context, "rasm chizilyapti, biroz kuting...")
    img = await generate_image(prompt)
    if img:
        await update.message.reply_photo(BytesIO(img))
    else:
        await respond(update, context, "rasm yaratib bo'lmadi")


async def video_idea_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = await ask_ai(update.effective_chat.id, "YouTube/TikTok uchun qiziqarli video syujet (g'oya, syujet, 3 ta bosqich) yoz.")
    await respond(update, context, text)


async def caption_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    reply = msg.reply_to_message
    if reply and reply.photo:
        await msg.reply_text("izoh yozilyapti...")
        try:
            file = await context.bot.get_file(reply.photo[-1].file_id)
            buf = BytesIO()
            await file.download_to_memory(buf)
            image_part = types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg")
            resp = gemini_client.models.generate_content(
                model=MODEL_ID,
                contents=[types.Content(role="user", parts=[image_part, types.Part.from_text(text="Bu rasm uchun qisqa, qiziqarli izoh yoz.")])],
            )
            await msg.reply_text(resp.text or "izoh topilmadi")
        except Exception as e:
            logger.error("Caption xatosi: %s", e)
            await msg.reply_text("izoh yozib bo'lmadi")
    else:
        text = await ask_ai(update.effective_chat.id, "Bitta rasm uchun qisqa, qiziqarli caption yoz.")
        await msg.reply_text(text)


async def poll_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await respond(update, context, "/sorov Savol?; Variant1; Variant2; Variant3")
        return
    raw = " ".join(context.args)
    parts = [p.strip() for p in raw.split(";") if p.strip()]
    question = parts[0]
    options = parts[1:]
    if len(options) < 2:
        await respond(update, context, "kamida 2 ta variant kerak: /so'rov Savol?; Ha; Yo'q")
        return
    await context.bot.send_poll(chat_id=update.effective_chat.id, question=question, options=options, is_anonymous=False)


async def tabrik_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    name = " ".join(context.args) or "do'stingiz"
    text = await ask_ai(update.effective_chat.id, f"{name} uchun iliq, samimiy tug'ilgan kun tabrigi yoz (o'zbekcha).")
    await respond(update, context, text)


def parse_due(token: str) -> float | None:
    now = datetime.now()
    token = token.strip().lower()
    try:
        if token.endswith("m") or token.endswith("min"):
            n = int(token.rstrip("min"))
            return (now + timedelta(minutes=n)).timestamp()
        if token.endswith("h") or token.endswith("soat"):
            n = int(token.rstrip("soat"))
            return (now + timedelta(hours=n)).timestamp()
        if token.endswith("d") or token.endswith("kun"):
            n = int(token.rstrip("kun"))
            return (now + timedelta(days=n)).timestamp()
        if ":" in token:
            hh, mm = map(int, token.split(":"))
            target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if target < now:
                target += timedelta(days=1)
            return target.timestamp()
    except Exception:
        return None
    return None


async def reminder_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    data = context.job.data
    try:
        await context.bot.send_message(chat_id=data["chat_id"], text=f"Eslatma: {data['text']}")
    except Exception as e:
        logger.error("Eslatma yuborish xatosi: %s", e)


async def reminder_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    args = context.args
    # Har kuni takrorlanuvchi: /eslatma har kuni 19:45 dars
    if len(args) >= 3 and args[0].lower() == "har" and args[1].lower() == "kuni":
        token = args[2]
        text = " ".join(args[3:]) or "eslatma"
        if ":" not in token:
            await respond(update, context, "vaqt tushunilmadi. Misol: har kuni 19:45 dars")
            return
        try:
            hh, mm = map(int, token.split(":"))
            now = datetime.now()
            t = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if t <= now:
                t += timedelta(days=1)
        except Exception:
            await respond(update, context, "vaqt tushunilmadi. Misol: har kuni 19:45 dars")
            return
        with db_lock:
            conn.execute("INSERT INTO reminders(chat_id, text, due) VALUES(?,?,?)", (chat_id, text, t.timestamp()))
            conn.commit()
        context.job_queue.run_daily(
            reminder_job,
            time=t.time(),
            data={"chat_id": chat_id, "text": text},
            name=f"remd_{chat_id}_{token}",
        )
        await respond(update, context, f"Har kuni {token} eslatma qo'yildi: {text}")
        return

    if len(args) < 2:
        await respond(update, context, "/eslatma 30m suv ichish  yoki  /eslatma 10:30 uchrashuv  yoki  /eslatma har kuni 19:45 dars")
        return
    token = args[0]
    text = " ".join(args[1:])
    due = parse_due(token)
    if not due:
        await respond(update, context, "vaqt tushunilmadi. Misol: 30m, 2h, 10:30, yoki: har kuni 19:45")
        return
    with db_lock:
        conn.execute("INSERT INTO reminders(chat_id, text, due) VALUES(?,?,?)", (chat_id, text, due))
        conn.commit()
    delay = max(1.0, due - time.time())
    context.job_queue.run_once(reminder_job, delay, data={"chat_id": chat_id, "text": text}, name=f"rem_{chat_id}_{due}")
    when = datetime.fromtimestamp(due).strftime("%H:%M")
    await respond(update, context, f"Eslatma qo'yildi: {when} — {text}")


async def today_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    now = datetime.now()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    end = start + 86400
    with db_lock:
        rems = conn.execute("SELECT text, due FROM reminders WHERE chat_id=? AND due>=? AND due<? ORDER BY due", (chat_id, start, end)).fetchall()
        exp = conn.execute("SELECT amount, category FROM expenses WHERE chat_id=? AND ts>=? AND ts<?", (chat_id, start, end)).fetchall()
    lines = [f"Bugun: {now.strftime('%d.%m.%Y')}"]
    if rems:
        lines.append("Eslatmalar:")
        for r in rems:
            lines.append(f"  {datetime.fromtimestamp(r['due']).strftime('%H:%M')} — {r['text']}")
    if exp:
        total = sum(e["amount"] for e in exp)
        lines.append(f"Xarajat: {total:.2f} so'm ({len(exp)} ta)")
    if len(lines) == 1:
        lines.append("Bugun reja bo'sh.")
    import random
    lines.append("")
    lines.append(f"Iqtibos: {random.choice(PROVERBS)}")
    await respond(update, context, "\n".join(lines))


async def expense_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if not context.args:
        now = datetime.now()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        with db_lock:
            rows = conn.execute("SELECT amount, category FROM expenses WHERE chat_id=? AND ts>=? ORDER BY ts DESC", (chat_id, start)).fetchall()
        if not rows:
            await respond(update, context, "Bugun xarajat yo'q. /hisob 15000 ovqat")
            return
        total = sum(r["amount"] for r in rows)
        lines = [f"Bugungi xarajatlar ({len(rows)} ta):"]
        for r in rows[:10]:
            lines.append(f"  {r['amount']:.0f} — {r['category']}")
        lines.append(f"Jami: {total:.0f} so'm")
        await respond(update, context, "\n".join(lines))
        return
    try:
        amount = float(context.args[0])
    except ValueError:
        await respond(update, context, " /hisob 15000 ovqat")
        return
    category = " ".join(context.args[1:]) or "umumiy"
    with db_lock:
        conn.execute("INSERT INTO expenses(chat_id, amount, category, ts) VALUES(?,?,?,?)", (chat_id, amount, category, time.time()))
        conn.commit()
    await respond(update, context, f"Yozildi: {amount:.0f} so'm — {category}")


async def choice_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = " ".join(context.args) or "qaysi birini tanlash kerak"
    text = await ask_ai(update.effective_chat.id, f"Foydalanuvchi tanlay olmayapti: {q}. Qisqa, amaliy maslahat ber.")
    await respond(update, context, text)


async def delete_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    msg_id = last_bot_message.get(chat_id)
    if not msg_id:
        await respond(update, context, "o'chiradigan javob topilmadi")
        return
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=msg_id)
        last_bot_message.pop(chat_id, None)
    except Exception as e:
        logger.error("O'chirish xatosi: %s", e)
        await respond(update, context, "o'chirib bo'lmadi")


async def edit_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    msg_id = last_bot_message.get(chat_id)
    if not msg_id or not context.args:
        await respond(update, context, "/tahrir yangi matn")
        return
    try:
        await context.bot.edit_message_text(chat_id=chat_id, message_id=msg_id, text=" ".join(context.args))
    except Exception as e:
        logger.error("Tahrirlash xatosi: %s", e)
        await respond(update, context, "tahrirlab bo'lmadi")


# ---- Qo'shimcha buyruqlar ----
async def search_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = " ".join(context.args)
    if not q:
        await respond(update, context, "/qidir interstellar")
        return
    g = "https://www.google.com/search?q=" + quote_plus(q)
    y = "https://www.youtube.com/results?search_query=" + quote_plus(q)
    markup = InlineKeyboardMarkup([[InlineKeyboardButton("Google", url=g), InlineKeyboardButton("YouTube", url=y)]])
    await respond(update, context, f"{q} — qidiruv havolalari:", reply_markup=markup)


async def voice_text_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    t = " ".join(context.args)
    if not t:
        await respond(update, context, "/ovozlash salom bratishka")
        return
    audio = await text_to_speech(t)
    if audio:
        await update.message.reply_voice(BytesIO(audio))
    else:
        await respond(update, context, "ovozlashtirib bo'lmadi")


async def shorten_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    url = context.args[0] if context.args else ""
    if not url:
        await respond(update, context, "/qisqartir https://example.com")
        return
    try:
        async with httpx.AsyncClient(timeout=15.0) as c:
            r = await c.get("https://is.gd/create.php", params={"format": "simple", "url": url})
            if r.status_code == 200 and r.text.startswith("http"):
                await respond(update, context, f"Qisqa havola: {r.text}")
            else:
                await respond(update, context, "qisqartirib bo'lmadi")
    except Exception as e:
        logger.error("Qisqartirish xatosi: %s", e)
        await respond(update, context, "qisqartirib bo'lmadi")


async def health_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    city = " ".join(context.args)
    if not city:
        await respond(update, context, "/soglik Toshkent")
        return
    try:
        async with httpx.AsyncClient(timeout=20.0) as c:
            g = await c.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": city, "count": 1, "format": "json"})
            results = g.json().get("results")
            if not results:
                await respond(update, context, "shahar topilmadi")
                return
            loc = results[0]
            a = await c.get(
                "https://air-quality-api.open-meteo.com/v1/air-quality",
                params={"latitude": loc["latitude"], "longitude": loc["longitude"], "current": "us_aqi"},
            )
            aqi = a.json().get("current", {}).get("us_aqi")
            if aqi is None:
                await respond(update, context, "ma'lumot topilmadi")
                return
            if aqi <= 50:
                lvl = "toza, havo yaxshi"
            elif aqi <= 100:
                lvl = "o'rtacha"
            elif aqi <= 150:
                lvl = "sezgur odamlar uchun noqulay"
            elif aqi <= 200:
                lvl = "noqulay"
            else:
                lvl = "xavfli"
            await respond(update, context, f"{loc['name']}: AQI {aqi:.0f} — {lvl}")
    except Exception as e:
        logger.error("Havo sifati xatosi: %s", e)
        await respond(update, context, "ma'lumot topilmadi")


async def price_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    what = " ".join(context.args).lower()
    if not what:
        await respond(update, context, "/qimmat oltin  yoki  /qimmat bitcoin")
        return
    try:
        async with httpx.AsyncClient(timeout=20.0) as c:
            if "bitcoin" in what or "btc" in what or "kript" in what:
                r = await c.get("https://api.coingecko.com/api/v3/simple/price", params={"ids": "bitcoin", "vs_currencies": "usd,uzs"})
                usd = r.json()["bitcoin"]["usd"]
                uzs = r.json()["bitcoin"].get("uzs")
                await respond(update, context, f"Bitcoin: ${usd:,.0f}" + (f" ({uzs:,.0f} UZS)" if uzs else ""))
            elif "oltin" in what or "gold" in what or "xau" in what:
                r = await c.get("https://api.gold-api.com/price/XAU")
                price = r.json().get("price")
                await respond(update, context, f"Oltin (1 uns): ${price:,.2f}" if price else "ma'lumot topilmadi")
            else:
                await respond(update, context, await get_currency())
    except Exception as e:
        logger.error("Qimmat xatosi: %s", e)
        await respond(update, context, "ma'lumot topilmadi")


async def fetch_news(query: str, limit: int = 10) -> list:
    for hl, gl, ceid in (("uz", "UZ", "UZ:uz"), ("en", "US", "US:en"), ("ru", "RU", "RU:ru")):
        try:
            async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as c:
                r = await c.get(
                    "https://news.google.com/rss/search",
                    params={"q": query, "hl": hl, "gl": gl, "ceid": ceid},
                    headers={"User-Agent": "Mozilla/5.0"},
                )
                root = ET.fromstring(r.content)
                items = root.findall(".//item")[:limit]
            if items:
                return items
        except Exception as e:
            logger.error("Yanglik xatosi (%s): %s", hl, e)
    return []


async def yanglik_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = " ".join(context.args)
    query = q if q else "O'zbekiston dunyo so'nggi yangliklar"
    items = await fetch_news(query, 10)
    if not items:
        await respond(update, context, "yanglik topilmadi. Boshqa mavzu bilan urinib ko'r.")
        return
    lines = [f"{q or 'So\'nggi'} yangliklar:"]
    for it in items:
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        lines.append(f"• {title}\n  {link}")
    await respond(update, context, "\n\n".join(lines))


async def football_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = " ".join(context.args)
    if not q:
        await respond(update, context, "/futbol Barcelona  yoki  /futbol Premier League")
        return
    items = await fetch_news(f"{q} futbol natija yanglik", 10)
    if not items:
        await respond(update, context, "yanglik topilmadi. Boshqa nom bilan urinib ko'r.")
        return
    lines = [f"{q} — so'nggi yangliklar:"]
    for it in items:
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        lines.append(f"• {title}\n  {link}")
    await respond(update, context, "\n\n".join(lines))


async def plan_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    topic = " ".join(context.args) or "yangi biznes"
    text = await ask_ai(update.effective_chat.id, f"{topic} uchun batafsil biznes/loyiha rejasi yoz: bosqichlar, kerakli xarajat, mumkin bo'lgan foyda.")
    await respond(update, context, text)


async def expense_report_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    now = datetime.now()
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    with db_lock:
        rows = conn.execute("SELECT amount, category FROM expenses WHERE chat_id=? AND ts>=? ORDER BY ts", (chat_id, start)).fetchall()
    if not rows:
        await respond(update, context, "bu oy xarajat yo'q")
        return
    total = sum(r["amount"] for r in rows)
    by_cat: dict[str, float] = defaultdict(float)
    for r in rows:
        by_cat[r["category"]] += r["amount"]
    lines = [f"{now.strftime('%B %Y')} xarajat hisoboti:", f"Jami: {total:.0f} so'm", ""]
    for cat, amt in sorted(by_cat.items(), key=lambda x: -x[1]):
        bar = "#" * max(1, int(amt / total * 20))
        lines.append(f"{cat}: {amt:.0f} {bar}")
    await respond(update, context, "\n".join(lines))


async def client_add_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 2:
        await respond(update, context, "/mijoz Ism telefon yoki izoh")
        return
    name = context.args[0]
    info = " ".join(context.args[1:])
    with db_lock:
        conn.execute("INSERT INTO clients(chat_id, name, info, ts) VALUES(?,?,?,?)", (update.effective_chat.id, name, info, time.time()))
        conn.commit()
    await respond(update, context, f"Mijoz qo'shildi: {name} — {info}")


async def client_list_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with db_lock:
        rows = conn.execute("SELECT name, info FROM clients WHERE chat_id=? ORDER BY id DESC", (update.effective_chat.id,)).fetchall()
    if not rows:
        await respond(update, context, "mijozlar yo'q. /mijoz Ism telefon")
        return
    lines = [f"Mijozlar ({len(rows)} ta):"]
    for r in rows[:20]:
        lines.append(f"  {r['name']} — {r['info']}")
    await respond(update, context, "\n".join(lines))


async def story_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = await ask_ai(update.effective_chat.id, "Qisqa, qiziqarli hikoya yoki ertak yoz (o'zbekcha, 100-150 so'z).")
    await respond(update, context, text)


async def riddle_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = await ask_ai(update.effective_chat.id, "Bitta qiziqarli topishmoq ber va oxirida javobini ham 'Javob:' deb yoz.")
    await respond(update, context, text)


async def movie_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = await ask_ai(update.effective_chat.id, "5 ta tavsiya qilingan film ro'yxati: nomi + qisqa tavsif + janri.")
    await respond(update, context, text)


async def podcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    t = " ".join(context.args) or "Bratishka podkasti"
    script = await ask_ai(update.effective_chat.id, f"{t} haqida qisqa podkast matni yoz (40-60 so'z).")
    audio = await text_to_speech(script)
    if audio:
        await update.message.reply_voice(BytesIO(audio))
    else:
        await respond(update, context, script)


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with db_lock:
        users = conn.execute("SELECT COUNT(DISTINCT chat_id) AS c FROM history").fetchone()["c"]
        msgs = conn.execute("SELECT COUNT(*) AS c FROM history").fetchone()["c"]
        clients = conn.execute("SELECT COUNT(*) AS c FROM clients").fetchone()["c"]
    await respond(update, context, f"Statistika:\nFoydalanuvchilar: {users}\nXabarlar: {msgs}\nMijozlar: {clients}")


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if ADMIN_ID and update.effective_user.id != ADMIN_ID:
        await respond(update, context, "bu buyruq faqat admin uchun")
        return
    await stats_command(update, context)


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if not message.photo:
        return
    chat_id = update.effective_chat.id
    await message.reply_text("rasmni tahlil qilyapti...")
    try:
        file = await context.bot.get_file(message.photo[-1].file_id)
        buf = BytesIO()
        await file.download_to_memory(buf)
        image_part = types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg")
        resp = gemini_client.models.generate_content(
            model=MODEL_ID,
            contents=[types.Content(role="user", parts=[image_part, types.Part.from_text(text="Bu rasmni qisqacha tahlil qil (o'zbekcha).")])],
            config=types.GenerateContentConfig(system_instruction=build_system_instruction(chat_id)),
        )
        reply = resp.text or "rasmni tushunolmadim"
    except Exception as e:
        logger.error("Rasm tahlili xatosi: %s", e)
        reply = "rasmni tahlil qilib bo'lmadi"
    sent = await message.reply_text(reply, reply_markup=delete_button())
    last_bot_message[chat_id] = sent.message_id


# ---- O'lamshumul funksiyalar (20+) ----
async def http_json(url: str, params=None, headers=None, timeout: float = 20.0):
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as c:
        r = await c.get(url, params=params, headers=headers or {"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        return r.json()


async def translate_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 2:
        await respond(update, context, "/translate en salom  (tillar: en ru uz de fr es tr ar)")
        return
    lang = context.args[0].lower()
    text = " ".join(context.args[1:])
    if lang not in ("en", "ru", "uz", "de", "fr", "es", "tr", "ar"):
        await respond(update, context, "tillar: en ru uz de fr es tr ar")
        return
    try:
        data = await http_json("https://api.mymemory.translated.net/get", params={"q": text, "langpair": f"uz|{lang}"})
        await respond(update, context, data["responseData"]["translatedText"])
    except Exception as e:
        logger.error("Tarjima xatosi: %s", e)
        await respond(update, context, "tarjima qilib bo'lmadi")


async def wiki_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = " ".join(context.args)
    if not q:
        await respond(update, context, "/wiki O'zbekiston")
        return
    for base in ("https://uz.wikipedia.org", "https://en.wikipedia.org"):
        try:
            data = await http_json(f"{base}/api/rest_v1/page/summary/{quote(q)}")
            await respond(update, context, f"{data['title']}\n\n{data['extract']}")
            return
        except Exception:
            continue
    await respond(update, context, "topilmadi")


async def define_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    w = " ".join(context.args)
    if not w:
        await respond(update, context, "/define love")
        return
    try:
        data = await http_json(f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote(w)}")
        meaning = data[0]["meanings"][0]["definitions"][0]["definition"]
        await respond(update, context, f"{w}: {meaning}")
    except Exception:
        await respond(update, context, "topilmadi")


async def quran_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    ref = " ".join(context.args)
    if not ref:
        await respond(update, context, "/quran 1:1")
        return
    for edition in ("uzlatin", "en.sahih"):
        try:
            data = await http_json(f"https://api.alquran.cloud/v1/ayah/{ref}/{edition}")
            a = data["data"]
            await respond(update, context, f"{a['surah']['name']} ({ref})\n{a['text']}")
            return
        except Exception:
            continue
    await respond(update, context, "topilmadi")


async def hijri_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        data = await http_json("https://api.aladhan.com/v1/gToH", params={"date": datetime.now().strftime("%d-%m-%Y")})
        h = data["data"]["hijri"]
        await respond(update, context, f"Hijriy sana: {h['day']} {h['month']['en']} {h['year']}")
    except Exception as e:
        logger.error("Hijri xatosi: %s", e)
        await respond(update, context, "topilmadi")


async def crypto_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    coin = " ".join(context.args).lower()
    mapping = {"btc": "bitcoin", "eth": "ethereum", "doge": "dogecoin", "sol": "solana", "usdt": "tether", "bnb": "binancecoin", "ton": "the-open-network"}
    cid = mapping.get(coin, coin)
    if not cid:
        await respond(update, context, "/crypto bitcoin")
        return
    try:
        data = await http_json("https://api.coingecko.com/api/v3/simple/price", params={"ids": cid, "vs_currencies": "usd,uzs"})
        d = data[cid]
        txt = f"{cid}: ${d['usd']:,.2f}"
        if "uzs" in d:
            txt += f" ({d['uzs']:,.0f} UZS)"
        await respond(update, context, txt)
    except Exception:
        await respond(update, context, "topilmadi")


async def convert_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 3:
        await respond(update, context, "/convert 100 USD UZS")
        return
    try:
        amount = float(context.args[0])
    except ValueError:
        await respond(update, context, "/convert 100 USD UZS")
        return
    frm = context.args[1].upper()
    to = context.args[2].upper()
    try:
        data = await http_json(f"https://open.er-api.com/v6/latest/{frm}")
        rates = data["rates"]
        if to not in rates:
            await respond(update, context, "valyuta topilmadi")
            return
        await respond(update, context, f"{amount} {frm} = {amount * rates[to]:,.2f} {to}")
    except Exception:
        await respond(update, context, "topilmadi")


async def quote_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        data = await http_json("https://zenquotes.io/api/random")
        await respond(update, context, f'"{data[0]["q"]}"\n— {data[0]["a"]}')
    except Exception:
        await respond(update, context, "topilmadi")


async def fact_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        data = await http_json("https://uselessfacts.jsph.pl/api/v2/facts/random?language=en")
        await respond(update, context, data["text"])
    except Exception:
        await respond(update, context, "topilmadi")


async def joke_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as c:
            r = await c.get("https://icanhazdadjoke.com/", headers={"Accept": "text/plain", "User-Agent": "Mozilla/5.0"})
            await respond(update, context, r.text)
    except Exception:
        await respond(update, context, "topilmadi")


async def advice_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        data = await http_json("https://api.adviceslip.com/advice")
        await respond(update, context, data["slip"]["advice"])
    except Exception:
        await respond(update, context, "topilmadi")


async def trivia_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        data = await http_json("https://opentdb.com/api.php", params={"amount": 1})
        q = data["results"][0]
        question = html.unescape(q["question"])
        answer = html.unescape(q["correct_answer"])
        await respond(update, context, f"{question}\n\nJavob: {answer}")
    except Exception:
        await respond(update, context, "topilmadi")


async def qr_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = " ".join(context.args)
    if not text:
        await respond(update, context, "/qr https://example.com")
        return
    url = "https://api.qrserver.com/v1/create-qr-code/?size=300x300&data=" + quote(text)
    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as c:
            r = await c.get(url, headers={"User-Agent": "Mozilla/5.0"})
            await update.message.reply_photo(BytesIO(r.content))
    except Exception:
        await respond(update, context, "QR yaratib bo'lmadi")


async def world_time_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    tz = " ".join(context.args) or "Asia/Tashkent"
    try:
        data = await http_json("https://timeapi.io/api/Time/current/zone", params={"timeZone": tz})
        await respond(update, context, f"{tz}: {data['dateTime']}")
    except Exception:
        await respond(update, context, "topilmadi (IANA mintaqa yozing: Asia/Tashkent)")


async def sun_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    city = " ".join(context.args)
    if not city:
        await respond(update, context, "/sun Toshkent")
        return
    try:
        g = await http_json("https://geocoding-api.open-meteo.com/v1/search", params={"name": city, "count": 1, "format": "json"})
        loc = g["results"][0]
        data = await http_json("https://api.sunrise-sunset.org/json", params={"lat": loc["latitude"], "lng": loc["longitude"], "formatted": 0})
        res = data["results"]
        sr = datetime.fromtimestamp(res["sunrise"]).strftime("%H:%M")
        ss = datetime.fromtimestamp(res["sunset"]).strftime("%H:%M")
        await respond(update, context, f"{loc['name']}: quyosh chiqishi {sr}, botishi {ss}")
    except Exception:
        await respond(update, context, "topilmadi")


async def password_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    n = 16
    if context.args and context.args[0].isdigit():
        n = max(6, min(64, int(context.args[0])))
    chars = string.ascii_letters + string.digits + "!@#$%^&*"
    pwd = "".join(secrets.choice(chars) for _ in range(n))
    await respond(update, context, f"Parol: {pwd}")


async def hash_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = " ".join(context.args)
    if not text:
        await respond(update, context, "/hash salom")
        return
    sha = hashlib.sha256(text.encode()).hexdigest()
    md5 = hashlib.md5(text.encode()).hexdigest()
    await respond(update, context, f"SHA256: {sha}\nMD5: {md5}")


async def base64_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = " ".join(context.args)
    if not text:
        await respond(update, context, "/base64 salom")
        return
    await respond(update, context, base64.b64encode(text.encode()).decode())


def safe_eval(expr: str):
    node = ast.parse(expr, mode="eval")
    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.Pow, ast.FloorDiv, ast.USub, ast.UAdd)
    for n in ast.walk(node):
        if not isinstance(n, allowed):
            raise ValueError("ruxsat yo'q")
    return eval(compile(node, "<calc>", "eval"), {"__builtins__": {}}, {})


async def calc_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    expr = " ".join(context.args)
    if not expr:
        await respond(update, context, "/calc 2+2*10")
        return
    try:
        await respond(update, context, f"{expr} = {safe_eval(expr)}")
    except Exception:
        await respond(update, context, "xato ifoda")


async def dice_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await respond(update, context, f"Zar: {random.randint(1, 6)}")


async def coin_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await respond(update, context, random.choice(["Tanga", "Gerb"]))


async def eightball_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    answers = ["Ha, albatta", "Yo'q", "Ehtimol", "Juda ehtimol bor", "Shubhasiz", "Buni bilish qiyin", "Hozir emas", "Kutish kerak"]
    await respond(update, context, random.choice(answers))


async def choose_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    raw = " ".join(context.args)
    options = [o.strip() for o in raw.split("|") if o.strip()]
    if len(options) < 2:
        await respond(update, context, "/choose choy|qahva|sut")
        return
    await respond(update, context, f"Tanlov: {random.choice(options)}")


async def age_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await respond(update, context, "/age 2000-01-01")
        return
    try:
        birth = datetime.strptime(context.args[0], "%Y-%m-%d")
        now = datetime.now()
        years = now.year - birth.year - ((now.month, now.day) < (birth.month, birth.day))
        days = (now - birth).days
        await respond(update, context, f"Yoshingiz: {years} yosh ({days} kun)")
    except Exception:
        await respond(update, context, "sana formati: YYYY-MM-DD")


async def countdown_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await respond(update, context, "/countdown 2027-01-01")
        return
    try:
        target = datetime.strptime(context.args[0], "%Y-%m-%d")
        days = (target - datetime.now()).days
        await respond(update, context, f"{context.args[0]} gacha: {days} kun")
    except Exception:
        await respond(update, context, "sana formati: YYYY-MM-DD")


async def todo_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if not context.args:
        with db_lock:
            rows = conn.execute("SELECT id, task, done FROM todos WHERE chat_id=? ORDER BY id DESC LIMIT 20", (chat_id,)).fetchall()
        if not rows:
            await respond(update, context, "vazifalar yo'q. /todo vazifa yozing")
            return
        lines = ["Vazifalar:"]
        for r in rows:
            mark = "v" if r["done"] else " "
            lines.append(f"{r['id']}. [{mark}] {r['task']}")
        await respond(update, context, "\n".join(lines))
        return
    if context.args[0] == "done" and len(context.args) >= 2:
        try:
            tid = int(context.args[1])
        except ValueError:
            await respond(update, context, "/todo done 1")
            return
        with db_lock:
            conn.execute("UPDATE todos SET done=1 WHERE id=? AND chat_id=?", (tid, chat_id))
            conn.commit()
        await respond(update, context, f"{tid} bajarildi deb belgilandi")
        return
    task = " ".join(context.args)
    with db_lock:
        conn.execute("INSERT INTO todos(chat_id, task, done, ts) VALUES(?,?,0,?)", (chat_id, task, time.time()))
        conn.commit()
    await respond(update, context, f"Qo'shildi: {task}")


async def note_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if not context.args:
        with db_lock:
            rows = conn.execute("SELECT id, text FROM notes WHERE chat_id=? ORDER BY id DESC LIMIT 20", (chat_id,)).fetchall()
        if not rows:
            await respond(update, context, "eslatmalar yo'q. /note matn")
            return
        lines = ["Eslatmalar:"]
        for r in rows:
            lines.append(f"{r['id']}. {r['text']}")
        await respond(update, context, "\n".join(lines))
        return
    text = " ".join(context.args)
    with db_lock:
        conn.execute("INSERT INTO notes(chat_id, text, ts) VALUES(?,?,?)", (chat_id, text, time.time()))
        conn.commit()
    await respond(update, context, "Eslatma saqlandi")


async def poem_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    topic = " ".join(context.args) or "hayot"
    text = await ask_ai(update.effective_chat.id, f"{topic} haqida qisqa she'r yoz (o'zbekcha, 4-8 qator).")
    await respond(update, context, text)


async def summary_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    url = context.args[0] if context.args else ""
    if not url:
        await respond(update, context, "/summary https://example.com")
        return
    try:
        async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as c:
            r = await c.get(url, headers={"User-Agent": "Mozilla/5.0"})
            text = re.sub(r"<[^>]+>", " ", r.text)
            text = re.sub(r"\s+", " ", text)[:4000]
        summary = await ask_ai(update.effective_chat.id, f"Quyidagi matnni qisqacha xulosa qil (o'zbekcha):\n{text}")
        await respond(update, context, summary)
    except Exception:
        await respond(update, context, "havolani o'qib bo'lmadi")


# ---- Asosiy xabar ----
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if not message or not message.text:
        return
    if update.business_message and message.from_user and message.from_user.is_bot:
        return
    chat_type = update.effective_chat.type
    bot_username = context.bot.username
    if is_group(chat_type):
        is_mentioned = f"@{bot_username}" in message.text if bot_username else False
        is_reply_to_bot = (
            message.reply_to_message is not None
            and message.reply_to_message.from_user is not None
            and message.reply_to_message.from_user.id == context.bot.id
        )
        if not (is_mentioned or is_reply_to_bot):
            return
    user_id = update.effective_user.id
    if is_rate_limited(user_id):
        await send_reply(update, context, "sekinroq, bratishka ham dam olsin")
        return
    chat_id = update.effective_chat.id
    user_text = message.text
    if bot_username:
        user_text = user_text.replace(f"@{bot_username}", "").strip()

    # Havola bo'lsa — tahlil qil
    urls = URL_RE.findall(user_text)
    if urls and not user_text.startswith("/"):
        # Faqat birinchi havolani tahlil qilamiz
        await analyze_url(update, context, urls[0])
        return

    add_history(chat_id, "user", user_text)
    try:
        config_kwargs = {"system_instruction": build_system_instruction(chat_id)}
        if chat_id in google_enabled_chats:
            config_kwargs["tools"] = [types.Tool(google_search=types.GoogleSearch())]
        response = gemini_client.models.generate_content(
            model=MODEL_ID,
            contents=list(get_history(chat_id)),
            config=types.GenerateContentConfig(**config_kwargs),
        )
        reply_text = response.text
        if not reply_text:
            reply_text = await call_fallback_ai(chat_id)
        if not reply_text:
            reply_text = "Nima deyishni ham bilmay qoldim..."
        add_history(chat_id, "model", reply_text)
        lower_text = user_text.lower()
        wants_voice = chat_id in voice_enabled_chats or "ovoz bilan" in lower_text or "ovozli" in lower_text
        sent = await send_reply(update, context, reply_text, as_voice=wants_voice)
        if sent and not wants_voice:
            last_bot_message[chat_id] = sent.message_id
    except Exception as e:
        logger.error("Gemini API xatosi: %s", e)
        reply_text = await call_fallback_ai(chat_id)
        if reply_text:
            add_history(chat_id, "model", reply_text)
            lower_text = user_text.lower()
            wants_voice = chat_id in voice_enabled_chats or "ovoz bilan" in lower_text or "ovozli" in lower_text
            sent = await send_reply(update, context, reply_text, as_voice=wants_voice)
            if sent and not wants_voice:
                last_bot_message[chat_id] = sent.message_id
        else:
            await send_reply(update, context, "hozir charchadim, birozdan keyin yozing")


async def game_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if WEBAPP_URL:
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("O'yinlar Dunyosi", web_app=WebAppInfo(url=WEBAPP_URL))]])
        await update.message.reply_text("O'yinlar Dunyosi! Tannab o'ynang:", reply_markup=kb)
    else:
        await games.game_menu(update, context)


async def post_init(app: Application) -> None:
    try:
        await app.bot.set_my_commands(
            [
            BotCommand("start", "Bosh menyu"),
            BotCommand("google", "Web qidiruvni yoqish"),
            BotCommand("nogoogle", "Web qidiruvni o'chirish"),
            BotCommand("ovoz", "Ovozli javob"),
            BotCommand("til", "Tilni tanlash (uz/ru/en)"),
            BotCommand("havo", "Ob-havo"),
            BotCommand("valyuta", "Valyuta kursi"),
            BotCommand("namoz", "Namoz vaqtlari"),
            BotCommand("duo", "Duo"),
            BotCommand("post", "Post matni"),
            BotCommand("rastm", "Rasm yaratish"),
            BotCommand("video_idea", "Video syujet"),
            BotCommand("caption", "Rasm izohi"),
            BotCommand("sorov", "So'rovnoma"),
            BotCommand("tabrik", "Tabrik yozish"),
            BotCommand("eslatma", "Eslatma qo'yish"),
            BotCommand("bugun", "Bugungi reja"),
            BotCommand("hisob", "Xarajatlar"),
            BotCommand("tanlov", "Maslahat"),
            BotCommand("ochir", "Oxirgi javobni o'chirish"),
            BotCommand("tozala", "Xotirani tozalash"),
            BotCommand("qidir", "Google + YouTube qidiruv"),
            BotCommand("ovozlash", "Matnni ovozga aylantirish"),
            BotCommand("qisqartir", "Havolani qisqartirish"),
            BotCommand("soglik", "Havo sifati (AQI)"),
            BotCommand("qimmat", "Oltin/kurs/bitcoin"),
            BotCommand("futbol", "Futbol natijalari"),
            BotCommand("yanglik", "So'nggi yangliklar (10 ta)"),
            BotCommand("reja", "Biznes/loyiha rejasi"),
            BotCommand("xarajat_hisobot", "Oylik xarajat hisoboti"),
            BotCommand("mijoz", "Mijoz qo'shish"),
            BotCommand("mijozlar", "Mijozlar ro'yxati"),
            BotCommand("hikoya", "Hikoya/ertak"),
            BotCommand("topishmoq", "Topishmoq"),
            BotCommand("kinopoisk", "Film tavsiyasi"),
            BotCommand("podkast", "Podkast ovozlashtirish"),
            BotCommand("stat", "Statistika"),
            BotCommand("admin", "Admin panel"),
            BotCommand("translate", "Tarjima"),
            BotCommand("wiki", "Vikipediya"),
            BotCommand("define", "So'z ma'nosi"),
            BotCommand("quran", "Quran oyati"),
            BotCommand("hijri", "Hijriy sana"),
            BotCommand("crypto", "Kripto kurs"),
            BotCommand("convert", "Valyuta aylantirish"),
            BotCommand("quote", "Iqtibos"),
            BotCommand("fact", "Qiziqarli fakt"),
            BotCommand("joke", "Hazil"),
            BotCommand("advice", "Maslahat"),
            BotCommand("trivia", "Viktorina"),
            BotCommand("qr", "QR kod"),
            BotCommand("time", "Jahon vaqti"),
            BotCommand("sun", "Quyosh chiqishi"),
            BotCommand("password", "Parol yaratish"),
            BotCommand("hash", "Hash"),
            BotCommand("base64", "Base64"),
            BotCommand("calc", "Kalkulyator"),
            BotCommand("dice", "Zar"),
            BotCommand("coin", "Tanga"),
            BotCommand("eightball", "8 shar"),
            BotCommand("choose", "Tanlov"),
            BotCommand("age", "Yosh"),
            BotCommand("countdown", "Qolgan kunlar"),
            BotCommand("todo", "Vazifalar"),
            BotCommand("note", "Eslatma"),
            BotCommand("poem", "She'r"),
            BotCommand("summary", "Xulosa"),
            BotCommand("tahlil", "Havolani tahlil qilish"),
            BotCommand("game", "O'yinlar (22 ta)"),
            ]
        )
        await app.bot.set_chat_menu_button(menu_button=MenuButtonCommands())
        if WEBAPP_URL:
            try:
                await app.bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="O'yinlar", web_app=WebAppInfo(url=WEBAPP_URL)))
            except Exception as e:
                logger.error("Menyu tugmasi xatosi: %s", e)
    except Exception as e:
        logger.error("Menyu sozlash xatosi: %s", e)


URL_RE = re.compile(r'https?://[^\s]+')


async def fetch_url_content(url: str) -> str | None:
    """Havola mazmunini o'qiydi (matn qismidan)."""
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as c:
            r = await c.get(url, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code != 200:
                return None
            # HTML dan matnni ajratib olish
            text = re.sub(r'<script[^>]*>.*?</script>', '', r.text, flags=re.DOTALL)
            text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL)
            text = re.sub(r'<[^>]+>', ' ', text)
            text = re.sub(r'\s+', ' ', text)
            return text[:8000]  # Chegaralash
    except Exception as e:
        logger.error("URL o'qish xatosi (%s): %s", url, e)
        return None


async def analyze_url(update: Update, context: ContextTypes.DEFAULT_TYPE, url: str) -> None:
    """Havolani tahlil qiladi va javob beradi."""
    await update.message.reply_text("Havolani o'qiyapman...")
    content = await fetch_url_content(url)
    if not content:
        await respond(update, context, "Havolani o'qib bo'lmadi yoki mazmun topilmadi.")
        return
    chat_id = update.effective_chat.id
    prompt = (
        f"Quyidagi havola mazmunini qisqacha xulosa qil va shaxsiy fikr/fikr-mulohaza bildir (o'zbekcha).\n"
        f"Havola: {url}\n\n"
        f"Mazmun:\n{content}"
    )
    try:
        resp = gemini_client.models.generate_content(
            model=MODEL_ID,
            contents=[types.Content(role="user", parts=[types.Part.from_text(text=prompt)])],
            config=types.GenerateContentConfig(system_instruction=build_system_instruction(chat_id)),
        )
        reply = resp.text or "Tahlil qilib bo'lmadi."
    except Exception as e:
        logger.error("Gemini tahlil xatosi: %s", e)
        reply = await ask_ai(chat_id, prompt) or "Tahlil qilib bo'lmadi."
    await respond(update, context, reply)


async def url_analyze_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`/tahlil <havola>` — havolani tahlil qilish."""
    url = context.args[0] if context.args else ""
    if not url:
        # Reply qilingan xabardan havolani olish
        reply_msg = update.effective_message.reply_to_message
        if reply_msg and reply_msg.text:
            urls = URL_RE.findall(reply_msg.text)
            if urls:
                url = urls[0]
    if not url:
        await respond(update, context, "/tahlil https://example.com")
        return
    if not url.startswith("http"):
        url = "https://" + url
    await analyze_url(update, context, url)


def start_webapp_server() -> None:
    """webapp papkasini PORT orqali statik server qilib beradi (Mini App uchun)."""
    try:
        port = int(os.getenv("PORT", "8080"))
        webapp_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "webapp")
        handler = functools.partial(SimpleHTTPRequestHandler, directory=webapp_dir)
        server = ThreadingHTTPServer(("0.0.0.0", port), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        logger.info("Mini App server %s portda ishga tushdi", port)
    except Exception as e:
        logger.error("Mini App server xatosi: %s", e)


def main() -> None:
    start_webapp_server()
    # Railway public domeni bo'lsa, Mini App havolasini avtomatik hisoblaymiz
    global WEBAPP_URL
    if not WEBAPP_URL:
        domain = os.getenv("RAILWAY_PUBLIC_DOMAIN", "")
        if domain:
            WEBAPP_URL = f"https://{domain}/"
    app = Application.builder().token(TELEGRAM_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("tozala", clear_command))
    app.add_handler(CommandHandler("ovoz", voice_command))
    app.add_handler(CommandHandler("google", google_command))
    app.add_handler(CommandHandler("nogoogle", nogoogle_command))
    app.add_handler(CommandHandler("til", lang_command))
    app.add_handler(CommandHandler("havo", weather_command))
    app.add_handler(CommandHandler("valyuta", currency_command))
    app.add_handler(CommandHandler("namoz", prayer_command))
    app.add_handler(CommandHandler("duo", duo_command))
    app.add_handler(CommandHandler("post", post_command))
    app.add_handler(CommandHandler("rastm", image_command))
    app.add_handler(CommandHandler("video_idea", video_idea_command))
    app.add_handler(CommandHandler("caption", caption_command))
    app.add_handler(CommandHandler("sorov", poll_command))
    app.add_handler(CommandHandler("tabrik", tabrik_command))
    app.add_handler(CommandHandler("eslatma", reminder_command))
    app.add_handler(CommandHandler("bugun", today_command))
    app.add_handler(CommandHandler("hisob", expense_command))
    app.add_handler(CommandHandler("tanlov", choice_command))
    app.add_handler(CommandHandler("ochir", delete_command))
    app.add_handler(CommandHandler("tahrir", edit_command))
    app.add_handler(CommandHandler("qidir", search_command))
    app.add_handler(CommandHandler("ovozlash", voice_text_command))
    app.add_handler(CommandHandler("qisqartir", shorten_command))
    app.add_handler(CommandHandler("soglik", health_command))
    app.add_handler(CommandHandler("qimmat", price_command))
    app.add_handler(CommandHandler("futbol", football_command))
    app.add_handler(CommandHandler("yanglik", yanglik_command))
    app.add_handler(CommandHandler("reja", plan_command))
    app.add_handler(CommandHandler("xarajat_hisobot", expense_report_command))
    app.add_handler(CommandHandler("mijoz", client_add_command))
    app.add_handler(CommandHandler("mijozlar", client_list_command))
    app.add_handler(CommandHandler("hikoya", story_command))
    app.add_handler(CommandHandler("topishmoq", riddle_command))
    app.add_handler(CommandHandler("kinopoisk", movie_command))
    app.add_handler(CommandHandler("podkast", podcast_command))
    app.add_handler(CommandHandler("stat", stats_command))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("translate", translate_command))
    app.add_handler(CommandHandler("wiki", wiki_command))
    app.add_handler(CommandHandler("define", define_command))
    app.add_handler(CommandHandler("quran", quran_command))
    app.add_handler(CommandHandler("hijri", hijri_command))
    app.add_handler(CommandHandler("crypto", crypto_command))
    app.add_handler(CommandHandler("convert", convert_command))
    app.add_handler(CommandHandler("quote", quote_command))
    app.add_handler(CommandHandler("fact", fact_command))
    app.add_handler(CommandHandler("joke", joke_command))
    app.add_handler(CommandHandler("advice", advice_command))
    app.add_handler(CommandHandler("trivia", trivia_command))
    app.add_handler(CommandHandler("qr", qr_command))
    app.add_handler(CommandHandler("time", world_time_command))
    app.add_handler(CommandHandler("sun", sun_command))
    app.add_handler(CommandHandler("password", password_command))
    app.add_handler(CommandHandler("hash", hash_command))
    app.add_handler(CommandHandler("base64", base64_command))
    app.add_handler(CommandHandler("calc", calc_command))
    app.add_handler(CommandHandler("dice", dice_command))
    app.add_handler(CommandHandler("coin", coin_command))
    app.add_handler(CommandHandler("8ball", eightball_command))
    app.add_handler(CommandHandler("eightball", eightball_command))
    app.add_handler(CommandHandler("choose", choose_command))
    app.add_handler(CommandHandler("age", age_command))
    app.add_handler(CommandHandler("countdown", countdown_command))
    app.add_handler(CommandHandler("todo", todo_command))
    app.add_handler(CommandHandler("note", note_command))
    app.add_handler(CommandHandler("notes", note_command))
    app.add_handler(CommandHandler("poem", poem_command))
    app.add_handler(CommandHandler("summary", summary_command))
    app.add_handler(CommandHandler("tahlil", url_analyze_command))
    app.add_handler(CommandHandler("game", game_command))
    app.add_handler(CommandHandler("games", game_command))
    app.add_handler(CallbackQueryHandler(games.handle_callback, pattern=r"^g:"))
    app.add_handler(CallbackQueryHandler(menu_callback, pattern=r"^(menu:|del)"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.UpdateType.BUSINESS_MESSAGE & filters.TEXT & ~filters.COMMAND, handle_message))
    logger.info("Bratishka bot ishga tushdi...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()