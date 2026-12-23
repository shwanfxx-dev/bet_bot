import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "8718142315:AAGC6HJIohd61szN8LFzKSPH1rtz5-12iUg")
GEMINI_API_KEY = os.getenv(
    "GEMINI_API_KEY",
    "AQ.Ab8RN6JbhLH7uVwxnnZ2L13WlaOGcES0xsr9OMoIJcJDoytAVA",
)
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

CUSTOM_GLOSSARY = {
    "fuck": "نەفرەت",
    "fucking": "بە نەفرەت",
    "motherfucker": "بە نەفرەت بیت",
    "shit": "پووچەڵ",
    "bitch": "خوێڕی",
}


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


def apply_pre_glossary(text: str) -> str:
    result = text
    for eng_word, ku_word in CUSTOM_GLOSSARY.items():
        result = re.sub(rf"\b{re.escape(eng_word)}\b", ku_word, result, flags=re.IGNORECASE)
    return result


def call_gemini_generate_content(prompt: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    payload = {
        "system_instruction": {
            "parts": [{"text": "You translate SRT movie subtitles into natural Sorani Kurdish."}]
        },
        "contents": [
            {"role": "user", "parts": [{"text": prompt}]}
        ],
        "generationConfig": {"temperature": 0.3},
    }

    data = json.dumps(payload).encode("utf-8")

    # سەرەتا بە Authorization Bearer تاقی دەکاتەوە (بۆ auth keys وەک AQ....)
    headers_list = [
        {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {GEMINI_API_KEY}",
        },
        {
            "Content-Type": "application/json",
            "x-goog-api-key": GEMINI_API_KEY,
        },
    ]

    last_error = None
    for headers in headers_list:
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                candidates = body.get("candidates") or []
                if candidates:
                    parts = (candidates[0].get("content") or {}).get("parts") or []
                    return "".join(p.get("text", "") for p in parts).strip()
                return ""
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            last_error = RuntimeError(f"Gemini HTTP {e.code}: {err_body}")
            if e.code not in (401, 403):
                raise last_error
        except Exception as e:
            last_error = e

    raise last_error or RuntimeError("Gemini request failed")


def translate_batch_to_sorani(lines: list[str]) -> list[str]:
    glossary_text = "\n".join(f'- "{k}" => "{v}"' for k, v in CUSTOM_GLOSSARY.items())

    prompt = (
        "You are a professional movie subtitle translator into natural, idiomatic Central Kurdish (Sorani).\n"
        "Translate each numbered subtitle line below into Sorani Kurdish.\n\n"
        "Rules:\n"
        "1. Keep the exact number of lines and order.\n"
        "2. Keep tone natural for cinema/TV (not literal/robotic).\n"
        "3. Follow this custom glossary strictly whenever applicable:\n"
        f"{glossary_text}\n"
        "4. Do NOT add timestamps, explanations, or extra quotes.\n"
        "5. Return ONLY one translation per line in the format: INDEX|||TRANSLATION\n\n"
        "Lines:\n"
        + "\n".join(f"{i}|||{line}" for i, line in enumerate(lines))
    )

    output_text = call_gemini_generate_content(prompt)
    translated_map: dict[int, str] = {}

    for raw_line in output_text.splitlines():
        if "|||" in raw_line:
            idx_str, trans = raw_line.split("|||", 1)
            try:
                translated_map[int(idx_str.strip())] = trans.strip()
            except ValueError:
                continue

    return [translated_map.get(i, lines[i]) for i in range(len(lines))]


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Please send an .srt file to translate the sentences into Kurdish."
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

            batch_size = 25
            for start_idx in range(0, len(subtitles), batch_size):
                batch = subtitles[start_idx : start_idx + batch_size]
                prepared = [apply_pre_glossary(sub.content.replace("\n", " ")) for sub in batch]
                translated = translate_batch_to_sorani(prepared)

                for sub, ku_text in zip(batch, translated):
                    sub.content = ku_text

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


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    print(f"Telegram error: {context.error}")


def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_error_handler(error_handler)
    print("Bot is running with Gemini (urllib)...")
    app.run_polling()


if __name__ == "__main__":
    main()
