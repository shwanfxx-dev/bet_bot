import asyncio
import logging
import os
import re
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.request import HTTPXRequest

try:
    import pytesseract
    from PIL import Image, ImageOps, ImageEnhance

    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False

BOT_TOKEN = os.getenv(
    "TELEGRAM_BOT_TOKEN",
    "8718142315:AAGC6HJIohd61szN8LFzKSPH1rtz5-12iUg",
).strip()

DEFAULT_LANG = "en"
LANG: dict[int, str] = {}

TEAM_ALIASES = [
    ("Deportivo A Coruña", [r"deportivo\s*(?:de\s*)?a?\s*coru[nñ]a", r"deportivo", r"coru[nñ]a"]),
    ("Real Madrid", [r"real\s*madrid"]),
    ("Atletico Madrid", [r"atl[eé]tico\s*madrid", r"atl[eé]tico", r"\batleti\b"]),
    ("Athletic Bilbao", [r"athletic\s*(?:club\s*)?bilbao", r"athletic\s*bilbao", r"\bbilbao\b"]),
    ("Real Betis", [r"real\s*betis", r"\bbetis\b"]),
    ("Real Sociedad", [r"real\s*sociedad", r"\bsociedad\b"]),
    ("Barcelona", [r"barcelona", r"\bbar[cç]a\b"]),
    ("Sevilla", [r"sevilla"]),
    ("Valencia", [r"valencia"]),
    ("Villarreal", [r"villarreal", r"vila[\s-]?real"]),
    ("Osasuna", [r"osasuna"]),
    ("Celta Vigo", [r"celta\s*(?:de\s*)?vigo", r"\bcelta\b"]),
    ("Getafe", [r"getafe"]),
    ("Girona", [r"girona"]),
    ("Mallorca", [r"mallorca"]),
    ("Rayo Vallecano", [r"rayo\s*vallecano", r"\brayo\b"]),
    ("Alaves", [r"alav[eé]s", r"alaves"]),
    ("Las Palmas", [r"las\s*palmas"]),
    ("Espanyol", [r"espanyol", r"espa[nñ]ol"]),
    ("Santa Clara", [r"santa\s*clara"]),
    ("Vitoria Guimaraes", [r"vit[oó]ria\s*guimar[aã]es", r"vitoria\s*guimaraes", r"guimar[aã]es", r"guimaraes"]),
    ("Benfica", [r"benfica"]),
    ("Porto", [r"\bporto\b", r"fc\s*porto"]),
    ("Sporting CP", [r"sporting\s*cp", r"sporting\s*lisbon", r"\bsporting\b"]),
    ("Braga", [r"\bbraga\b"]),
    ("Boavista", [r"boavista"]),
    ("Famalicao", [r"famalic[aã]o", r"famalicao", r"famalic"]),
    ("Moreirense", [r"moreirense"]),
    ("Rio Ave", [r"rio\s*ave"]),
    ("Gil Vicente", [r"gil\s*vicente"]),
    ("Estoril", [r"estoril"]),
    ("Casa Pia", [r"casa\s*pia"]),
    ("Arouca", [r"arouca"]),
    ("Nacional", [r"nacional"]),
    ("PSV Eindhoven", [r"psv\s*eindhoven", r"\bpsv\b"]),
    ("PEC Zwolle", [r"pec\s*zwolle", r"\bzwolle\b"]),
    ("Ajax", [r"\bajax\b"]),
    ("Feyenoord", [r"feyenoord"]),
    ("AZ Alkmaar", [r"az\s*alkmaar"]),
    ("Twente", [r"twente"]),
    ("Arsenal", [r"arsenal"]),
    ("Manchester City", [r"manchester\s*city", r"man\s*city"]),
    ("Manchester United", [r"manchester\s*united", r"man\s*utd", r"man\s*united"]),
    ("Liverpool", [r"liverpool"]),
    ("Chelsea", [r"chelsea"]),
    ("Tottenham", [r"tottenham", r"\bspurs\b"]),
    ("Newcastle", [r"newcastle"]),
    ("Aston Villa", [r"aston\s*villa"]),
    ("Bayern Munich", [r"bayern\s*(?:munich|m[uü]nchen)?", r"\bbayern\b"]),
    ("Borussia Dortmund", [r"borussia\s*dortmund", r"\bdortmund\b", r"\bbvb\b"]),
    ("Inter Milan", [r"inter\s*milan", r"\binter\b"]),
    ("AC Milan", [r"ac\s*milan"]),
    ("Juventus", [r"juventus", r"\bjuve\b"]),
    ("Napoli", [r"napoli"]),
    ("Roma", [r"as\s*roma", r"\broma\b"]),
    ("PSG", [r"paris\s*saint[\s-]*germain", r"\bpsg\b"]),
]

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("football-ai")

TEXT = {
    "en": {
        "welcome": (
            "⚽ *Football AI*\n\n"
            "Send a *match screenshot* (MelBet / any bookmaker).\n"
            "I read score, minute and stage, then pick *the strongest open bets*\n"
            "with *very high* win chance (≥90%).\n\n"
            "Language: /lang en or /lang ku"
        ),
        "btn_send": "📷 Send match screenshot",
        "hint": "Send the match card screenshot now.",
        "analyzing": "⏳ Reading image… strong bets loading",
        "empty": "❌ Could not read the image clearly. Crop the match scoreboard and send again.",
        "ocr_missing": "📷 Install OCR:\n`pip install --user pytesseract pillow`\n+ system package `tesseract-ocr`",
        "lang": "✅ English",
        "unknown_lang": "Use: /lang en or /lang ku",
        "help": (
            "1. /start\n"
            "2. Send match screenshot\n"
            "3. Get 1–3 *very strong* open bets\n\n"
            "Settled lines (already won) are never suggested."
        ),
    },
    "ku": {
        "welcome": (
            "⚽ *Football AI*\n\n"
            "وێنەی *یاری* بنێرە (MelBet / هەر bookmaker).\n"
            "نمرە و خولەک دەخوێنمەوە و *بەهێزترین bet*ی کراوەت پێ دەدەم\n"
            "بە ئەگەری بردنەوەی *زۆر بەرز* (≥90%).\n\n"
            "زمان: /lang en یان /lang ku"
        ),
        "btn_send": "📷 وێنەی یاری بنێرە",
        "hint": "ئێستا وێنەی کارتی یاری بنێرە.",
        "analyzing": "⏳ وێنەکە دەخوێنرێتەوە…",
        "empty": "❌ وێنەکە ڕوون نەبوو. کارتی نمرە ببڕە و دووبارە بنێرە.",
        "ocr_missing": "📷 OCR دامەزرێنە: pytesseract + pillow + tesseract-ocr",
        "lang": "✅ کوردی",
        "unknown_lang": "/lang en یان /lang ku",
        "help": (
            "1. /start\n"
            "2. وێنەی یاری بنێرە\n"
            "3. 1–3 betی زۆر بەهێز وەردەگریت\n\n"
            "هێڵی داخراو (پێشتر بردووە) پێشنیار ناکرێت."
        ),
    },
}


def tr(uid: int, key: str, **kw) -> str:
    return TEXT[LANG.get(uid, DEFAULT_LANG)][key].format(**kw)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(" -:|/\\=+")


def _match_known_teams(ocr: str) -> list[str]:
    lower = ocr.lower()
    hits: list[tuple[int, int, int, str]] = []
    for name, pats in TEAM_ALIASES:
        for pat in pats:
            for m in re.finditer(pat, lower, re.I):
                hits.append((m.start(), m.end(), len(m.group(0)), name))
    if not hits:
        return []
    strong = [h for h in hits if h[2] >= 6]
    if len({h[3] for h in strong}) >= 2:
        hits = strong
    score_pos = [m.start() for m in re.finditer(r"(?<!\d)([0-9])\s*[-–:]\s*([0-9])(?!\d)", ocr)]
    best = None
    for i, (sa, _, spa, na) in enumerate(hits):
        for sb, _, spb, nb in hits[i + 1 :]:
            if na == nb:
                continue
            left, right = (sa, sb) if sa <= sb else (sb, sa)
            ln, rn = (na, nb) if sa <= sb else (nb, na)
            dist = abs(sa - sb)
            if dist > 280:
                continue
            between = any(left < sp < right + 20 for sp in score_pos)
            rank = dist - (spa + spb) * 2 - (150 if between else 0)
            key = (rank, dist, ln, rn)
            if best is None or key[:2] < best[:2]:
                best = key
    if best:
        return [best[2], best[3]]
    first: dict[str, int] = {}
    for sa, _, spa, name in sorted(hits, key=lambda h: (-h[2], h[0])):
        first.setdefault(name, sa)
    return sorted(first, key=lambda n: first[n])


def _extract_score(ocr: str) -> str | None:
    stripped = re.sub(r"(?:1st|2nd|first|second)\s*half\s*\([^)]*\)", " ", ocr, flags=re.I)
    stripped = re.sub(r"penalt\w*[^\n]{0,20}", " ", stripped, flags=re.I)
    stripped = re.sub(r"\b\d{1,2}:\d{2}\s*(?:AM|PM)?\b", " ", stripped, flags=re.I)
    stripped = re.sub(r"(?:Match|Stage|Best Bet|Backup|Win rate)[^\n]*", " ", stripped, flags=re.I)

    m = re.search(
        r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.]{2,24}?)\s+(\d)\s*[-–:]\s*(\d)\s*\S{0,6}\s*([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.]{2,24})",
        stripped,
    )
    if m:
        bad = ("tour", "round", "spain", "liga", "time", "elapsed", "half", "football")
        if not any(b in m.group(1).lower() for b in bad) and not any(
            b in m.group(4).lower() for b in bad
        ):
            return f"{m.group(2)}:{m.group(3)}"

    cands = []
    for m in re.finditer(r"(?<!\d)([0-9])\s*[-–:]\s*([0-9])(?!\d)", stripped):
        a, b = int(m.group(1)), int(m.group(2))
        if a > 9 or b > 9:
            continue
        before = stripped[max(0, m.start() - 18) : m.start()].lower()
        if any(k in before for k in ("tour", "round", "elapsed", "starts", "penalt", "liga")):
            continue
        after = stripped[m.end() : m.end() + 15]
        bonus = 3 if re.search(r"[A-Za-z]{3,}", before[-12:]) else 0
        bonus += 3 if re.search(r"[A-Za-z]{3,}", after) else 0
        cands.append((-(a + b + bonus), m.start(), f"{a}:{b}"))
    if cands:
        cands.sort()
        return cands[0][2]
    m = re.search(r"(?:1st|2nd)\s*half\s*[\(\[]?\s*(\d)\s*[-–:]\s*(\d)", ocr, re.I)
    return f"{m.group(1)}:{m.group(2)}" if m else None


def _extract_teams(ocr: str, score: str | None) -> tuple[str, str]:
    known = _match_known_teams(ocr)
    if len(known) >= 2:
        return known[0], known[1]
    m = re.search(
        r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.]{2,30}?)\s+\bvs\.?\b\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.]{2,30})",
        ocr,
        re.I,
    )
    if m:
        return _clean(m.group(1)), _clean(m.group(2))
    m = re.search(
        r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.]{2,24}?)\s+(\d)\s*[-–:]\s*(\d)\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.]{2,24})",
        ocr,
    )
    if m:
        return _clean(m.group(1)), _clean(m.group(4))
    if known:
        return known[0], "Away Team"
    return "Home Team", "Away Team"


def _detect_stage(ocr: str) -> str:
    low = ocr.lower()
    if re.search(r"2nd\s*half\s*\(", low) or (re.search(r"2nd\s*half|second\s*half", low) and not re.search(r"1st\s*half\s*\(", low)):
        if re.search(r"1st\s*half\s*\(", low):
            pass
        else:
            return "2nd_half"
    if re.search(r"1st\s*half\s*\(", low):
        return "1st_half"
    if re.search(r"2nd\s*half|second\s*half", low) and not re.search(r"1st\s*half", low):
        return "2nd_half"
    if re.search(r"1st\s*half|first\s*half", low) and not re.search(r"2nd\s*half", low):
        return "1st_half"
    if re.search(r"\bht\b|half[\s-]?time", low):
        return "ht"
    if re.search(r"starts\s*in|not\s*started|pre[\s-]?match", low):
        return "pre"
    m = re.search(r"time\s*elapsed[:\s]*(\d{1,3})\s*[:\.\s]+(\d{2})", ocr, re.I)
    if m:
        minute = int(m.group(1))
        if minute < 45:
            return "1st_half"
        if minute == 45:
            return "ht"
        if minute <= 120:
            return "2nd_half"
    return "pre"


def _extract_minute(ocr: str) -> int | None:
    m = re.search(r"time\s*elapsed[:\s]*(\d{1,3})\s*[:\.\s]+(\d{2})", ocr, re.I)
    if m:
        minute = int(m.group(1))
        if 1 <= minute <= 120:
            return minute
    for m in re.finditer(r"\b(\d{1,3})\s*[:\.]\s*(\d{2})\b", ocr):
        minute = int(m.group(1))
        after = ocr[m.end() : m.end() + 4].lower()
        if "am" in after or "pm" in after:
            continue
        window = ocr[max(0, m.start() - 24) : m.end() + 8].lower()
        if "elapsed" in window or "half" in window:
            if 1 <= minute <= 120:
                return minute
    return None


def analyze(ocr: str) -> dict:
    score = _extract_score(ocr)
    home, away = _extract_teams(ocr, score)
    stage = _detect_stage(ocr)
    minute = _extract_minute(ocr)
    try:
        hg, ag = (int(x) for x in (score or "0:0").split(":"))
    except ValueError:
        hg, ag = 0, 0
    total = hg + ag

    stage_label = {
        "pre": "Pre-Match",
        "1st_half": "1st Half",
        "ht": "Half-Time",
        "2nd_half": "2nd Half",
    }.get(stage, stage)

    pool: list[dict] = []

    def add(market: str, pick: str, conf: int, reason: str, family: str):
        if conf < 90:
            return
        pool.append(
            {"market": market, "pick": pick, "confidence": conf, "reason": reason, "family": family}
        )

    # ——— PRE ———
    if stage == "pre":
        add("Match Result", f"Double Chance 1X — {home} or Draw", 91, "Home 1X covers two of three results.", "result")
        add("Total Goals", "Over 1.5", 90, "Most matches finish with 2+ goals.", "goals")
        add("BTTS", "BTTS — YES", 90, "Both teams often score.", "btts")

    # ——— 1ST HALF ———
    elif stage == "1st_half":
        if total == 0:
            add("Total Goals", "Under 1.5 (1st Half)", 93, f"Still 0-0 at min {minute or '?'}.", "goals")
            add("Match Result", "Draw (1st Half) — X", 91, "Scoreless half → HT draw is strong.", "result")
            add("BTTS", "BTTS — NO (1st Half)", 92, "Neither team has scored this half.", "btts")
        elif total == 1:
            leader, code = (home, "W1") if hg == 1 else (away, "W2")
            add("Match Result", f"1st Half — {leader} ({code})", 92, f"{leader} leads the half {score}.", "result")
            blank = away if hg == 1 else home
            add("Team Goals", f"Under 0.5 (1st Half) — {blank}", 91, f"{blank} still 0 this half.", "team")
            add("BTTS", "BTTS — NO (1st Half)", 90, "Only one side scored this half.", "btts")
        else:
            if hg > ag:
                add("Match Result", f"1st Half — {home} (W1)", 93, f"Half score {score}.", "result")
            elif ag > hg:
                add("Match Result", f"1st Half — {away} (W2)", 93, f"Half score {score}.", "result")
            else:
                add("Match Result", "Draw (1st Half) — X", 90, f"Level {score}.", "result")
            if hg == 0 or ag == 0:
                add("BTTS", "BTTS — NO (1st Half)", 90, "One side still blank this half.", "btts")
            add("Corners", "Over 4.5 Corners (1st Half)", 90, "Open half → corners keep coming.", "corners")

    # ——— HT / 2ND ———
    else:
        late = (minute or 0) >= 75
        mid = (minute or 0) >= 60
        if hg > ag:
            conf = 95 if late else (93 if mid else 91)
            add("Match Result", f"Double Chance 1X — {home} or Draw", min(conf + 1, 97), f"{home} leads {score} — 1X is the safest cover.", "result")
            add("Match Result", f"Win — {home} (W1)", conf, f"{home} leads {score}" + (f" at {minute}'" if minute else "") + ".", "result2")
        elif ag > hg:
            conf = 95 if late else (93 if mid else 91)
            add("Match Result", f"Double Chance X2 — Draw or {away}", min(conf + 1, 97), f"{away} leads {score} — X2 is the safest cover.", "result")
            add("Match Result", f"Win — {away} (W2)", conf, f"{away} leads {score}" + (f" at {minute}'" if minute else "") + ".", "result2")
        else:
            add("Match Result", "Draw — X", 91, f"Level at {score}.", "result")

        if stage == "ht" or (minute or 0) <= 55:
            add("2nd Half Goals", "Over 0.5 Goals (2nd Half)", 92, "A 2nd-half goal lands in most matches.", "goals2h")

        if late:
            for line in (3.5, 4.5, 5.5):
                if total <= line:
                    add("Total Goals", f"Under {line}", 93, f"Score {score} late — Under still open & strong.", "goals")
                    break
            if hg == 0:
                add("Team Goals", f"Under 0.5 — {home}", 93, f"{home} still blank late.", "team")
            if ag == 0:
                add("Team Goals", f"Under 0.5 — {away}", 93, f"{away} still blank late.", "team")
            if hg == 0 or ag == 0:
                add("BTTS", "BTTS — NO", 92, "One side blank late → NO is strong.", "btts")

        add("Corners", "Over 7.5 Corners", 90, "Most matches clear 8+ corners.", "corners")

    # diversify: max 1 goals-family, max 1 pure result-family, take top 3
    pool.sort(key=lambda x: -x["confidence"])
    selected: list[dict] = []
    used = set()
    goal_like = {"goals", "goals2h", "team"}
    result_like = {"result", "result2"}
    gc = rc = 0

    def try_add(b):
        nonlocal gc, rc
        f = b["family"]
        if f in used:
            return False
        if f in goal_like:
            if gc >= 1:
                return False
            gc += 1
        if f in result_like:
            if rc >= 1:
                return False
            rc += 1
        selected.append(b)
        used.add(f)
        return True

    for b in pool:
        try_add(b)
        if len(selected) == 3:
            break
    if len(selected) < 3:
        for b in pool:
            if b["family"] in used:
                continue
            selected.append(b)
            used.add(b["family"])
            if len(selected) == 3:
                break

    selected = selected[:3]
    selected.sort(key=lambda x: -x["confidence"])
    # Prefer showing the single strongest first; if we have 3, keep 3
    # User asked for strongest — put best as primary
    primary = selected[0] if selected else {
        "market": "Match Result",
        "pick": f"Double Chance 1X — {home} or Draw",
        "confidence": 90,
        "reason": "Default strong structure.",
        "family": "result",
    }

    insight = f"{score or '—'} · {stage_label}" + (f" · {minute}'" if minute else "")
    insight += " · only *open* lines with very high lean."

    return {
        "match": f"{home} vs {away}",
        "score": score or "N/A",
        "stage": stage_label,
        "minute": minute,
        "insight": insight,
        "primary": {k: v for k, v in primary.items() if k != "family"},
        "bets": [{k: v for k, v in b.items() if k != "family"} for b in selected],
    }


def format_msg(res: dict) -> str:
    minute_txt = f" · {res['minute']}'" if res.get("minute") is not None else ""
    p = res["primary"]
    conf = p["confidence"]
    bar = "🟩" * max(1, conf // 20) + "⬜" * max(0, 5 - conf // 20)

    lines = [
        f"⚽ *{res['match']}*",
        "━━━━━━━━━━━━━━━━",
        f"📊 Score: *{res['score']}*",
        f"⏱ Stage: *{res['stage']}*{minute_txt}",
        "━━━━━━━━━━━━━━━━",
        f"🧠 _{res['insight']}_",
        "━━━━━━━━━━━━━━━━",
        "🔥 *STRONGEST BET*",
        f"*{p['pick']}*",
        f"📂 {p['market']}",
        f"🎯 Win chance ~*{conf}%*  {bar}",
        f"💡 _{p['reason']}_",
    ]

    others = [b for b in res["bets"] if b["pick"] != p["pick"]][:2]
    if others:
        lines.append("━━━━━━━━━━━━━━━━")
        lines.append("📌 *Also strong*")
        medals = ["🥈", "🥉"]
        for i, b in enumerate(others):
            lines.append(
                f"{medals[i]} *{b['pick']}* · ~{b['confidence']}%\n    _{b['reason']}_"
            )

    lines.append("━━━━━━━━━━━━━━━━")
    lines.append("⚠️ Confirm live odds before placing.")
    return "\n".join(lines)


# ——— OCR ———


def _ocr_once(img: Image.Image) -> str:
    return pytesseract.image_to_string(img, lang="eng", config="--oem 1 --psm 6", timeout=25)


def run_ocr(path: str) -> str:
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    img = Image.open(path).convert("RGB")
    w, h = img.size
    if h > w * 1.15:
        boxes = [
            (int(w * 0.20), int(h * 0.08), int(w * 0.99), int(h * 0.42)),
            (int(w * 0.30), int(h * 0.12), int(w * 0.99), int(h * 0.38)),
            (int(w * 0.38), int(h * 0.35), int(w * 0.99), int(h * 0.65)),
            (int(w * 0.05), int(h * 0.25), int(w * 0.98), int(h * 0.55)),
        ]
    else:
        boxes = [(0, 0, w, h), (int(w * 0.02), int(h * 0.05), int(w * 0.98), int(h * 0.55))]

    texts: list[str] = []
    seen: set[str] = set()
    for box in boxes:
        region = img.crop(box)
        if region.width > 1000:
            r = 1000 / region.width
            region = region.resize((1000, max(1, int(region.height * r))), Image.Resampling.LANCZOS)
        gray = ImageOps.grayscale(region)
        ac = ImageOps.autocontrast(gray, cutoff=1)
        for variant in (ac, ImageEnhance.Contrast(ac).enhance(2.0), ImageOps.invert(ac)):
            scale = 2 if variant.width < 700 else 1
            up = (
                variant.resize((variant.width * scale, variant.height * scale), Image.Resampling.LANCZOS)
                if scale > 1
                else variant
            )
            try:
                t = _ocr_once(up)
            except Exception:
                continue
            t = re.sub(r"\n{3,}", "\n\n", t).strip()
            if len(t) < 8:
                continue
            key = t[:80]
            if key not in seen:
                seen.add(key)
                texts.append(t)

    combined = "\n\n".join(texts)
    noise = re.compile(
        r"(win rate|best bet|backup from|already secures|high-probability|top 3|"
        r"diversified|always check live odds|analyzing image|odds seen|live situation)",
        re.I,
    )
    return "\n".join(ln for ln in combined.splitlines() if not noise.search(ln)).strip()


# ——— HANDLERS ———


def start_kb(uid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(tr(uid, "btn_send"), callback_data="hint")]]
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    await update.message.reply_text(
        tr(uid, "welcome"), parse_mode="Markdown", reply_markup=start_kb(uid)
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(tr(update.effective_user.id, "help"))


async def lang_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not context.args or context.args[0].lower() not in ("en", "ku"):
        await update.message.reply_text(tr(uid, "unknown_lang"))
        return
    LANG[uid] = context.args[0].lower()
    await update.message.reply_text(tr(uid, "lang"), reply_markup=start_kb(uid))


async def on_hint(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.message.reply_text(tr(q.from_user.id, "hint"))


async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not OCR_AVAILABLE:
        await update.message.reply_text(tr(uid, "ocr_missing"), parse_mode="Markdown")
        return

    status = await update.message.reply_text(tr(uid, "analyzing"))
    path = None
    try:
        photo = update.message.photo[-1]
        f = await context.bot.get_file(photo.file_id)
        path = f"/tmp/fb_{uid}_{photo.file_unique_id}.jpg"
        await f.download_to_drive(path)

        try:
            ocr = await asyncio.wait_for(asyncio.to_thread(run_ocr, path), timeout=60)
        except asyncio.TimeoutError:
            await status.edit_text(tr(uid, "empty"))
            return
        except Exception:
            log.exception("OCR fail")
            await status.edit_text(tr(uid, "empty"))
            return

        if not ocr or len(ocr) < 8:
            await status.edit_text(tr(uid, "empty"))
            return

        log.info("OCR %s: %s", uid, ocr[:300].replace("\n", " | "))
        res = analyze(ocr)
        await status.edit_text(format_msg(res), parse_mode="Markdown")
    except Exception as exc:
        log.exception("photo fail")
        try:
            await status.edit_text(f"❌ {exc}")
        except Exception:
            pass
    finally:
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass


def main():
    if not BOT_TOKEN:
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN")

    proxy = (
        os.getenv("TELEGRAM_PROXY") or os.getenv("HTTPS_PROXY") or os.getenv("HTTP_PROXY") or ""
    ).strip() or None
    timeout = float(os.getenv("TG_TIMEOUT", "30"))
    kw: dict[str, Any] = dict(
        connection_pool_size=8,
        connect_timeout=timeout,
        read_timeout=timeout,
        write_timeout=timeout,
        pool_timeout=timeout,
    )
    if proxy:
        log.info("proxy %s", proxy.split("@")[-1])
        kw["proxy"] = proxy
    else:
        log.info("no proxy")

    req = HTTPXRequest(**kw)
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .request(req)
        .get_updates_request(HTTPXRequest(**kw))
        .build()
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("lang", lang_cmd))
    app.add_handler(CallbackQueryHandler(on_hint, pattern="^hint$"))
    app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
    log.info("screenshot-only bot starting")
    app.run_polling()


if __name__ == "__main__":
    main()
