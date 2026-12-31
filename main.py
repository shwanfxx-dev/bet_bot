import sys
import subprocess

# پشکنیین و دابەزاندنی خۆکارانەی کتابخانەکان بۆ هۆستینگەکانی وەکو FadeHost
required_packages = {
    "telegram": "python-telegram-bot",
    "dotenv": "python-dotenv",
    "deep_translator": "deep-translator",
}

for module_name, package_name in required_packages.items():
    try:
        __import__(module_name)
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", package_name])

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import re
import tempfile
from dotenv import load_dotenv
from deep_translator import GoogleTranslator, MyMemoryTranslator
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes, MessageHandler, filters

# ڕێکخستنی لۆگ
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=True)

BOT_TOKEN = (
    os.getenv("TELEGRAM_BOT_TOKEN")
    or os.getenv("BOT_TOKEN")
    or os.getenv("TELEGRAM_TOKEN")
    or os.getenv("TOKEN")
    or ""
).strip()

if not BOT_TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN is missing in .env / environment variables.")

ALLOWED_USER = int(os.getenv("ALLOWED_USER_ID", "0"))
MAX_WORKERS = int(os.getenv("SRT_WORKERS", "2"))

CUSTOM_GLOSSARY = {
    "son of a bitch": "کوڕی قەحپە",
    "sons of bitches": "کوڕانی قەحپە",
    "motherfucker": "بە نەفرەت بیت",
    "motherfuckers": "بە نەفرەت بن",
    "fucking": "بە نەفرەت",
    "fuck": "قووەت",
    "whore": "قەحپە",
    "slut": "سۆزانی",
    "bitch": "قەحپە",
    "bitches": "قەحپەکان",
    "bastard": "حەرامزادە",
    "bastards": "حەرامزادەکان",
    "asshole": "قوونە",
    "idiot": "گەمژە",
    "moron": "گەمژە",
    "dumbass": "کەری گەمژە",
    "shit": "پیسایی",
}

NAME_AND_WORD_FIXES = {
    "حولیا": "هولیا",
    "حوليا": "هولیا",
    "هوليا": "هولیا",
    "holya": "هولیا",
    "hulya": "هولیا",
}

FORBIDDEN_PUNCT_PATTERN = re.compile(r"[.,!:;،؛؟?…]+")


@dataclass
class SubtitleBlock:
    index: int
    timing: str
    content: str


def parse_srt(text: str) -> list[SubtitleBlock]:
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    raw_blocks = re.split(r"\n\s*\n+", text)
    blocks: list[SubtitleBlock] = []
    for i, raw in enumerate(raw_blocks, start=1):
        lines = [line.rstrip() for line in raw.split("\n") if line.strip() != ""]
        if len(lines) < 2:
            continue
        timing_idx = 1 if "-->" in lines[1] else (0 if "-->" in lines[0] else -1)
        if timing_idx == -1:
            continue
        timing = lines[timing_idx].strip()
        content = "\n".join(lines[timing_idx + 1 :]).strip()
        idx = i
        if timing_idx == 1:
            try:
                idx = int(lines[0].strip())
            except ValueError:
                idx = i
        blocks.append(SubtitleBlock(index=idx, timing=timing, content=content))
    return blocks


def compose_srt(blocks: list[SubtitleBlock]) -> str:
    out = [f"{i}\n{b.timing}\n{b.content}" for i, b in enumerate(blocks, start=1)]
    return "\n\n".join(out) + ("\n" if out else "")


def translate_text(text: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        return text
    
    # 1. هەوڵدان بە Google Translator
    try:
        translated = GoogleTranslator(source="tr", target="ku").translate(cleaned)
        if translated and translated.strip():
            return translated
    except Exception as e:
        logger.warning(f"GoogleTranslator failed: {e}, switching to fallback...")

    # 2. جێگرەوەی یەکجار بەهێز (MyMemory Translator) بۆ هۆستینگ
    try:
        translated = MyMemoryTranslator(source="tr", target="ku").translate(cleaned)
        if translated and translated.strip():
            return translated
    except Exception as e:
        logger.error(f"MyMemoryTranslator failed: {e}")

    return text


def apply_glossary(text: str) -> str:
    result = text
    for eng_word in sorted(CUSTOM_GLOSSARY.keys(), key=len, reverse=True):
        ku_word = CUSTOM_GLOSSARY[eng_word]
        result = re.sub(rf"\b{re.escape(eng_word)}\b", ku_word, result, flags=re.IGNORECASE)
    return result


def apply_name_and_word_fixes(text: str) -> str:
    result = text
    for wrong_form in sorted(NAME_AND_WORD_FIXES.keys(), key=len, reverse=True):
        right_form = NAME_AND_WORD_FIXES[wrong_form]
        result = re.sub(rf"\b{re.escape(wrong_form)}\b", right_form, result, flags=re.IGNORECASE)
    return result


def normalize_sorani_text(text: str) -> str:
    t = text.replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ")
    replacements = [
        (r"\bلە\s+گەرەکم\b", "لە گەڕەکەم"),
        (r"\bلە\s+گەڕەکم\b", "لە گەڕەکەم"),
        (r"\bگەرەکم\b", "گەڕەکەم"),
        (r"\bگەرەک\b", "گەڕەک"),
        (r"\bمەرەکم\b", "مەڕەکەم"),
        (r"\bئەوەی کە\b", "کە"),
        (r"\bمن دەبێت\b", "دەبێت"),
        (r"\bتۆ دەبێت\b", "دەبێت"),
        (r"\bبۆ چی\b", "بۆچی"),
        (r"\bلە سەر\b", "لەسەر"),
        (r"\bلە ناو\b", "لەناو"),
        (r"\bبە هۆی\b", "بەهۆی"),
        (r"\bئەمە چییە\b", "ئەمە چییە"),
        (r"\bمن نامەوێت\b", "نامەوێت"),
        (r"\bتۆ نازانیت\b", "نازانیت"),
    ]
    for pat, rep in replacements:
        t = re.sub(pat, rep, t)
    t = re.sub(r"\b([ئ-ی]+)(ر)م\b", r"\1ڕم", t)
    return apply_name_and_word_fixes(t)


def process_subtitle_line(raw_content: str) -> str:
    lines = raw_content.splitlines()
    processed_lines: list[str] = []
    for line in lines:
        cleaned = line.strip()
        if not cleaned:
            continue
        # وەرگێڕانی تورکی بۆ کوردی بە سیستەمی دووانەیی
        translated = translate_text(cleaned)
        
        # پاککردنەوە و ڕێکخستنی سۆرانی
        with_glossary = apply_glossary(apply_name_and_word_fixes(translated))
        no_punct = FORBIDDEN_PUNCT_PATTERN.sub(" ", with_glossary)
        no_punct = no_punct.replace('"', "").replace("'", "")
        normalized = normalize_sorani_text(no_punct)
        normalized = apply_glossary(normalized)
        normalized = apply_name_and_word_fixes(normalized)
        final_line = re.sub(r"\s+", " ", normalized).strip()
        if final_line:
            processed_lines.append(final_line)
    return "\n".join(processed_lines)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Please send a Turkish .srt file to translate and process into Sorani Kurdish.")


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if ALLOWED_USER and update.effective_user.id != ALLOWED_USER:
        return
    doc = update.message.document
    if not doc or not (doc.file_name or "").lower().endswith(".srt"):
        await update.message.reply_text("Please send a valid .srt file.")
        return

    status_msg = await update.message.reply_text("Translating and processing your .srt file to Sorani Kurdish...")

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = os.path.join(tmp_dir, doc.file_name)
            output_path = os.path.join(tmp_dir, f"sorani_{doc.file_name}")

            tg_file = await doc.get_file()
            await tg_file.download_to_drive(input_path)

            with open(input_path, "r", encoding="utf-8-sig", errors="replace") as f:
                subtitles = parse_srt(f.read())

            if not subtitles:
                await status_msg.edit_text("Could not read any subtitle blocks from this .srt file.")
                return

            total = len(subtitles)
            loop = asyncio.get_running_loop()

            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                contents = [sub.content for sub in subtitles]
                processed = await loop.run_in_executor(
                    executor, lambda items: [process_subtitle_line(x) for x in items], contents
                )
                for sub, new_text in zip(subtitles, processed):
                    sub.content = new_text

            srt_output = compose_srt(subtitles)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(srt_output)

            with open(output_path, "rb") as f:
                await update.message.reply_document(
                    document=f,
                    filename=f"sorani_{doc.file_name}",
                    caption=f"Done! Translated and processed {total} lines to Sorani Kurdish.",
                )

        try:
            await status_msg.delete()
        except Exception:
            pass

    except Exception as e:
        logger.error(f"Processing failed: {e}")
        await status_msg.edit_text(f"Processing failed: {e}")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Telegram error: {context.error}")


def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_error_handler(error_handler)
    logger.info("Bot is running on FadeHost with robust fallback translator...")
    app.run_polling()


if __name__ == "__main__":
    main()
