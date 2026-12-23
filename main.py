import os
import re
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from telegram import Update, Document
from telegram.ext import Application, MessageHandler, CommandHandler, ContextTypes, filters
import srt
from openai import OpenAI

load_dotenv()

# ================== ڕێکخستن ==================
BOT_TOKEN = os.getenv("8718142315:AAGC6HJIohd61szN8LFzKSPH1rtz5-12iUg")          # تۆکەنی بۆتەکەت لە BotFather
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")  # کلیلی OpenAI یان هەر APIیەکی گونجاو
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")  # دەتوانیت بگۆڕیت بۆ Gemini یان Groq
MODEL = os.getenv("MODEL", "gpt-4o-mini")

client = OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)

# ================== فەرهەنگی وشە ناشیرینەکان ==================
# دەتوانیت هەر وشەیەکت دەوێت لێرە زیاد بکەیت
SWEAR_DICT = {
    r"\bfuck(?:ing|ed|er|s)?\b": "نەفرەت",
    r"\bshit(?:ty|s)?\b": "قۆڕ",
    r"\bbitch(?:es)?\b": "ڕەشە",
    r"\basshole(?:s)?\b": "کەڕە",
    r"\bdick(?:s)?\b": "کیر",
    r"\bcunt(?:s)?\b": "کون",
    r"\bmotherfucker(?:s)?\b": "کوڕی دایکت",
    r"\bbastard(?:s)?\b": "حەرامی",
    r"\bdamn\b": "نەفرەت",
    r"\bhell\b": "دۆزەخ",
}

def clean_swears(text: str) -> str:
    """وشە ناشیرینەکان بە شێوەیەکی گونجاو دەگۆڕێت پێش وەرگێڕان"""
    for pattern, replacement in SWEAR_DICT.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text

def translate_to_sorani(text: str) -> str:
    """وەرگێڕانی دەق بۆ کوردی سۆرانی بە شێوەیەکی جوان"""
    if not text.strip():
        return text

    # یەکەم جار وشە ناشیرینەکان پاک دەکەینەوە
    cleaned = clean_swears(text)

    system_prompt = """تۆ وەرگێڕێکی پیشەگەری کوردی سۆرانییت. 
ئەرکەکەت ئەوەیە کە دەقی ئینگلیزی (یان هەر زمانێکی تر) بکەیت بە **کوردی سۆرانی** بە شێوەیەکی:
- سروشتی و جوان
- گونجاو بۆ ژێرنووسی فیلم
- کورت و ڕوون (چونکە ژێرنووسە)
- وشە ناشیرینەکان بە شێوەیەکی نەرم و گونجاو وەربگێڕە (نەفرەت، بە نەفرەت بیت، قۆڕ، و هتد)

تەنها دەقی وەرگێڕدراو بنووسە، هیچ شتێکی تر زیاد مەکە."""

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": cleaned}
            ],
            temperature=0.3,
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        print(f"هەڵە لە وەرگێڕان: {e}")
        return cleaned  # ئەگەر API شکستی هێنا، دەقی پاککراو دەگەڕێنینەوە

def process_srt(content: str) -> str:
    """فایلی SRT دەخوێنێتەوە و دەیکات بە کوردی"""
    subtitles = list(srt.parse(content))

    for sub in subtitles:
        original = sub.content
        # هێڵەکان جیا دەکەینەوە ئەگەر زیاتر لە یەک هێڵ هەبوو
        lines = original.split('\n')
        translated_lines = [translate_to_sorani(line) for line in lines]
        sub.content = '\n'.join(translated_lines)

    return srt.compose(subtitles)

# ================== فەرمانەکانی بۆت ==================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "سڵاو! 👋\n\n"
        "من بۆتێکم بۆ وەرگێڕانی ژێرنووسی فیلم بۆ **کوردی سۆرانی**.\n\n"
        "تەنها فایلێکی `.srt` بنێرە، من وەری دەگرم و دەیکەم بە کوردی سۆرانی بە شێوەیەکی جوان.\n\n"
        "وشە ناشیرینەکانیش بە شێوەیەکی گونجاو وەردەگێڕم."
    )

async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    document: Document = update.message.document

    if not document.file_name.lower().endswith('.srt'):
        await update.message.reply_text("تکایە تەنها فایلێکی `.srt` بنێرە.")
        return

    await update.message.reply_text("⏳ فایلەکەت وەرگیرا... خەریکی وەرگێڕانم، تکایە چاوەڕوان بە...")

    # داگرتنی فایل
    file = await context.bot.get_file(document.file_id)
    
    with tempfile.TemporaryDirectory() as tmpdir:
        input_path = Path(tmpdir) / "input.srt"
        output_path = Path(tmpdir) / "translated_sorani.srt"

        await file.download_to_drive(input_path)

        # خوێندنەوە و وەرگێڕان
        with open(input_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        translated_content = process_srt(content)

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(translated_content)

        # ناردنەوەی فایل
        await update.message.reply_document(
            document=output_path,
            filename=f"sorani_{document.file_name}",
            caption="✅ ژێرنووسەکەت بە کوردی سۆرانی ئامادەیە!"
        )

def main():
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN دانەنراوە لە .env")

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))

    print("بۆتەکە دەستی پێکرد...")
    app.run_polling()

if __name__ == "__main__":
    main()
