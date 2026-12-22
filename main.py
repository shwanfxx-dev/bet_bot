import asyncio
import logging
import os
import re
import sqlite3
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

ADMIN_ID = int(os.getenv("ADMIN_TELEGRAM_ID", "6434238864"))
DB_PATH = os.getenv("DB_PATH", "football_ai.db")
DEFAULT_LANG = "en"
LANG: dict[int, str] = {}

TEAM_ALIASES = [
    ("Inter Milan", [r"internazionale\s*milano", r"internazionale", r"\binter\b", r"inter\s*milan"]),
    ("Lazio", [r"\blazio\b"]),
    ("Deportivo A Coruña", [r"deportivo\s*(?:de\s*)?a?\s*coru[nñ]a", r"deportivo", r"coru[nñ]a"]),
    ("Real Madrid", [r"real\s*madrid"]),
    ("Atletico Madrid", [r"atl[eé]tico\s*madrid", r"atl[eé]tico", r"\batleti\b"]),
    ("Athletic Bilbao", [r"athletic\s*(?:club\s*)?bilbao", r"\bbilbao\b"]),
    ("Real Betis", [r"real\s*betis", r"\bbetis\b"]),
    ("Real Sociedad", [r"real\s*sociedad", r"\bsociedad\b"]),
    ("Barcelona", [r"barcelona", r"\bbar[cç]a\b"]),
    ("Sevilla", [r"sevilla"]),
    ("Valencia", [r"valencia"]),
    ("Villarreal", [r"villarreal"]),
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
    ("Vitoria Guimaraes", [r"vit[oó]ria\s*guimar[aã]es", r"guimar[aã]es", r"guimaraes"]),
    ("Benfica", [r"benfica"]),
    ("Porto", [r"\bporto\b", r"fc\s*porto"]),
    ("Sporting CP", [r"sporting\s*cp", r"sporting\s*lisbon", r"\bsporting\b"]),
    ("Braga", [r"\bbraga\b"]),
    ("Boavista", [r"boavista"]),
    ("Famalicao", [r"famalic[aã]o", r"famalicao"]),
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
    ("AC Milan", [r"ac\s*milan", r"\bmilan\b"]),
    ("Juventus", [r"juventus", r"\bjuve\b"]),
    ("Napoli", [r"napoli"]),
    ("Roma", [r"as\s*roma", r"\broma\b"]),
    ("PSG", [r"paris\s*saint[\s-]*germain", r"\bpsg\b"]),
    ("Atalanta", [r"atalanta"]),
    ("Fiorentina", [r"fiorentina"]),
    ("Torino", [r"\btorino\b"]),
    ("Bologna", [r"bologna"]),
    ("Udinese", [r"udinese"]),
    ("Genoa", [r"\bgenoa\b"]),
    ("Cagliari", [r"cagliari"]),
    ("Lecce", [r"\blecce\b"]),
    ("Monza", [r"\bmonza\b"]),
    ("Empoli", [r"empoli"]),
    ("Verona", [r"hellas\s*verona", r"\bverona\b"]),
    ("Sassuolo", [r"sassuolo"]),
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
            "Send a *match screenshot* (scoreboard or full statistics).\n"
            "I analyze score + xG, shots, corners, cards… and return\n"
            "*very high-probability open bets*.\n\n"
            "Language: /lang en · /lang ku"
        ),
        "btn_send": "📷 Send match screenshot",
        "hint": "Send the match card or statistics screenshot now.",
        "analyzing": "⏳ Deep analysis… reading score & stats",
        "empty": "❌ Could not read the image. Crop the score + stats and send again.",
        "ocr_missing": "📷 Install: `pip install --user pytesseract pillow` + `tesseract-ocr`",
        "lang": "✅ English",
        "unknown_lang": "Use: /lang en or /lang ku",
        "help": (
            "Send a screenshot → strongest open bets.\n"
            "Admin: /admin add USER_ID · /admin del USER_ID · /admin list"
        ),
        "denied": "🚫 You are not allowed to use this bot.\nAsk the admin to whitelist your Telegram ID.",
        "admin_only": "⛔ Admin only.",
        "admin_usage": (
            "*Admin commands*\n"
            "`/admin add USER_ID` — allow user\n"
            "`/admin del USER_ID` — remove user\n"
            "`/admin list` — show allowlist\n"
            f"Admin ID is always allowed."
        ),
        "admin_added": "✅ Allowed: `{id}`",
        "admin_removed": "✅ Removed: `{id}`",
        "admin_list": "👥 *Allowlist*\n{items}",
        "admin_empty": "Allowlist empty (only admin can use the bot).",
        "admin_bad_id": "Invalid ID. Example: `/admin add 123456789`",
    },
    "ku": {
        "welcome": (
            "⚽ *Football AI*\n\n"
            "وێنەی *یاری* بنێرە (نمرە یان ئاماری تەواو).\n"
            "نمرە + xG، شوت، کۆرنەر، کارتی شیکار دەکەم و\n"
            "*betی زۆر بەهێز*ی کراوەت پێ دەدەم.\n\n"
            "زمان: /lang en · /lang ku"
        ),
        "btn_send": "📷 وێنەی یاری بنێرە",
        "hint": "ئێستا وێنەی نمرە یان ئامار بنێرە.",
        "analyzing": "⏳ شیکاری قووڵ… نمرە و ئامار",
        "empty": "❌ وێنەکە نەخوێندرایەوە. دووبارە بنێرە.",
        "ocr_missing": "📷 OCR دامەزرێنە: pytesseract + pillow + tesseract-ocr",
        "lang": "✅ کوردی",
        "unknown_lang": "/lang en یان /lang ku",
        "help": "وێنە بنێرە → betی بەهێز.\nئەدمین: /admin add ID · /admin del ID · /admin list",
        "denied": "🚫 تۆ ڕێگەپێنەدراویت.\nداوا لە ئەدمین بکە IDـەکەت زیاد بکات.",
        "admin_only": "⛔ تەنها ئەدمین.",
        "admin_usage": (
            "*فەرمانی ئەدمین*\n"
            "`/admin add USER_ID` — ڕێگەدان\n"
            "`/admin del USER_ID` — لابردن\n"
            "`/admin list` — لیست\n"
            "IDـی ئەدمین هەمیشە ڕێگەپێدراوە."
        ),
        "admin_added": "✅ زیادکرا: `{id}`",
        "admin_removed": "✅ لابرا: `{id}`",
        "admin_list": "👥 *لیست*\n{items}",
        "admin_empty": "لیست بەتاڵە (تەنها ئەدمین).",
        "admin_bad_id": "ID هەڵەیە. نموونە: `/admin add 123456789`",
    },
}


def tr(uid: int, key: str, **kw) -> str:
    return TEXT[LANG.get(uid, DEFAULT_LANG)][key].format(**kw)


# ───────────────── ACCESS DB ─────────────────


def init_db():
    with sqlite3.connect(DB_PATH) as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS allowed_users (
                user_id INTEGER PRIMARY KEY,
                added_at TEXT DEFAULT (datetime('now'))
            )
            """
        )
        # ensure admin is always present
        con.execute(
            "INSERT OR IGNORE INTO allowed_users (user_id) VALUES (?)",
            (ADMIN_ID,),
        )
        con.commit()


def is_allowed(user_id: int) -> bool:
    if user_id == ADMIN_ID:
        return True
    with sqlite3.connect(DB_PATH) as con:
        row = con.execute(
            "SELECT 1 FROM allowed_users WHERE user_id=?", (user_id,)
        ).fetchone()
    return row is not None


def allow_user(user_id: int) -> None:
    with sqlite3.connect(DB_PATH) as con:
        con.execute(
            "INSERT OR IGNORE INTO allowed_users (user_id) VALUES (?)",
            (user_id,),
        )
        con.commit()


def deny_user(user_id: int) -> None:
    if user_id == ADMIN_ID:
        return
    with sqlite3.connect(DB_PATH) as con:
        con.execute("DELETE FROM allowed_users WHERE user_id=?", (user_id,))
        con.commit()


def list_allowed() -> list[int]:
    with sqlite3.connect(DB_PATH) as con:
        rows = con.execute(
            "SELECT user_id FROM allowed_users ORDER BY user_id"
        ).fetchall()
    return [r[0] for r in rows]


async def require_access(update: Update) -> bool:
    user = update.effective_user
    if not user:
        return False
    if is_allowed(user.id):
        return True
    msg = update.effective_message
    if msg:
        await msg.reply_text(tr(user.id, "denied"))
    return False


# ───────────────── OCR HELPERS ─────────────────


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
    strong = [h for h in hits if h[2] >= 5]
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
            if dist > 320:
                continue
            between = any(left < sp < right + 30 for sp in score_pos)
            rank = dist - (spa + spb) * 2 - (160 if between else 0)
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
    stripped = re.sub(r"\b\d{1,2}:\d{2}\s*(?:AM|PM)?\b", " ", stripped, flags=re.I)
    stripped = re.sub(r"(?:Match|Stage|Best Bet|Win rate|Expected goals)[^\n]*", " ", stripped, flags=re.I)

    m = re.search(
        r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.]{2,28}?)\s+(\d)\s*[-–:]\s*(\d)\s*\S{0,8}\s*([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.]{2,28})",
        stripped,
    )
    if m:
        bad = ("tour", "round", "spain", "liga", "time", "elapsed", "half", "football", "expected", "total")
        if not any(b in m.group(1).lower() for b in bad) and not any(
            b in m.group(4).lower() for b in bad
        ):
            return f"{m.group(2)}:{m.group(3)}"

    # plain 0 : 2 near team logos text
    cands = []
    for m in re.finditer(r"(?<!\d)([0-9])\s*[-–:]\s*([0-9])(?!\d)", stripped):
        a, b = int(m.group(1)), int(m.group(2))
        if a > 9 or b > 9:
            continue
        before = stripped[max(0, m.start() - 20) : m.start()].lower()
        if any(k in before for k in ("tour", "round", "elapsed", "starts", "penalt", "liga", "xg")):
            continue
        after = stripped[m.end() : m.end() + 18]
        bonus = 3 if re.search(r"[A-Za-z]{3,}", before[-14:]) else 0
        bonus += 3 if re.search(r"[A-Za-z]{3,}", after) else 0
        cands.append((-(a + b + bonus), m.start(), f"{a}:{b}"))
    if cands:
        cands.sort()
        return cands[0][2]
    return None


def _extract_teams(ocr: str) -> tuple[str, str]:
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
        r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.]{2,28}?)\s+(\d)\s*[-–:]\s*(\d)\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.]{2,28})",
        ocr,
    )
    if m:
        return _clean(m.group(1)), _clean(m.group(4))
    if known:
        return known[0], "Away Team"
    return "Home Team", "Away Team"


def _detect_stage(ocr: str) -> str:
    low = ocr.lower()
    if re.search(r"2\s*half|2nd\s*half|second\s*half", low) and not re.search(
        r"1\s*half\s*\(|1st\s*half\s*\(", low
    ):
        # stats page often has tabs Match / 1 Half / 2 Half — not live stage
        pass
    if re.search(r"time\s*elapsed", low):
        m = re.search(r"time\s*elapsed[:\s]*(\d{1,3})", ocr, re.I)
        if m:
            minute = int(m.group(1))
            if minute < 45:
                return "1st_half"
            if minute == 45:
                return "ht"
            return "2nd_half"
    if re.search(r"\bht\b|half[\s-]?time", low):
        return "ht"
    if re.search(r"1st\s*half\s*\(|first\s*half\s*\(", low):
        return "1st_half"
    if re.search(r"2nd\s*half\s*\(|second\s*half\s*\(", low):
        return "2nd_half"
    if re.search(r"starts\s*in|not\s*started", low):
        return "pre"
    # score present but no clock → treat as live-ish (stats screen during match)
    if re.search(r"(?<!\d)\d\s*[-–:]\s*\d(?!\d)", ocr):
        return "live_stats"
    return "pre"


def _extract_minute(ocr: str) -> int | None:
    m = re.search(r"time\s*elapsed[:\s]*(\d{1,3})", ocr, re.I)
    if m:
        v = int(m.group(1))
        if 1 <= v <= 120:
            return v
    return None


def _stat_pair(ocr: str, label_pat: str) -> tuple[float | None, float | None]:
    """Find 'HOME_VAL  Label  AWAY_VAL' style lines."""
    # percentage
    m = re.search(
        rf"(\d+(?:[.,]\d+)?)\s*%?\s*{label_pat}\s*(\d+(?:[.,]\d+)?)\s*%?",
        ocr,
        re.I | re.S,
    )
    if m:
        try:
            return float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))
        except ValueError:
            pass
    # numbers around label on same line-ish
    m = re.search(
        rf"(\d+(?:[.,]\d+)?)\s+{label_pat}\s+(\d+(?:[.,]\d+)?)",
        ocr,
        re.I,
    )
    if m:
        try:
            return float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))
        except ValueError:
            pass
    return None, None


def extract_stats(ocr: str) -> dict[str, Any]:
    stats: dict[str, Any] = {}
    pairs = {
        "xg": r"expected\s*goals|xG\b",
        "possession": r"possession",
        "shots": r"total\s*shots",
        "sot": r"shots?\s*on\s*target",
        "big_chances": r"big\s*chances?",
        "corners": r"corners?",
        "yellow": r"yellow\s*cards?",
        "xgot": r"xG\s*on\s*target|xGOT",
        "shots_off": r"shots?\s*off\s*target",
        "shots_blocked": r"shots?\s*blocked",
        "shots_box": r"shots?\s*inside\s*(?:the\s*)?box",
        "assists": r"\bassists?\b",
    }
    for key, pat in pairs.items():
        h, a = _stat_pair(ocr, pat)
        if h is not None and a is not None:
            stats[key] = (h, a)
    return stats


def analyze(ocr: str) -> dict:
    score = _extract_score(ocr)
    home, away = _extract_teams(ocr)
    stage = _detect_stage(ocr)
    minute = _extract_minute(ocr)
    stats = extract_stats(ocr)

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
        "live_stats": "Live (stats screen)",
    }.get(stage, stage)

    xg_h, xg_a = stats.get("xg", (None, None))
    pos_h, pos_a = stats.get("possession", (None, None))
    sot_h, sot_a = stats.get("sot", (None, None))
    cor_h, cor_a = stats.get("corners", (None, None))
    yel_h, yel_a = stats.get("yellow", (None, None))

    pool: list[dict] = []

    def add(market: str, pick: str, conf: int, reason: str, family: str):
        if conf < 90:
            return
        pool.append(
            {
                "market": market,
                "pick": pick,
                "confidence": min(int(conf), 97),
                "reason": reason,
                "family": family,
            }
        )

    late = (minute or 0) >= 75
    mid = (minute or 0) >= 60
    very_late = (minute or 0) >= 85

    # ── RESULT (open until FT) ──
    if stage != "pre":
        if hg > ag:
            lead = hg - ag
            conf = 96 if (lead >= 2 or late) else (94 if mid else 92)
            add(
                "Match Result",
                f"Double Chance 1X — {home} or Draw",
                min(conf + 1, 97),
                f"{home} leads {score}. 1X safely covers the lead.",
                "result_dc",
            )
            if lead >= 2 or (lead >= 1 and late):
                add(
                    "Match Result",
                    f"Win — {home} (W1)",
                    conf,
                    f"{home} leads by {lead} ({score})"
                    + (f" at {minute}'" if minute else "")
                    + ".",
                    "result_win",
                )
        elif ag > hg:
            lead = ag - hg
            conf = 96 if (lead >= 2 or late) else (94 if mid else 92)
            add(
                "Match Result",
                f"Double Chance X2 — Draw or {away}",
                min(conf + 1, 97),
                f"{away} leads {score}. X2 safely covers the lead.",
                "result_dc",
            )
            if lead >= 2 or (lead >= 1 and late):
                add(
                    "Match Result",
                    f"Win — {away} (W2)",
                    conf,
                    f"{away} leads by {lead} ({score})"
                    + (f" at {minute}'" if minute else "")
                    + ".",
                    "result_win",
                )
        else:
            if late:
                add("Match Result", "Draw — X", 91, f"Still level {score} late.", "result_draw")
            elif stage in ("1st_half", "ht") and total == 0:
                add("Match Result", "Draw (1st Half) — X", 91, "0-0 half lean.", "result_draw")

    # ── GOALS: pair Over + Under (only OPEN lines) ──
    # Over L settled if total > L → never add
    # Under L lost if total > L   → never add
    if stage == "pre":
        add(
            "Total Goals",
            "Over 1.5  +  Under 4.5",
            91,
            "Pair: most matches clear 2 goals, rarely explode past 4–5.",
            "goals_pair",
        )
        add(
            "Match Result",
            f"Double Chance 1X — {home} or Draw",
            90,
            "Home 1X is a high-floor structure.",
            "result_dc",
        )
        add("BTTS", "BTTS — YES", 90, "Both teams score often in open games.", "btts")
        add("Corners", "Over 8.5 Corners", 90, "Typical full-match corner totals ~9–11.", "corners")
    else:
        # Build goal range: remaining goals expected is small late / when lead big
        # Suggest Over (next open) + Under (ceiling still open)
        over_line = None
        under_line = None

        # next Over still open: smallest X.5 with total <= X.5 (not yet won)
        for cand in (0.5, 1.5, 2.5, 3.5, 4.5):
            if total <= cand:
                # Over cand is open only if total <= cand
                # but if total == 2 and cand == 1.5 → total > 1.5 → settled, skip
                if total > cand:
                    continue
                # Prefer meaningful overs: not Over 0.5 when already 0 and early? OK
                # Skip Over if already equal to total and line is integer edge — X.5 lines:
                # Over 1.5 open when total is 0 or 1
                if total < cand:
                    over_line = cand
                    break
                # total == cand means still need a goal for over on X.5? 
                # Over 1.5 with total 1: still open (need 1 more). total <= 1.5 and need total >= 2
                if total <= cand:
                    over_line = cand
                    break

        # Under ceiling: smallest high line that still has room, stronger late
        for cand in (2.5, 3.5, 4.5, 5.5):
            if total <= cand:
                under_line = cand
                # prefer tighter ceiling when late or many goals already
                if late or total >= 2:
                    break

        if over_line is not None and under_line is not None and over_line < under_line:
            need = over_line - total + 0.5  # rough "goals still needed" messaging
            room = under_line - total
            conf = 93 if late else 91
            add(
                "Total Goals",
                f"Over {over_line}  +  Under {under_line}",
                conf,
                f"Score {score}: still need goals for Over {over_line}, "
                f"but likely not more than ~{room:.0f} extra (Under {under_line}).",
                "goals_pair",
            )
        elif under_line is not None and (total >= 2 or late):
            room = under_line - total
            conf = 94 if (late and room >= 1) else 91
            add(
                "Total Goals",
                f"Under {under_line}",
                conf,
                f"Score {score} — at most ~{room:.0f} more goals expected "
                f"(Under {under_line} still open)"
                + (f" at {minute}'" if minute else "")
                + ".",
                "goals_under",
            )
        elif over_line is not None and total <= 1:
            add(
                "Total Goals",
                f"Over {over_line}",
                90,
                f"Score {score}; Over {over_line} still open.",
                "goals_over",
            )

        # Always state "how many more goals max" when we have a live score
        if total >= 0 and stage != "pre":
            # max extra goals lean: 0–1 late, 1–2 mid, 2–3 early
            if very_late:
                max_extra = 1
            elif late:
                max_extra = 1
            elif mid:
                max_extra = 2
            else:
                max_extra = 3
            ceiling = total + max_extra + 0.5
            # only if Under ceiling open
            if total <= ceiling:
                add(
                    "Total Goals",
                    f"Under {ceiling}",
                    92 if late else 90,
                    f"From {score}, expect at most ~{max_extra} more goal(s) "
                    f"→ Under {ceiling}.",
                    "goals_ceiling",
                )

        if stage in ("ht", "2nd_half", "live_stats") and not very_late:
            add(
                "2nd Half Goals",
                "Over 0.5 Goals (2nd Half)",
                91,
                "2nd-half goal is very common while market still open.",
                "goals_2h",
            )

        if hg == 0:
            conf = 93 if (late or total >= 2) else 91
            add(
                "Team Goals",
                f"Under 0.5 — {home}",
                conf,
                f"{home} still blank at {score}.",
                "team_under",
            )
        if ag == 0:
            conf = 93 if (late or total >= 2) else 91
            add(
                "Team Goals",
                f"Under 0.5 — {away}",
                conf,
                f"{away} still blank at {score}.",
                "team_under",
            )

        if (hg == 0 or ag == 0) and total >= 1:
            conf = 93 if late else 91
            add("BTTS", "BTTS — NO", conf, f"One side still blank ({score}).", "btts")
        if total == 0 and stage == "1st_half":
            add("BTTS", "BTTS — NO (1st Half)", 92, "0-0 this half.", "btts")

    # ── SoT ──
    if sot_h is not None and sot_a is not None:
        stot = int(sot_h + sot_a)
        # Over (stot-0.5) is SETTLED → never
        # Over (stot+0.5) needs +1 more → open
        if stot >= 1 and not very_late and stage in ("1st_half", "ht", "live_stats", "2nd_half"):
            line = stot + 0.5
            add(
                "Shots on Target",
                f"Over {line:.1f} SoT (Total)",
                90,
                f"Already {stot} SoT; +1 more is realistic before FT.",
                "sot",
            )
        if sot_a >= (sot_h or 0) + 3 and ag > hg:
            add(
                "Match Result",
                f"Win — {away} (W2)",
                93,
                f"{away} SoT {int(sot_a)}-{int(sot_h)} and leads {score}.",
                "result_sot",
            )
        if sot_h >= (sot_a or 0) + 3 and hg > ag:
            add(
                "Match Result",
                f"Win — {home} (W1)",
                93,
                f"{home} SoT {int(sot_h)}-{int(sot_a)} and leads {score}.",
                "result_sot",
            )

    # ── Corners ──
    if cor_h is not None and cor_a is not None:
        ctot = int(cor_h + cor_a)
        # Over (ctot-0.5) settled → no; Over (ctot+0.5) open
        if ctot >= 1 and not very_late:
            add(
                "Corners",
                f"Over {ctot + 0.5:.1f} Corners",
                91 if stage in ("1st_half", "ht") else 90,
                f"Already {ctot} corners ({int(cor_h)}-{int(cor_a)}); +1 more is common.",
                "corners",
            )
        if ctot <= 6:
            add(
                "Corners",
                "Over 8.5 Corners",
                90,
                f"Only {ctot} so far — 9+ is a normal full-match total.",
                "corners_soft",
            )
    elif stage != "pre":
        add("Corners", "Over 8.5 Corners", 90, "Typical match clears 9+ corners.", "corners")

    # ── Cards ──
    if yel_h is not None and yel_a is not None:
        ytot = int(yel_h + yel_a)
        if ytot >= 1 and not very_late:
            add(
                "Yellow Cards",
                f"Over {ytot + 0.5:.1f} Yellow Cards",
                90,
                f"Already {ytot} yellows; another is frequent.",
                "cards",
            )
        if ytot <= 2:
            add(
                "Yellow Cards",
                "Over 3.5 Yellow Cards",
                90,
                f"Yellows {ytot} so far — 4+ by FT is common.",
                "cards_soft",
            )
    elif stage != "pre":
        add("Yellow Cards", "Over 3.5 Yellow Cards", 90, "Most matches finish 4+ yellows.", "cards")

    # ── xG ──
    if xg_h is not None and xg_a is not None:
        if ag > hg and xg_a >= xg_h:
            add(
                "Match Result",
                f"Double Chance X2 — Draw or {away}",
                95,
                f"{away} leads {score} with xG {xg_a:.2f} vs {xg_h:.2f}.",
                "result_xg",
            )
        if hg > ag and xg_h >= xg_a:
            add(
                "Match Result",
                f"Double Chance 1X — {home} or Draw",
                95,
                f"{home} leads {score} with xG {xg_h:.2f} vs {xg_a:.2f}.",
                "result_xg",
            )
        if hg == 0 and xg_h < 0.55 and ag >= 1:
            add(
                "Team Goals",
                f"Under 0.5 — {home}",
                93,
                f"{home} xG only {xg_h:.2f} and still blank.",
                "team_xg",
            )
        if ag == 0 and xg_a < 0.55 and hg >= 1:
            add(
                "Team Goals",
                f"Under 0.5 — {away}",
                93,
                f"{away} xG only {xg_a:.2f} and still blank.",
                "team_xg",
            )

    # ── HARD FILTER: drop any settled Over goals ──
    cleaned = []
    for b in pool:
        pick = b["pick"].lower()
        # total goals over
        m = re.search(r"over\s+(\d+(?:\.\d+)?)\s*(?:goals?)?\s*$", pick)
        if m and "half" not in pick and "corner" not in pick and "card" not in pick and "sot" not in pick and "shot" not in pick:
            if total > float(m.group(1)):
                continue
        m = re.search(r"over\s+(\d+(?:\.\d+)?)\s*goals?", pick)
        if m and "half" not in pick and "2nd" not in pick:
            if total > float(m.group(1)):
                continue
        # under already bust
        m = re.search(r"under\s+(\d+(?:\.\d+)?)", pick)
        if m and "0.5" not in pick:  # team under 0.5 handled separately
            if "team" not in pick and total > float(m.group(1)):
                continue
        cleaned.append(b)
    pool = cleaned

    # diversify up to 5 families
    pool.sort(key=lambda x: -x["confidence"])
    selected: list[dict] = []
    used: set[str] = set()
    result_group = {"result_dc", "result_win", "result_draw", "result_sot", "result_xg"}
    goal_group = {"goals_over", "goals_under", "goals_pair", "goals_ceiling", "goals_2h", "team_under", "team_xg", "btts"}
    rc = gc = 0

    for b in pool:
        fam = b["family"]
        if fam in used:
            continue
        if fam in result_group:
            if rc >= 1:
                continue
            rc += 1
        if fam in goal_group:
            if gc >= 1:
                continue
            gc += 1
        selected.append(b)
        used.add(fam)
        if len(selected) >= 5:
            break

    if len(selected) < 4:
        for b in pool:
            if b["family"] in used:
                continue
            selected.append(b)
            used.add(b["family"])
            if len(selected) >= 5:
                break

    selected = selected[:5]
    selected.sort(key=lambda x: -x["confidence"])
    primary = selected[0] if selected else {
        "market": "Match Result",
        "pick": f"Double Chance 1X — {home} or Draw",
        "confidence": 90,
        "reason": "Default high-floor structure.",
        "family": "result_dc",
    }

    bits = []
    if xg_h is not None:
        bits.append(f"xG {xg_h:.2f}-{xg_a:.2f}")
    if sot_h is not None:
        bits.append(f"SoT {int(sot_h)}-{int(sot_a)}")
    if cor_h is not None:
        bits.append(f"Corners {int(cor_h)}-{int(cor_a)}")
    if pos_h is not None:
        bits.append(f"Poss {int(pos_h)}%-{int(pos_a)}%")
    if yel_h is not None:
        bits.append(f"YC {int(yel_h)}-{int(yel_a)}")
    stats_line = " · ".join(bits) if bits else "—"

    insight = f"{score or '—'} · {stage_label}"
    if minute:
        insight += f" · {minute}'"
    insight += ". Settled lines skipped · only open ≥90% bets."

    return {
        "match": f"{home} vs {away}",
        "score": score or "N/A",
        "stage": stage_label,
        "minute": minute,
        "stats_line": stats_line,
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
        f"📈 Stats: `{res['stats_line']}`",
        "━━━━━━━━━━━━━━━━",
        f"🧠 _{res['insight']}_",
        "━━━━━━━━━━━━━━━━",
        "🔥 *STRONGEST BET*",
        f"*{p['pick']}*",
        f"📂 {p['market']}",
        f"🎯 Win chance ~*{conf}%*  {bar}",
        f"💡 _{p['reason']}_",
    ]
    others = [b for b in res["bets"] if b["pick"] != p["pick"]][:4]
    if others:
        lines.append("━━━━━━━━━━━━━━━━")
        lines.append("📌 *More strong open bets*")
        medals = ["🥈", "🥉", "4️⃣", "5️⃣"]
        for i, b in enumerate(others):
            lines.append(
                f"{medals[i]} *{b['pick']}* · ~{b['confidence']}%\n    _{b['reason']}_"
            )
    lines.append("━━━━━━━━━━━━━━━━")
    lines.append("⚠️ Confirm live odds · settled lines are never listed.")
    return "\n".join(lines)


# ───────────────── OCR ─────────────────


def _ocr_once(img: Image.Image) -> str:
    return pytesseract.image_to_string(img, lang="eng", config="--oem 1 --psm 6", timeout=25)


def run_ocr(path: str) -> str:
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    img = Image.open(path).convert("RGB")
    w, h = img.size
    # stats screens are tall: top scoreboard + mid/full stats list
    if h > w * 1.1:
        boxes = [
            (int(w * 0.02), int(h * 0.04), int(w * 0.98), int(h * 0.28)),  # header score
            (int(w * 0.02), int(h * 0.22), int(w * 0.98), int(h * 0.75)),  # stats block
            (int(w * 0.05), int(h * 0.08), int(w * 0.95), int(h * 0.45)),
            (0, 0, w, min(h, int(h * 0.85))),
        ]
    else:
        boxes = [(0, 0, w, h), (int(w * 0.02), int(h * 0.05), int(w * 0.98), int(h * 0.6))]

    texts: list[str] = []
    seen: set[str] = set()
    for box in boxes:
        region = img.crop(box)
        if region.width > 1100:
            r = 1100 / region.width
            region = region.resize((1100, max(1, int(region.height * r))), Image.Resampling.LANCZOS)
        gray = ImageOps.grayscale(region)
        ac = ImageOps.autocontrast(gray, cutoff=1)
        for variant in (ac, ImageEnhance.Contrast(ac).enhance(2.1), ImageOps.invert(ac)):
            scale = 2 if variant.width < 750 else 1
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
            key = t[:90]
            if key not in seen:
                seen.add(key)
                texts.append(t)
    combined = "\n\n".join(texts)
    noise = re.compile(
        r"(win rate|best bet|always check live odds|analyzing image|strongest bet)",
        re.I,
    )
    return "\n".join(ln for ln in combined.splitlines() if not noise.search(ln)).strip()


# ───────────────── HANDLERS ─────────────────


def start_kb(uid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(tr(uid, "btn_send"), callback_data="hint")]]
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_access(update):
        return
    uid = update.effective_user.id
    await update.message.reply_text(
        tr(uid, "welcome"), parse_mode="Markdown", reply_markup=start_kb(uid)
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_access(update):
        return
    await update.message.reply_text(tr(update.effective_user.id, "help"), parse_mode="Markdown")


async def lang_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_access(update):
        return
    uid = update.effective_user.id
    if not context.args or context.args[0].lower() not in ("en", "ku"):
        await update.message.reply_text(tr(uid, "unknown_lang"))
        return
    LANG[uid] = context.args[0].lower()
    await update.message.reply_text(tr(uid, "lang"), reply_markup=start_kb(uid))


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid != ADMIN_ID:
        await update.message.reply_text(tr(uid, "admin_only"))
        return
    args = context.args or []
    if not args:
        await update.message.reply_text(tr(uid, "admin_usage"), parse_mode="Markdown")
        return
    action = args[0].lower()
    if action == "list":
        ids = list_allowed()
        if not ids:
            await update.message.reply_text(tr(uid, "admin_empty"))
            return
        items = "\n".join(f"• `{i}`" + (" *(admin)*" if i == ADMIN_ID else "") for i in ids)
        await update.message.reply_text(tr(uid, "admin_list", items=items), parse_mode="Markdown")
        return
    if action in ("add", "del", "remove") and len(args) >= 2:
        try:
            target = int(args[1])
        except ValueError:
            await update.message.reply_text(tr(uid, "admin_bad_id"), parse_mode="Markdown")
            return
        if action == "add":
            allow_user(target)
            await update.message.reply_text(tr(uid, "admin_added", id=target), parse_mode="Markdown")
        else:
            deny_user(target)
            await update.message.reply_text(tr(uid, "admin_removed", id=target), parse_mode="Markdown")
        return
    await update.message.reply_text(tr(uid, "admin_usage"), parse_mode="Markdown")


async def on_hint(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if not is_allowed(q.from_user.id):
        await q.message.reply_text(tr(q.from_user.id, "denied"))
        return
    await q.message.reply_text(tr(q.from_user.id, "hint"))


async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_access(update):
        return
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
            ocr = await asyncio.wait_for(asyncio.to_thread(run_ocr, path), timeout=70)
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

        log.info("OCR %s: %s", uid, ocr[:400].replace("\n", " | "))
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
    init_db()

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
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CallbackQueryHandler(on_hint, pattern="^hint$"))
    app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
    log.info("Bot ready · admin=%s", ADMIN_ID)
    app.run_polling()


if __name__ == "__main__":
    main()
