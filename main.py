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

BATCH_SIZE = int(os.getenv("SRT_BATCH_SIZE", "40"))
MAX_WORKERS = int(os.getenv("SRT_WORKERS", "8"))
SEP = "\n<<<SRT_SEP>>>\n"

# ===================== فەرهەنگی دەستەواژە و جنێو (سروشتی) =====================
# یەکەم جار دەستەواژە درێژەکان، پاشان وشە کورتەکان
CUSTOM_GLOSSARY = {
    # دەستەواژەی تەواو (گرنگترینەکان)
    "leave me alone": "وازم لێبهێنە",
    "leave him alone": "وازی لێبهێنە",
    "leave her alone": "وازی لێبهێنە",
    "get out of here": "لێرە دەربچۆ",
    "get out": "دەربچۆ",
    "go away": "بڕۆ",
    "come on": "وەرە",
    "come here": "وەرە ئێرە",
    "what the hell": "چییە بەخوا",
    "what the fuck": "چییە بەخوا",
    "who the hell": "کێیە بەخوا",
    "shut up": "بێدەنگ بە",
    "shut the fuck up": "بێدەنگ بە بەخوا",
    "i don't know": "نازانم",
    "i don't care": "بەلام نییە",
    "i love you": "خۆشم دەوێیت",
    "i hate you": "ڕقم لێتە",
    "i'm sorry": "ببورە",
    "forgive me": "لێم ببورە",
    "thank you": "سوپاس",
    "you're welcome": "سەربنێ",
    "good morning": "بەیانیت باش",
    "good night": "شەوت باش",
    "good luck": "بەختت باش بێت",
    "take care": "ئاگات لە خۆت بێت",
    "be careful": "ئاگادار بە",
    "help me": "یارمەتیم بدە",
    "kill him": "بیکوژە",
    "kill her": "بیکوژە",
    "i'll kill you": "دەتکوژم",
    "i'll kill him": "دەیکوژم",
    "i'll kill this bastard": "ئەم گەوادە دەکوژم",
    "this bastard": "ئەم گەوادە",
    "that bastard": "ئەو گەوادە",
    "you bastard": "گەوادی تۆ",
    "son of a bitch": "کوڕی قەحپە",
    "sons of bitches": "کوڕانی قەحپە",
    "motherfucker": "بە نەفرەت بیت",
    "motherfuckers": "بە نەفرەت بن",
    "you motherfucker": "بە نەفرەت بیت تۆ",
    "fucking": "بە نەفرەت",
    "fuck you": "بە نەفرەت بیت",
    "fuck off": "بڕۆ بە نەفرەت",
    "fuck": "نەفرەت",
    "the fuck": "بەخوا",
    "whore": "قەحپە",
    "slut": "سۆزانی",
    "bitch": "قەحپە",
    "bitches": "قەحپەکان",
    "bastard": "گەواد",
    "bastards": "گەوادەکان",
    "asshole": "قوونە",
    "assholes": "قوونەکان",
    "idiot": "گەمژە",
    "moron": "گەمژە",
    "dumbass": "کەری گەمژە",
    "stupid": "گەمژە",
    "shit": "پیسایی",
    "damn": "نەفرەت",
    "dammit": "نەفرەت",
    "goddamn": "بەخوا",
    "hell": "دۆزەخ",
    "crap": "پیسایی",
    "jerk": "گەمژە",
    "loser": "دۆڕاو",
    "coward": "ترسۆک",
    "liar": "دەرۆزن",
    "thief": "دز",
    "killer": "کوژەر",
    "murderer": "کوژەر",
}

# چاککردنی هەڵەی ح/هـ و ناوەکان
NAME_AND_WORD_FIXES = {
    "حولیا": "هولیا",
    "حوليا": "هولیا",
    "هوليا": "هولیا",
    "holya": "هولیا",
    "hulya": "هولیا",
}

# نموونەی دەستەواژەی سروشتی دوای وەرگێڕان (پۆست-پرۆسێس)
POST_PHRASE_FIXES = [
    # شێوازی سروشتی
    (r"واز\s*لە\s*من\s*بهێنە", "وازم لێبهێنە"),
    (r"واز\s*لێم\s*بهێنە", "وازم لێبهێنە"),
    (r"لە\s*من\s*دوور\s*بکەوە", "وازم لێبهێنە"),
    (r"من\s*تەنها\s*بهێڵە", "وازم لێبهێنە"),
    (r"بەجێم\s*بهێڵە", "وازم لێبهێنە"),
    (r"من\s*دەبێت\s*بیکوژم", "دەیکوژم"),
    (r"من\s*دەیکوژم", "دەیکوژم"),
    (r"ئەم\s*حەرامزادە", "ئەم گەوادە"),
    (r"ئەم\s*حەرامزادەیە", "ئەم گەوادە"),
    (r"ئەو\s*حەرامزادە", "ئەو گەوادە"),
    (r"کوڕی\s*قەحپە", "کوڕی قەحپە"),
    (r"بە\s*نەفرەت\s*بیت", "بە نەفرەت بیت"),
    (r"بێدەنگ\s*بە", "بێدەنگ بە"),
    (r"بۆ\s*چی", "بۆچی"),
    (r"لە\s*سەر", "لەسەر"),
    (r"لە\s*ناو", "لەناو"),
    (r"بە\s*هۆی", "بەهۆی"),
    (r"من\s*نازانم", "نازانم"),
    (r"من\s*نامەوێت", "نامەوێت"),
    (r"تۆ\s*نازانیت", "نازانیت"),
    (r"من\s*دەبێت", "دەبێت"),
    (r"تۆ\s*دەبێت", "دەبێت"),
    (r"ئەوەی\s*کە", "کە"),
    (r"گەرەک", "گەڕەک"),
    (r"گەرەکم", "گەڕەکەم"),
]

FORBIDDEN_PUNCT_PATTERN = re.compile(r"[.,!:;،؛؟?…\"']+")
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
    out = []
    for i, b in enumerate(blocks, start=1):
        out.append(f"{i}\n{b.timing}\n{b.content}")
    return "\n\n".join(out) + ("\n" if out else "")


def apply_glossary(text: str) -> str:
    """جێگرتنەوەی دەستەواژە و جنێوەکان (لە درێژەوە بۆ کورت)"""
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


def apply_post_phrase_fixes(text: str) -> str:
    """چاککردنی دەستەواژە دوای وەرگێڕان بۆ شێوازی سروشتی"""
    t = text
    for pat, rep in POST_PHRASE_FIXES:
        t = re.sub(pat, rep, t, flags=re.IGNORECASE)
    return t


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
        (r"\bمن نازانم\b", "نازانم"),
        (r"\bدەبێت بیکوژم\b", "دەیکوژم"),
        (r"\bدەبێت بیکوژیت\b", "دەیکوژیت"),
    ]
    for pat, rep in replacements:
        t = re.sub(pat, rep, t)

    # ڕ → ڕ لە کۆتایی وشە
    t = re.sub(r"\b([ئ-ی]+)(ر)م\b", r"\1ڕم", t)
    t = apply_name_and_word_fixes(t)
    return t


def polish_sorani_text(text: str) -> str:
    """پاککردنەوە و جوانکردنی دەقی کوردی"""
    # یەکەم جار فەرهەنگ
    t = apply_glossary(text)
    t = apply_name_and_word_fixes(t)

    # لابردنی خاڵبەندی زیادە (بۆ ژێرنووس باشترە)
    t = FORBIDDEN_PUNCT_PATTERN.sub(" ", t)
    t = t.replace('"', "").replace("'", "").replace("«", "").replace("»", "")

    # نۆرمالایز
    t = normalize_sorani_text(t)

    # جارێکی تر فەرهەنگ + چاککردنی دەستەواژە
    t = apply_glossary(t)
    t = apply_post_phrase_fixes(t)
    t = apply_name_and_word_fixes(t)

    # پاککردنەوەی بۆشایی زیادە
    t = re.sub(r"\s+", " ", t).strip()
    return t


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
    params = urllib.parse.urlencode({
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

        # ئەگەر پێشتر کوردی بوو، تەنها جوانی بکە
        if re.search(r"[\u0600-\u06FF]", clean_line):
            results.append((orig_idx, polish_sorani_text(clean_line)))
            continue

        # یەکەم جار فەرهەنگ جێبەجێ بکە (پێش وەرگێڕان)
        pre_glossed = apply_glossary(clean_line)

        # ئەگەر دوای فەرهەنگ تەواو کوردی بوو، چیتر مەینێرە بۆ گووگڵ
        if re.search(r"[\u0600-\u06FF]", pre_glossed) and not re.search(r"[a-zA-Z]", pre_glossed):
            polished = polish_sorani_text(pre_glossed)
            with _CACHE_LOCK:
                _TRANSLATION_CACHE[clean_line] = polished
            results.append((orig_idx, polished))
            continue

        with _CACHE_LOCK:
            cached = _TRANSLATION_CACHE.get(clean_line)

        if cached is not None:
            results.append((orig_idx, cached))
        else:
            to_translate_indices.append(orig_idx)
            # ئەگەر فەرهەنگ بەشێکی گۆڕی، ئەوەی ماوەتەوە بنێرە
            to_translate_lines.append(pre_glossed if pre_glossed != clean_line else clean_line)

    if to_translate_lines:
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
            # جوانکردن دوای وەرگێڕان
            polished = polish_sorani_text(trans_line)
            with _CACHE_LOCK:
                _TRANSLATION_CACHE[src_line] = polished
            results.append((orig_idx, polished))

    return results


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "سڵاو! 👋\n\n"
        "فایلێکی `.srt` بنێرە تا ژێرنووسەکەت بکەم بە **کوردی سۆرانی** بە شێوەیەکی سروشتی.\n\n"
        "جنێو و دەستەواژەکانیش بە شێوازی کوردی جوان وەردەگێڕم."
    )


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    if not doc or not (doc.file_name or "").lower().endswith(".srt"):
        await update.message.reply_text("تکایە فایلێکی دروستی `.srt` بنێرە.")
        return

    status_msg = await update.message.reply_text("⏳ خەریکی وەرگێڕانم... تکایە چاوەڕوان بە.")

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = os.path.join(tmp_dir, doc.file_name)
            output_path = os.path.join(tmp_dir, f"sorani_{doc.file_name}")

            tg_file = await doc.get_file()
            await tg_file.download_to_drive(input_path)

            with open(input_path, "r", encoding="utf-8-sig", errors="replace") as f:
                subtitles = parse_srt(f.read())

            if not subtitles:
                await status_msg.edit_text("نەتوانرا هیچ ژێرنووسێک لەم فایلە بخوێنرێتەوە.")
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
                                f"خەریکی وەرگێڕانم... {pct}% ({completed}/{total} ڕستە)"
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
                    caption=f"✅ تەواو بوو! {total} ڕستە کرا بە کوردی سۆرانی.",
                )

        try:
            await status_msg.delete()
        except Exception:
            pass

    except Exception as e:
        await status_msg.edit_text(f"هەڵە ڕوویدا: {e}")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    print(f"Telegram error: {context.error}")


def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_error_handler(error_handler)
    print("بۆتەکە کار دەکات (وەرگێڕانی خێرا و سروشتی)...")
    app.run_polling()


if __name__ == "__main__":
    main()
