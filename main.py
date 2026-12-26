import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import subprocess
import tempfile
import threading
import urllib.parse
import urllib.request
import wave
from dataclasses import dataclass
import numpy as np
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters

os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "8718142315:AAGC6HJIohd61szN8LFzKSPH1rtz5-12iUg")

BATCH_SIZE = int(os.getenv("SRT_BATCH_SIZE", "40"))
MAX_WORKERS = int(os.getenv("SRT_WORKERS", "8"))
WHISPER_MODEL_NAME = os.getenv("WHISPER_MODEL", "small")
SUBTITLE_FONT = os.getenv("SUBTITLE_FONT", "DejaVu Sans")
WORDS_PER_CHUNK = int(os.getenv("WORDS_PER_CHUNK", "4"))
SEP = "\n<<<SRT_SEP>>>\n"

# فەرهەنگی جنێو و دەستەواژەکان (ئینگلیزی + تورکی، بەبێ سانسۆر، بەبێ «قوز» و «کێر»)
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
    "bastard": "گەواد",
    "bastards": "گەوادەکان",
    "asshole": "قوونە",
    "idiot": "گەمژە",
    "moron": "گەمژە",
    "dumbass": "کەری گەمژە",
    "shit": "پیسایی",
    # تورکی
    "orospu çocuğu": "کوڕی قەحپە",
    "orospu": "قەحپە",
    "siktir git": "بڕۆ بە نەفرەت بیت",
    "siktir": "بە نەفرەت",
    "sik": "قووەت",
    "piç": "حەرامزادە",
    "göt": "قوونە",
    "aptal": "گەمژە",
    "salak": "گەمژە",
    "bok": "پیسایی",
}

# چاککردنی هەڵەی ح/هـ و شێوازی نووسینی ناو و وشەکان
NAME_AND_WORD_FIXES = {
    "حولیا": "هولیا",
    "حوليا": "هولیا",
    "هوليا": "هولیا",
    "holya": "هولیا",
    "hulya": "هولیا",
}

FORBIDDEN_PUNCT_PATTERN = re.compile(r"[.,!:;،؛؟?…]+")
TURKISH_CHARS_PATTERN = re.compile(r"[ğüşiöçĞÜŞİÖÇ]")

_CACHE_LOCK = threading.Lock()
_TRANSLATION_CACHE: dict[str, str] = {}
_WHISPER_LOCK = threading.Lock()
_WHISPER_MODEL = None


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


def format_srt_timestamp(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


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


def detect_source_lang(text: str) -> str:
    if TURKISH_CHARS_PATTERN.search(text):
        return "tr"
    return "auto"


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
        (r"\bوازم\s+لێ\s+بهێنە\b", "وازم لێبهێنە"),
        (r"\bمن\s+ئەم\s+گەوادە\s+دەکوژم\b", "ئەم گەوادە دەکوژم"),
        (r"\bئەم\s+گەوادە\s+دەکوژم\b", "ئەم گەوادە دەکوژم"),
    ]
    for pat, rep in replacements:
        t = re.sub(pat, rep, t)

    t = re.sub(r"\b([ئ-ی]+)(ر)م\b", r"\1ڕم", t)
    t = apply_name_and_word_fixes(t)
    return t


def polish_sorani_text(text: str) -> str:
    with_glossary = apply_glossary(apply_name_and_word_fixes(text))
    cleaned = FORBIDDEN_PUNCT_PATTERN.sub(" ", with_glossary)
    cleaned = cleaned.replace('"', "").replace("'", "")
    cleaned = normalize_sorani_text(cleaned)
    cleaned = apply_glossary(cleaned)
    cleaned = apply_name_and_word_fixes(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def translate_google_batch(lines: list[str], source_lang: str = "auto", target_lang: str = "ckb") -> list[str] | None:
    prepared_lines = [apply_glossary(line) for line in lines]
    joined = SEP.join(prepared_lines)
    params = urllib.parse.urlencode({
        "client": "gtx",
        "sl": source_lang,
        "tl": target_lang,
        "dt": "t",
        "q": joined,
    })
    url = f"https://translate.googleapis.com/translate_a/single?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, list) and data and isinstance(data[0], list):
                translated_joined = "".join(part[0] for part in data[0] if part and part[0]).strip()
                parts = re.split(r"\s*<<<\s*SRT_SEP\s*>>>\s*", translated_joined, flags=re.IGNORECASE)
                if len(parts) == len(lines):
                    return [p.strip() for p in parts]
    except Exception:
        return None
    return None


def translate_mymemory_line(line: str, source_lang: str = "en", target_lang: str = "ckb-IQ") -> str:
    prepared = apply_glossary(line)
    src = "tr" if source_lang == "tr" else "en"
    params = urllib.parse.urlencode({
        "q": prepared,
        "langpair": f"{src}|{target_lang}",
    })
    url = f"https://api.mymemory.translated.net/get?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            translated = (data.get("responseData") or {}).get("translatedText")
            if translated:
                return translated.strip()
    except Exception:
        pass
    return prepared


def translate_batch_worker(batch_items: list[tuple[int, str]]) -> list[tuple[int, str]]:
    results: list[tuple[int, str]] = []
    to_translate_indices: list[int] = []
    to_translate_lines: list[str] = []

    for orig_idx, raw_content in batch_items:
        clean_line = " ".join(raw_content.splitlines()).strip()
        if not clean_line:
            results.append((orig_idx, ""))
            continue

        if re.search(r"[\u0600-\u06FF]", clean_line):
            results.append((orig_idx, polish_sorani_text(clean_line)))
            continue

        with _CACHE_LOCK:
            cached = _TRANSLATION_CACHE.get(clean_line)

        if cached is not None:
            results.append((orig_idx, cached))
        else:
            to_translate_indices.append(orig_idx)
            to_translate_lines.append(clean_line)

    if to_translate_lines:
        src_lang = detect_source_lang(" ".join(to_translate_lines))
        batch_translated = translate_google_batch(to_translate_lines, source_lang="auto")
        if batch_translated is None:
            mid = len(to_translate_lines) // 2
            if mid > 0:
                left = translate_google_batch(to_translate_lines[:mid], source_lang="auto")
                right = translate_google_batch(to_translate_lines[mid:], source_lang="auto")
                if left is not None and right is not None:
                    batch_translated = left + right

        if batch_translated is None:
            batch_translated = [
                translate_mymemory_line(line, source_lang=src_lang)
                for line in to_translate_lines
            ]

        for orig_idx, src_line, trans_line in zip(to_translate_indices, to_translate_lines, batch_translated):
            polished = polish_sorani_text(trans_line)
            with _CACHE_LOCK:
                _TRANSLATION_CACHE[src_line] = polished
            results.append((orig_idx, polished))

    return results


def get_whisper_model():
    global _WHISPER_MODEL
    with _WHISPER_LOCK:
        if _WHISPER_MODEL is None:
            from faster_whisper import WhisperModel
            _WHISPER_MODEL = WhisperModel(WHISPER_MODEL_NAME, device="cpu", compute_type="int8")
    return _WHISPER_MODEL


def extract_audio_wav(video_path: str, wav_path: str) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        video_path,
        "-ac",
        "1",
        "-ar",
        "16000",
        "-sample_fmt",
        "s16",
        wav_path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "ffmpeg failed to extract audio.")


def load_wav_float32(wav_path: str) -> np.ndarray:
    with wave.open(wav_path, "rb") as wf:
        frames = wf.readframes(wf.getnframes())
    audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    return audio


def transcribe_video_to_blocks(video_path: str, tmp_dir: str) -> list[SubtitleBlock]:
    wav_path = os.path.join(tmp_dir, "audio.wav")
    extract_audio_wav(video_path, wav_path)

    model = get_whisper_model()
    audio_data = load_wav_float32(wav_path)
    segments, _ = model.transcribe(
        audio_data,
        beam_size=5,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 300},
        condition_on_previous_text=False,
        word_timestamps=True,
    )

    blocks: list[SubtitleBlock] = []
    prev_end = 0.0

    for seg in segments:
        words = list(seg.words or [])
        if words:
            chunk: list = []
            for w in words:
                w_text = (w.word or "").strip()
                if not w_text:
                    continue
                # ئەگەر وەستانی نێوان دوو وشە زیاتر لە 0.75 چرکە بوو، گرووپەکە ببڕە
                if chunk and (float(w.start) - float(chunk[-1].end)) > 0.75:
                    start = max(float(chunk[0].start), prev_end)
                    end = max(float(chunk[-1].end), start + 0.25)
                    prev_end = end
                    text = " ".join((x.word or "").strip() for x in chunk)
                    blocks.append(SubtitleBlock(
                        index=len(blocks) + 1,
                        timing=f"{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}",
                        content=text,
                    ))
                    chunk = []

                chunk.append(w)
                if len(chunk) >= WORDS_PER_CHUNK:
                    start = max(float(chunk[0].start), prev_end)
                    end = max(float(chunk[-1].end), start + 0.25)
                    prev_end = end
                    text = " ".join((x.word or "").strip() for x in chunk)
                    blocks.append(SubtitleBlock(
                        index=len(blocks) + 1,
                        timing=f"{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}",
                        content=text,
                    ))
                    chunk = []

            if chunk:
                start = max(float(chunk[0].start), prev_end)
                end = max(float(chunk[-1].end), start + 0.25)
                prev_end = end
                text = " ".join((x.word or "").strip() for x in chunk)
                blocks.append(SubtitleBlock(
                    index=len(blocks) + 1,
                    timing=f"{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}",
                    content=text,
                ))
        else:
            text = (seg.text or "").strip()
            if not text:
                continue
            start = max(float(seg.start), prev_end)
            end = min(max(float(seg.end), start + 0.5), start + 2.5)
            prev_end = end
            blocks.append(SubtitleBlock(
                index=len(blocks) + 1,
                timing=f"{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}",
                content=text,
            ))

    return blocks


def burn_srt_into_video(video_path: str, srt_path: str, out_video_path: str) -> None:
    escaped_srt = srt_path.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    style = (
        f"FontName={SUBTITLE_FONT},FontSize=20,PrimaryColour=&H00FFFFFF,"
        "BackColour=&H80000000,OutlineColour=&H00000000,"
        "BorderStyle=3,Outline=1,Shadow=0,Alignment=2,MarginV=28"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        video_path,
        "-vf",
        f"subtitles='{escaped_srt}':charenc=UTF-8:force_style='{style}'",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "22",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        out_video_path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "ffmpeg failed to burn subtitles into video.")


async def translate_blocks_fast(subtitles: list[SubtitleBlock], status_msg) -> None:
    total = len(subtitles)
    indexed_items = [(i, sub.content) for i, sub in enumerate(subtitles)]
    batches = [indexed_items[i : i + BATCH_SIZE] for i in range(0, total, BATCH_SIZE)]

    loop = asyncio.get_running_loop()
    completed = 0
    last_pct = -1

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [loop.run_in_executor(executor, translate_batch_worker, b) for b in batches]
        for fut in asyncio.as_completed(futures):
            batch_res = await fut
            for idx, ku_text in batch_res:
                subtitles[idx].content = ku_text
            completed += len(batch_res)
            pct = int((completed / total) * 100)
            if pct >= last_pct + 15 or completed == total:
                last_pct = pct
                try:
                    await status_msg.edit_text(
                        f"Translating... {pct}% ({completed}/{total} lines)"
                    )
                except Exception:
                    pass


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Send an .srt file to translate it into Sorani Kurdish, or send a video to generate .srt and burn subtitles."
    )


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    if not doc:
        return

    file_name = doc.file_name or "subtitle.srt"
    if file_name.lower().endswith(".srt"):
        status_msg = await update.message.reply_text("Translating your .srt file (fast mode)...")
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                input_path = os.path.join(tmp_dir, file_name)
                output_path = os.path.join(tmp_dir, f"sorani_{file_name}")

                tg_file = await doc.get_file()
                await tg_file.download_to_drive(input_path)

                with open(input_path, "r", encoding="utf-8-sig", errors="replace") as f:
                    subtitles = parse_srt(f.read())

                if not subtitles:
                    await status_msg.edit_text("Could not read any subtitle blocks from this .srt file.")
                    return

                await translate_blocks_fast(subtitles, status_msg)

                srt_output = compose_srt(subtitles)
                with open(output_path, "w", encoding="utf-8") as f:
                    f.write(srt_output)

                with open(output_path, "rb") as f:
                    await update.message.reply_document(
                        document=f,
                        filename=f"sorani_{file_name}",
                        caption=f"Done! Translated {len(subtitles)} lines into Sorani Kurdish.",
                    )

            try:
                await status_msg.delete()
            except Exception:
                pass
        except Exception as e:
            await status_msg.edit_text(f"Translation failed: {e}")
    elif (doc.mime_type or "").startswith("video/"):
        await _process_video_file(update, doc, file_name)
    else:
        await update.message.reply_text("Please send a valid .srt file or a video.")


async def handle_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    media = update.message.video or update.message.animation
    if not media:
        return
    file_name = getattr(media, "file_name", None) or "video.mp4"
    await _process_video_file(update, media, file_name)


async def _process_video_file(update: Update, media, file_name: str) -> None:
    status_msg = await update.message.reply_text("Extracting speech from video...")
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_video = os.path.join(tmp_dir, file_name)
            srt_path = os.path.join(tmp_dir, "sorani_subtitles.srt")
            output_video = os.path.join(tmp_dir, f"subtitled_{file_name if file_name.lower().endswith('.mp4') else 'video.mp4'}")

            tg_file = await media.get_file()
            await tg_file.download_to_drive(input_video)

            subtitles = await asyncio.to_thread(transcribe_video_to_blocks, input_video, tmp_dir)
            if not subtitles:
                await status_msg.edit_text("No speech detected in this video.")
                return

            await status_msg.edit_text(f"Detected {len(subtitles)} chunks. Translating to Sorani Kurdish...")
            await translate_blocks_fast(subtitles, status_msg)

            srt_output = compose_srt(subtitles)
            with open(srt_path, "w", encoding="utf-8") as f:
                f.write(srt_output)

            await status_msg.edit_text("Burning Kurdish subtitles into video...")
            await asyncio.to_thread(burn_srt_into_video, input_video, srt_path, output_video)

            with open(srt_path, "rb") as sf:
                await update.message.reply_document(
                    document=sf,
                    filename="sorani_subtitles.srt",
                    caption="Generated Sorani Kurdish .srt file.",
                )

            with open(output_video, "rb") as vf:
                await update.message.reply_video(
                    video=vf,
                    caption="Video with Sorani Kurdish subtitles.",
                    supports_streaming=True,
                )

        try:
            await status_msg.delete()
        except Exception:
            pass
    except Exception as e:
        await status_msg.edit_text(f"Video processing failed: {e}")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    print(f"Telegram error: {context.error}")


def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(MessageHandler(filters.VIDEO | filters.ANIMATION, handle_video))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_error_handler(error_handler)
    print("Bot is running (word-timed SRT + video burn mode)...")
    app.run_polling()


if __name__ == "__main__":
    main()
