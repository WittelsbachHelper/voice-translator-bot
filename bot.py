"""
🎤 Voice Translator Telegram Bot
Полная версия с голосовыми сообщениями
"""

import os
import json
import re
import logging
import tempfile

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
)
import httpx

# Load .env in development
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Configuration
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
POE_API_KEY = os.getenv("POE_API_KEY")
POE_API_URL = "https://api.poe.com/v1/chat/completions"

# Logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Languages
LANGUAGE_NAMES = {
    "en": "English", "ru": "Русский", "de": "Deutsch",
    "es": "Español", "fr": "Français", "it": "Italiano",
    "pt": "Português", "zh": "中文", "ja": "日本語",
    "ko": "한국어", "ar": "العربية", "hi": "हिन्दी",
}

LANGUAGE_VOICES = {
    "en": "Jessica", "ru": "Jessica", "de": "Leon Stern",
    "es": "Sara Martin", "fr": "Emilie", "it": "Alice",
    "pt": "Alice", "zh": "James Gao", "ja": "Alice",
}


async def call_poe(model: str, message: str, timeout: float = 120.0) -> str:
    """Call Poe API"""
    headers = {
        "Authorization": f"Bearer {POE_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": message}],
    }

    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(POE_API_URL, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]


async def call_poe_with_file(model: str, message: str, file_url: str, timeout: float = 120.0) -> str:
    """Call Poe API with file attachment"""
    headers = {
        "Authorization": f"Bearer {POE_API_KEY}",
        "Content-Type": "application/json",
    }

    # Poe API supports file URLs in message content
    content = [
        {"type": "text", "text": message},
        {"type": "file_url", "file_url": {"url": file_url}}
    ]

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
    }

    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(POE_API_URL, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]


async def translate(text: str, target_lang: str = None) -> dict:
    """Translate text"""
    if target_lang:
        instruction = f"Translate to {LANGUAGE_NAMES.get(target_lang, target_lang)}"
    else:
        instruction = """Detect language:
- Russian → translate to English
- English → translate to Russian
- Other → translate to English"""

    prompt = f"""{instruction}

Output ONLY JSON: {{"source_lang": "xx", "target_lang": "xx", "translation": "text"}}

Text: {text}"""

    result = await call_poe("GPT-4o-mini", prompt)

    try:
        match = re.search(r'\{.*\}', result, re.DOTALL)
        if match:
            return json.loads(match.group(0))
    except Exception:
        pass

    return {"translation": result, "source_lang": "?", "target_lang": "en"}


# ============ HANDLERS ============

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start"""
    msg = """🎤 **Voice Translator Bot**

Привет! Я переводчик с озвучкой.

**Как использовать:**
• 🎤 Отправь голосовое → переведу
• 📝 Отправь текст → переведу

**Примеры:**
• `Привет мир` → English
• `Hello world` → Русский
• `Hola --de` → Deutsch

**Языки:** en, ru, de, es, fr, it, pt, zh, ja

Попробуй! 👇"""
    await update.message.reply_text(msg, parse_mode="Markdown")


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /help"""
    msg = """📖 **Помощь**

**Как использовать:**
1. 🎤 Отправь голосовое сообщение
2. 📝 Или текст на любом языке
3. Получи перевод!

**Выбор языка:**
Добавь `--код` в конце:
• `--en` English
• `--ru` Русский
• `--de` Deutsch
• `--es` Español
• `--fr` Français

**Пример:**
`Привет --de` → Hallo"""
    await update.message.reply_text(msg, parse_mode="Markdown")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle text messages"""
    text = update.message.text.strip()
    if not text:
        return

    # Parse target language
    target_lang = None
    lang_match = re.search(r'--(\w{2})', text.lower())
    if lang_match:
        target_lang = lang_match.group(1)
        text = re.sub(r'--\w{2}', '', text).strip()

    if not text:
        await update.message.reply_text("❌ Пустой текст")
        return

    await update.message.chat.send_action("typing")

    try:
        # Translate
        result = await translate(text, target_lang)
        translation = result.get("translation", "?")
        target = result.get("target_lang", "en")
        source = result.get("source_lang", "?")

        source_name = LANGUAGE_NAMES.get(source, source)
        target_name = LANGUAGE_NAMES.get(target, target)

        response = f"""🌐 **{source_name} → {target_name}**

📝 _{text}_

✅ **{translation}**"""

        await update.message.reply_text(response, parse_mode="Markdown")

    except httpx.HTTPStatusError as e:
        logger.error(f"API Error: {e}")
        await update.message.reply_text("❌ Ошибка API. Проверь POE_API_KEY.")
    except Exception as e:
        logger.error(f"Error: {e}")
        await update.message.reply_text(f"❌ Ошибка: {str(e)[:100]}")


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle voice messages"""
    await update.message.chat.send_action("typing")

    try:
        # Get voice file
        voice = update.message.voice or update.message.audio
        if not voice:
            await update.message.reply_text("❌ Не удалось получить аудио")
            return

        # Download voice file
        file = await context.bot.get_file(voice.file_id)
        file_url = file.file_path

        await update.message.reply_text("🎤 Расшифровываю голосовое...")

        # Transcribe with Whisper via Poe
        try:
            transcription = await call_poe_with_file(
                "Whisper-V3-Large-T",
                "Transcribe this audio file accurately.",
                file_url
            )
        except Exception as e:
            logger.error(f"Whisper error: {e}")
            # Fallback: try without file attachment
            await update.message.reply_text(
                "⚠️ Не удалось расшифровать напрямую.\n\n"
                "Пока отправляй текст — переведу его!\n"
                "Или попробуй ещё раз."
            )
            return

        original_text = transcription.strip()

        if not original_text or len(original_text) < 2:
            await update.message.reply_text("❌ Не удалось распознать речь. Попробуй ещё раз.")
            return

        await update.message.reply_text(f"📝 Распознано: _{original_text}_\n\n🌐 Перевожу...", parse_mode="Markdown")

        # Translate
        result = await translate(original_text, None)
        translation = result.get("translation", "?")
        target = result.get("target_lang", "en")
        source = result.get("source_lang", "?")

        source_name = LANGUAGE_NAMES.get(source, source)
        target_name = LANGUAGE_NAMES.get(target, target)

        response = f"""🎤 **Голосовой перевод**

🌐 **{source_name} → {target_name}**

📝 Оригинал: _{original_text}_

✅ Перевод: **{translation}**"""

        await update.message.reply_text(response, parse_mode="Markdown")

    except Exception as e:
        logger.error(f"Voice error: {e}")
        await update.message.reply_text(
            f"❌ Ошибка обработки голосового: {str(e)[:100]}\n\n"
            "Попробуй отправить текст."
        )


# ============ MAIN ============

def main():
    """Run bot"""
    if not TELEGRAM_TOKEN:
        print("❌ Установи TELEGRAM_TOKEN")
        return

    if not POE_API_KEY:
        print("❌ Установи POE_API_KEY")
        return

    print("🚀 Запуск бота...")

    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, handle_voice))

    print("✅ Бот запущен!")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
