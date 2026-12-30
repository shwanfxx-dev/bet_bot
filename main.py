import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import tempfile
import threading
import urllib.parse
import urllib.request
from dataclasses import dataclass
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "8718142315:AAGC6HJIohd61szN8LFzKSPH1rtz5-12iUg")

# API CLOUD AI (Anthropic Claude)
ANTHROPIC_API_KEY = os.getenv(
    "ANTHROPIC_API_KEY",
    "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",
)
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5")
USE_CLOUD_AI = os.getenv("USE_CLOUD_AI", "1") == "1"

BATCH_SIZE = int(os.getenv("SRT_BATCH_SIZE", "40"))
MAX_WORKERS = int(os.getenv("SRT_WORKERS", "8"))
SEP = "\n<<<SRT_SEP>>>\n"

# فەرهەنگی جنێو و دەستەواژەکان (بەبێ سانسۆر، بەبێ «قوز» و «کێر»)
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

# چاککردنی هەڵەی ح/هـ لە ناو و وشەکاندا (بۆ نموونە: حولیا -> هولیا)
NAME_AND_WORD_FIXES = {
    "حولیا": "هولیا",
    "حوليا": "هولیا",
    "هوليا": "هولیا",
    "holya": "هولیا",
    "hulya": "هولیا",
}

FORBIDDEN_PUNCT_PATTERN = re.compile(r"[.,!:;،؛؟?…]+")
_CACHE_LOCK = threading.Lock()
_TRANSLATION_CACHE: dict[str, str] = {}
_CLOUD_AI_DISABLED = False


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


def apply_name_and_word_fixes(text: str) -> str:
    result = text
    for wrong_form in sorted(NAME_AND_WORD_FIXES.keys(), key=len, reverse=True):
        right_form = NAME_AND_WORD_FIXES[wrong_form]
        result = re.sub(rf"\b{re.escape(wrong_form)}\b", right_form, result, flags=re.IGNORECASE)
    return result


def normalize_sorani_text(text: str) -> str:
    """چاککردنی ڕێنووس و دەستەواژەی کوردی سۆرانی"""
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


def _extract_json_array(raw_text: str) -> list[str] | None:
    text = raw_text.strip()
    match = re.search(r"\[[\s\S]*\]", text)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        if isinstance(parsed, list) and all(isinstance(x, str) for x in parsed):
            return [x.strip() for x in parsed]
    except Exception:
        return None
    return None


def translate_claude_batch(lines: list[str]) -> list[str] | None:
    """وەرگێڕانی کۆمەڵە دێڕ بە Cloud AI (Anthropic Messages API)"""
    global _CLOUD_AI_DISABLED
    if not USE_CLOUD_AI or not ANTHROPIC_API_KEY or _CLOUD_AI_DISABLED:
        return None

    payload = {
        "model": ANTHROPIC_MODEL,
        "max_tokens": 4096,
        "temperature": 0.2,
        "system": (
            "You are a professional SRT subtitle translator into natural Central Kurdish (Sorani, ckb). "
            "Translate each item faithfully without censoring slang or profanity. "
            "Return ONLY a valid JSON array of strings with the exact same length and order as the input."
        ),
        "messages": [
            {
                "role": "user",
                "content": json.dumps(lines, ensure_ascii=False),
            }
        ],
    }

    headers = {
        "Content-Type": "application/json",
        "anthropic-version": "2023-06-01",
    }
    if ANTHROPIC_API_KEY.startswith("sk-ant-usr-"):
        headers["Authorization"] = f"Bearer {ANTHROPIC_API_KEY}"
    else:
        headers["x-api-key"] = ANTHROPIC_API_KEY

    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            blocks = data.get("content") or []
            text_out = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
            translated = _extract_json_array(text_out)
            if translated and len(translated) == len(lines):
                return translated
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            with _CACHE_LOCK:
                _CLOUD_AI_DISABLED = True
            print(f"Cloud AI auth failed ({e.code}); falling back to Google/MyMemory.")
    except Exception as e:
        print(f"Cloud AI request error: {e}")

    return None


def translate_google_batch(lines: list[str], source_lang: str = "auto", target_lang: str = "ckb") -> list[str] | None:
    joined = SEP.join(lines)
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


def translate_mymemory_line(line: str, target_lang: str = "ckb-IQ") -> str:
    params = urllib.request.urlencode({
        "q": line,
        "langpair": f"en|{target_lang}",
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
    return line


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
        batch_translated = translate_claude_batch(to_translate_lines)

        if batch_translated is None:
            batch_translated = translate_google_batch(to_translate_lines)

        if batch_translated is None:
            mid = len(to_translate_lines) // 2
            if mid > 0:
                left = translate_google_batch(to_translate_lines[:mid])
                right = translate_google_batch(to_translate_lines[mid:])
                if left is not None and right is not None:
                    batch_translated = left + right

        if batch_translated is None:
            batch_translated = [translate_mymemory_line(line) for line in to_translate_lines]

        for orig_idx, src_line, trans_line in zip(to_translate_indices, to_translate_lines, batch_translated):
            polished = polish_sorani_text(trans_line)
            with _CACHE_LOCK:
                _TRANSLATION_CACHE[src_line] = polished
            results.append((orig_idx, polished))

    return results


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Please send an .srt file to translate the sentences into Kurdish."
    )


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    if not doc or not (doc.file_name or "").lower().endswith(".srt"):
        await update.message.reply_text("Please send a valid .srt file.")
        return

    status_msg = await update.message.reply_text("Translating your .srt file (Cloud AI + fast fallback)...")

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

            srt_output = compose_srt(subtitles)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(srt_output)

            with open(output_path, "rb") as f:
                await update.message.reply_document(
                    document=f,
                    filename=f"sorani_{doc.file_name}",
                    caption=f"Done! Translated {total} lines into Sorani Kurdish.",
                )

        try:
            await status_msg.delete()
        except Exception:
            pass

    except Exception as e:
        await status_msg.edit_text(f"Translation failed: {e}")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    print(f"Telegram error: {context.error}")


def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_error_handler(error_handler)
    print("Bot is running (Cloud AI SRT translation mode)...")
    app.run_polling()


if __name__ == "__main__":
    main()
