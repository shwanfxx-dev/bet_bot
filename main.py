import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters

ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=True)

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"].strip()
GEMINI_API_KEY = (
    os.getenv("GEMINI_API_KEY")
    or os.getenv("GOOGLE_API_KEY")
    or os.getenv("DEEPSEEK_API_KEY")
    or os.getenv("GROK_API_KEY")
    or ""
).strip()
if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY is missing in .env / environment variables.")

GEMINI_BASE_URL = (
    os.getenv("GEMINI_BASE_URL")
    or "https://generativelanguage.googleapis.com/v1beta/openai"
).rstrip("/").strip()

raw_model = (os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip()
MODEL = raw_model.removeprefix("models/").strip() or "gemini-3.5-flash-lite"
ALLOWED_USER = int(os.getenv("ALLOWED_USER_ID", "0"))

BATCH_SIZE = int(os.getenv("SRT_BATCH_SIZE", "30"))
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
_CACHE_LOCK = threading.Lock()
_TRANSLATION_CACHE: dict[str, str] = {}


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


def polish_sorani_text(text: str) -> str:
    with_glossary = apply_glossary(apply_name_and_word_fixes(text))
    cleaned = FORBIDDEN_PUNCT_PATTERN.sub(" ", with_glossary)
    cleaned = cleaned.replace('"', "").replace("'", "")
    cleaned = normalize_sorani_text(cleaned)
    cleaned = apply_glossary(cleaned)
    cleaned = apply_name_and_word_fixes(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _call_gemini_openai_compat(system: str, payload_json: str) -> str:
    body = {
        "model": MODEL,
        "max_tokens": 8192,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": payload_json},
        ],
    }
    endpoint = f"{GEMINI_BASE_URL}/chat/completions"
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {GEMINI_API_KEY}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return (((data.get("choices") or [{}])[0]).get("message") or {}).get("content") or ""


def _call_gemini_native(system: str, payload_json: str) -> str:
    body = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": payload_json}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 8192,
            "responseMimeType": "application/json",
        },
    }
    endpoint = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
        f"?key={GEMINI_API_KEY}"
    )
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    candidates = data.get("candidates") or []
    parts = (((candidates[0] if candidates else {}).get("content") or {}).get("parts")) or []
    return "".join(p.get("text", "") for p in parts if isinstance(p, dict))


def translate_gemini(lines: list[str]) -> list[str]:
    payload = {str(i): line for i, line in enumerate(lines)}
    payload_json = json.dumps(payload, ensure_ascii=False)
    system = (
        "Translate these movie subtitle lines into natural Central Kurdish (Sorani) "
        "in Arabic script. Do not censor. Keep tags like <i>. "
        "Always wrap every person name, city name and country name in “ ” "
        "(for example “شوان” or “تورکیا”), with any Kurdish suffix outside the quotes. "
        "Use this glossary where it fits: "
        + json.dumps(CUSTOM_GLOSSARY, ensure_ascii=False)
        + ". Reply with only a JSON object using exactly the same keys."
    )

    try:
        out = _call_gemini_openai_compat(system, payload_json)
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        if e.code in (400, 404):
            try:
                out = _call_gemini_native(system, payload_json)
            except urllib.error.HTTPError as e2:
                err_body2 = e2.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"Gemini HTTP {e2.code}: {err_body2}") from e2
        else:
            raise RuntimeError(f"Gemini HTTP {e.code}: {err_body}") from e

    try:
        parsed = json.loads(out[out.index("{") : out.rindex("}") + 1])
        return [str(parsed[key]) for key in payload]
    except (ValueError, KeyError, json.JSONDecodeError):
        if len(lines) == 1:
            return lines
        mid = len(lines) // 2
        return translate_gemini(lines[:mid]) + translate_gemini(lines[mid:])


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
        batch_translated = translate_gemini(to_translate_lines)
        for orig_idx, src_line, trans_line in zip(to_translate_indices, to_translate_lines, batch_translated):
            polished = polish_sorani_text(trans_line)
            with _CACHE_LOCK:
                _TRANSLATION_CACHE[src_line] = polished
            results.append((orig_idx, polished))

    return results


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Please send an .srt file to translate the sentences into Kurdish.")


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if ALLOWED_USER and update.effective_user.id != ALLOWED_USER:
        return
    doc = update.message.document
    if not doc or not (doc.file_name or "").lower().endswith(".srt"):
        await update.message.reply_text("Please send a valid .srt file.")
        return

    status_msg = await update.message.reply_text("Translating your .srt file (Gemini AI mode)...")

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
                            await status_msg.edit_text(f"Translating... {pct}% ({completed}/{total} lines)")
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
    print(f"Bot is running (Gemini AI: {MODEL} @ {GEMINI_BASE_URL})...")
    app.run_polling()


if __name__ == "__main__":
    main()
