import os
import time
import logging
from io import BytesIO
from collections import defaultdict, deque
import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import types
from telegram import Update
from telegram.constants import ChatType
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# Loglarni sozlash (xatolarni ko'rib turish uchun)
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# .env faylidan maxfiy kalitlarni yuklaymiz
load_dotenv()
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb")

# Zaxira AI xizmatlari (Gemini limiti tugasa avtomatik o'tiladi)
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

if not TELEGRAM_TOKEN or not GEMINI_API_KEY:
    raise ValueError(
        "XATO: .env faylida TELEGRAM_BOT_TOKEN yoki GEMINI_API_KEY topilmadi!"
    )

# persona.txt faylidan bot xarakterini o'qiymiz
with open("persona.txt", "r", encoding="utf-8") as f:
    PERSONA = f.read().strip()

# Gemini API mijozini yaratamiz (system_instruction uchun v1beta kerak)
gemini_client = genai.Client(
    api_key=GEMINI_API_KEY,
    http_options={"api_version": "v1beta"},
)
MODEL_ID = "gemini-2.5-flash"

# Zaxira AI providerlari (kalit mavjud bo'lsagina ishlaydi).
# Har biri OpenAI bilan mos /chat/completions API'ga ega.
FALLBACK_PROVIDERS = [
    {
        "name": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "api_key": GROQ_API_KEY,
        "model": "llama-3.3-70b-versatile",
    },
    {
        "name": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "api_key": OPENAI_API_KEY,
        "model": "gpt-4o-mini",
    },
    {
        "name": "OpenRouter",
        "base_url": "https://api.openrouter.ai/api/v1",
        "api_key": OPENROUTER_API_KEY,
        "model": "google/gemini-2.0-flash-001",
    },
]

# Har bir chat uchun oxirgi 10 ta xabarni saqlaydigan xotira
chat_histories: dict[int, deque] = defaultdict(lambda: deque(maxlen=10))

# Har bir foydalanuvchi uchun daqiqasiga 5 ta xabar limiti
user_timestamps: dict[int, deque] = defaultdict(lambda: deque(maxlen=5))

# Ovozli javob yoqilgan chatlar ro'yxati
voice_enabled_chats: set[int] = set()

# Google qidiruv (web) yoqilgan chatlar ro'yxati
google_enabled_chats: set[int] = set()


def is_rate_limited(user_id: int) -> bool:
    """Foydalanuvchi 1 daqiqada 5 tadan ko'p xabar yozganini tekshiradi."""
    now = time.time()
    timestamps = user_timestamps[user_id]
    # 60 soniyadan eski vaqtlarni o'chiramiz
    while timestamps and now - timestamps[0] > 60:
        timestamps.popleft()
    if len(timestamps) >= 5:
        return True
    timestamps.append(now)
    return False


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/start buyrug'iga javob."""
    await update.message.reply_text(
        "Salom! Men Bratishkaman — sening AI yordamching. "
        "Savoling bo'lsa yozaver, qo'ldan kelgancha yordam beraman!\n\n"
        "Suhbat tarixini tozalash uchun /tozala buyruqini yubor.\n"
        "Ovozli javob uchun /ovoz.\n"
        "Internetdan (Google/YouTube) qidirish uchun /google, o'chirish uchun /nogoogle."
    )


async def clear_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/tozala buyrug'i: shu chat xotirasini tozalaydi."""
    chat_id = update.effective_chat.id
    chat_histories[chat_id].clear()
    await update.message.reply_text("Bo'ldi, bu chatdagi eski gaplarni unutdim! Yangidan boshlaymiz.")


async def voice_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/ovoz buyrug'i: ovozli javob rejimini yoqadi yoki o'chiradi."""
    chat_id = update.effective_chat.id
    if chat_id in voice_enabled_chats:
        voice_enabled_chats.remove(chat_id)
        await update.message.reply_text("Ovozli rejim o'chirildi. Endi matn bilan javob beraman.")
    else:
        voice_enabled_chats.add(chat_id)
        await update.message.reply_text("Ovozli rejim yoqildi! Endi ovozli xabar bilan javob beraman.")


async def google_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/google buyrug'i: web qidiruv (Google Search) rejimini yoqadi."""
    chat_id = update.effective_chat.id
    google_enabled_chats.add(chat_id)
    await update.message.reply_text("Web qidiruv yoqildi! Endi internetdan ham qidirib javob beraman.")


async def nogoogle_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/nogoogle buyrug'i: web qidiruv rejimini o'chiradi."""
    chat_id = update.effective_chat.id
    google_enabled_chats.discard(chat_id)
    await update.message.reply_text("Web qidiruv o'chirildi.")


async def call_fallback_ai(chat_id: int) -> str | None:
    """Gemini ishlamasa, zaxira AI providerlarini ketma-ket sinaydi."""
    # Gemini xotirasini OpenAI formatiga o'giramiz
    messages = [{"role": "system", "content": PERSONA}]
    for item in chat_histories[chat_id]:
        role = "assistant" if item.role == "model" else "user"
        text = "".join(part.text or "" for part in (item.parts or []))
        messages.append({"role": role, "content": text})

    for provider in FALLBACK_PROVIDERS:
        if not provider["api_key"]:
            continue
        url = provider["base_url"].rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {provider['api_key']}",
            "Content-Type": "application/json",
        }
        payload = {"model": provider["model"], "messages": messages}
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
                if resp.status_code == 200:
                    data = resp.json()
                    content = data["choices"][0]["message"]["content"]
                    if content:
                        logger.info("Zaxira AI (%s) ishladi", provider["name"])
                        return content
                logger.error(
                    "%s xatosi (%s): %s",
                    provider["name"],
                    resp.status_code,
                    resp.text[:300],
                )
        except Exception as e:
            logger.error("%s ulanish xatosi: %s", provider["name"], e)
    return None


async def text_to_speech(text: str) -> bytes | None:
    """ElevenLabs orqali matnni ovozga (mp3) aylantiradi."""
    if not ELEVENLABS_API_KEY:
        return None
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
        "Content-Type": "application/json",
    }
    payload = {
        "text": text,
        "model_id": "eleven_multilingual_v2",
    }
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code == 200:
                return resp.content
            logger.error("ElevenLabs xatosi (%s): %s", resp.status_code, resp.text)
    except Exception as e:
        logger.error("ElevenLabs ulanish xatosi: %s", e)
    return None


async def send_reply(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    as_voice: bool = False,
) -> None:
    """Oddiy va Business chatlarga matn yoki ovozli javob yuboradi."""
    message = update.effective_message
    if as_voice:
        audio_bytes = await text_to_speech(text)
        if audio_bytes:
            voice_file = BytesIO(audio_bytes)
            voice_file.name = "bratishka.mp3"
            if update.business_message and message.business_connection_id:
                await context.bot.send_voice(
                    chat_id=update.effective_chat.id,
                    voice=voice_file,
                    business_connection_id=message.business_connection_id,
                )
            else:
                await message.reply_voice(voice=voice_file)
            return

    if update.business_message and message.business_connection_id:
        await context.bot.send_message(
            chat_id=update.effective_chat.id,
            text=text,
            business_connection_id=message.business_connection_id,
        )
    else:
        await message.reply_text(text)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Oddiy matnli xabarlarni (va Business xabarlarni) qayta ishlaydi."""
    message = update.effective_message
    if not message or not message.text:
        return

    logger.info(
        "Xabar keldi (business=%s): %s",
        bool(update.business_message),
        message.text,
    )

    # O'zimiz yuborgan business xabarlarga bot qayta javob bermasligi uchun
    if update.business_message and message.from_user and message.from_user.is_bot:
        return

    chat_type = update.effective_chat.type
    bot_username = context.bot.username

    # Guruhda faqat @mention yoki reply bo'lganda javob beramiz
    if chat_type in (ChatType.GROUP, ChatType.SUPERGROUP):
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

    # Foydalanuvchi xabarini xotiraga qo'shamiz
    chat_histories[chat_id].append(
        types.Content(role="user", parts=[types.Part.from_text(text=user_text)])
    )

    try:
        config_kwargs = {"system_instruction": PERSONA}
        if chat_id in google_enabled_chats:
            config_kwargs["tools"] = [types.Tool(google_search=types.GoogleSearch())]

        response = gemini_client.models.generate_content(
            model=MODEL_ID,
            contents=list(chat_histories[chat_id]),
            config=types.GenerateContentConfig(**config_kwargs),
        )
        reply_text = response.text
        if not reply_text:
            # Gemini limiti/javobi bo'sh bo'lsa — zaxira AI'ga o'tamiz
            reply_text = await call_fallback_ai(chat_id)
        if not reply_text:
            reply_text = "Nima deyishni ham bilmay qoldim..."
        # Bot javobini ham xotiraga saqlaymiz
        chat_histories[chat_id].append(
            types.Content(role="model", parts=[types.Part.from_text(text=reply_text)])
        )
        lower_text = user_text.lower()
        wants_voice = (
            chat_id in voice_enabled_chats
            or "ovoz bilan" in lower_text
            or "ovozli" in lower_text
        )
        await send_reply(update, context, reply_text, as_voice=wants_voice)
    except Exception as e:
        logger.error("Gemini API xatosi: %s", e)
        # Gemini butunlay ishlamasa ham zaxira AI'ni sinab ko'ramiz
        reply_text = await call_fallback_ai(chat_id)
        if reply_text:
            chat_histories[chat_id].append(
                types.Content(role="model", parts=[types.Part.from_text(text=reply_text)])
            )
            lower_text = user_text.lower()
            wants_voice = (
                chat_id in voice_enabled_chats
                or "ovoz bilan" in lower_text
                or "ovozli" in lower_text
            )
            await send_reply(update, context, reply_text, as_voice=wants_voice)
        else:
            await send_reply(update, context, "hozir charchadim, birozdan keyin yozing")


def main() -> None:
    """Botni ishga tushirish."""
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("tozala", clear_command))
    app.add_handler(CommandHandler("ovoz", voice_command))
    app.add_handler(CommandHandler("google", google_command))
    app.add_handler(CommandHandler("nogoogle", nogoogle_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(
        MessageHandler(
            filters.UpdateType.BUSINESS_MESSAGE & filters.TEXT & ~filters.COMMAND,
            handle_message,
        )
    )

    logger.info("Bratishka bot ishga tushdi...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
