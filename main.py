import asyncio
import json
import os
import re
import subprocess
import tempfile
import urllib.parse
import urllib.request
from dataclasses import dataclass
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "8718142315:AAGC6HJIohd61szN8LFzKSPH1rtz5-12iUg")

# فەرهەنگی وشە و جنێوەکان (بەبێ سانسۆر، لە پێش و پاش وەرگێڕان جێبەجێ دەکرێت)
CUSTOM_GLOSSARY = {
    "motherfucker": "قووەتی بە نەفرەت بیت",
    "motherfuckers": "قووەتی بە نەفرەت بن",
    "fucking": "بە نەفرەت",
    "fuck": "قووەت",
    "shit": "پیسایی",
    "bitch": "سۆزانی",
    "bastard": "حەرامزادە",
    "asshole": "قوونە",
    "dick": "کێر",
    "idiot": "گەمژە",
}

# لیستی ناوی کەسەکان بۆ خستنە ناو “...”
PERSON_NAMES = {
    "shwan", "شوان",
    "ali", "عەلی",
    "sara", "سارا",
    "ahmad", "ئەحمەد",
    "zana", "زانا",
    "karwan", "کاروان",
    "alan", "ئالان",
    "hemn", "هێمن",
}

# هێما قەدەغەکراوەکان لەناو ڕستەدا
FORBIDDEN_PUNCT_PATTERN = re.compile(r"[.,!:;،؛؟?…]+")
YOUTUBE_URL_PATTERN = re.compile(
    r"(https?://(?:www\.)?(?:youtube\.com/(?:watch\?v=|shorts/|live/|embed/)|youtu\.be/)[^\s]+)",
    re.IGNORECASE,
)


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
    out = []
    for i, b in enumerate(blocks, start=1):
        out.append(f"{i}\n{b.timing}\n{b.content}")
    return "\n\n".join(out) + ("\n" if out else "")


def apply_glossary(text: str) -> str:
    result = text
    for eng_word in sorted(CUSTOM_GLOSSARY.keys(), key=len, reverse=True):
        ku_word = CUSTOM_GLOSSARY[eng_word]
        result = re.sub(rf"\b{re.escape(eng_word)}\b", ku_word, result, flags=re.IGNORECASE)
    return result


def wrap_person_names(text: str) -> str:
    if not PERSON_NAMES:
        return text

    names_sorted = sorted(PERSON_NAMES, key=len, reverse=True)
    names_pattern = "|".join(re.escape(n) for n in names_sorted)
    pattern = re.compile(rf'(?<!“)(?<!")(?<!\w)({names_pattern})(?!\w)(?!")(?!”)', re.IGNORECASE)
    return pattern.sub(lambda m: f"“{m.group(1)}”", text)


def normalize_sorani_text(text: str) -> str:
    """جوانترکردنی نووسینی کوردی سۆرانی"""
    t = text.replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ")
    # چاککردنی هەندێک دەستەواژەی وشەبەوشە بۆ شێوازی سروشتیتر
    replacements = [
        (r"\bئەوەی کە\b", "کە"),
        (r"\bمن دەبێت\b", "دەبێت"),
        (r"\bتۆ دەبێت\b", "دەبێت"),
        (r"\bبۆ چی\b", "بۆچی"),
        (r"\bلە سەر\b", "لەسەر"),
        (r"\bلە ناو\b", "لەناو"),
        (r"\bبە هۆی\b", "بەهۆی"),
    ]
    for pat, rep in replacements:
        t = re.sub(pat, rep, t)
    return t


def polish_sorani_text(text: str) -> str:
    with_glossary = apply_glossary(text)
    cleaned = FORBIDDEN_PUNCT_PATTERN.sub(" ", with_glossary)
    cleaned = cleaned.replace('"', "").replace("'", "")
    cleaned = normalize_sorani_text(cleaned)
    cleaned = wrap_person_names(cleaned)
    cleaned = apply_glossary(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def translate_google_free(text: str, source_lang: str = "auto", target_lang: str = "ckb") -> str | None:
    params = urllib.parse.urlencode({
        "client": "gtx",
        "sl": source_lang,
        "tl": target_lang,
        "dt": "t",
        "q": text,
    })
    url = f"https://translate.googleapis.com/translate_a/single?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, list) and data and isinstance(data[0], list):
                return "".join(part[0] for part in data[0] if part and part[0]).strip()
    except Exception:
        return None
    return None


def translate_mymemory_free(text: str, target_lang: str = "ckb-IQ") -> str | None:
    params = urllib.parse.urlencode({
        "q": text,
        "langpair": f"en|{target_lang}",
    })
    url = f"https://api.mymemory.translated.net/get?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            translated = (data.get("responseData") or {}).get("translatedText")
            if translated:
                return translated.strip()
    except Exception:
        return None
    return None


def translate_line_no_ai(line: str) -> str:
    clean_line = " ".join(line.splitlines()).strip()
    if not clean_line:
        return ""

    if re.search(r"[\u0600-\u06FF]", clean_line):
        return polish_sorani_text(clean_line)

    translated = translate_google_free(clean_line, source_lang="auto", target_lang="ckb")
    if not translated:
        translated = translate_mymemory_free(clean_line, target_lang="ckb-IQ")
    if not translated:
        translated = clean_line

    return polish_sorani_text(translated)


def download_youtube_video(url: str, out_dir: str) -> str:
    out_template = os.path.join(out_dir, "%(title).60s.%(ext)s")
    cmd = [
        "yt-dlp",
        "--no-playlist",
        "-f",
        "best[ext=mp4]/best",
        "-o",
        out_template,
        url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "yt-dlp failed to download video.")

    files = [
        os.path.join(out_dir, f)
        for f in os.listdir(out_dir)
        if not f.endswith(".part") and os.path.isfile(os.path.join(out_dir, f))
    ]
    if not files:
        raise RuntimeError("No downloaded video file found.")
    return max(files, key=os.path.getsize)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Please send an .srt file to translate the sentences into Kurdish, or send a YouTube link to download the video."
    )


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    if not doc or not (doc.file_name or "").lower().endswith(".srt"):
        await update.message.reply_text("Please send a valid .srt file.")
        return

    status_msg = await update.message.reply_text("Translating your .srt file to Sorani Kurdish...")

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

            for sub in subtitles:
                sub.content = translate_line_no_ai(sub.content)

            srt_output = compose_srt(subtitles)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(srt_output)

            with open(output_path, "rb") as f:
                await update.message.reply_document(
                    document=f,
                    filename=f"sorani_{doc.file_name}",
                    caption="Done! Here is your Sorani Kurdish .srt file.",
                )

        try:
            await status_msg.delete()
        except Exception:
            pass

    except Exception as e:
        await status_msg.edit_text(f"Translation failed: {e}")


async def handle_youtube_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    match = YOUTUBE_URL_PATTERN.search(text)
    if not match:
        return

    url = match.group(1)
    status_msg = await update.message.reply_text("Downloading YouTube video...")

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = await asyncio.to_thread(download_youtube_video, url, tmp_dir)
            size_mb = os.path.getsize(video_path) / (1024 * 1024)
            if size_mb > 49:
                await status_msg.edit_text(
                    f"Video is {size_mb:.1f} MB, which exceeds Telegram Bot API upload limit."
                )
                return

            with open(video_path, "rb") as vf:
                await update.message.reply_video(
                    video=vf,
                    caption="Here is your YouTube video.",
                    supports_streaming=True,
                )

        try:
            await status_msg.delete()
        except Exception:
            pass

    except Exception as e:
        await status_msg.edit_text(f"YouTube download failed: {e}")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    print(f"Telegram error: {context.error}")


def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_youtube_link))
    app.add_error_handler(error_handler)
    print("Bot is running (SRT + YouTube video)...")
    app.run_polling()


if __name__ == "__main__":
    main()
