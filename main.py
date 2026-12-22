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
DEFAULT_LANG = "ku"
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
    ("Al-Zawraa", [r"al[\s-]*zawra[a']?", r"zawra"]),
    ("Al-Karma", [r"al[\s-]*karma", r"\bkarma\b"]),
    ("Al-Shorta", [r"al[\s-]*shorta", r"shorta"]),
    ("Al-Quwa Al-Jawiya", [r"al[\s-]*quwa", r"jawiya"]),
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
            "I highlight the *BEST BET* (est. ~90% safe lean) and list all open markets.\n\n"
            "Language: /lang en · /lang ku"
        ),
        "btn_send": "📷 Send match screenshot",
        "hint": "Send the match card or statistics screenshot now.",
        "analyzing": "⏳ Deep analysis… reading score & stats",
        "empty": "❌ Could not read the image. Crop the score + stats and send again.",
        "ocr_missing": "📷 Install: `pip install --user pytesseract pillow` + `tesseract-ocr`",
        "lang": "✅ English",
        "unknown_lang": "Use: /lang en or /lang ku",
        "help": "Send a screenshot → BEST BET + full predictions list.\nAdmin: /admin add USER_ID · /admin del USER_ID · /admin list",
        "denied": "🚫 You are not allowed to use this bot.\nAsk the admin to whitelist your Telegram ID.",
        "admin_only": "⛔ Admin only.",
        "admin_usage": "*Admin commands*\n`/admin add USER_ID`\n`/admin del USER_ID`\n`/admin list`",
        "admin_added": "✅ Allowed: `{id}`",
        "admin_removed": "✅ Removed: `{id}`",
        "admin_list": "👥 *Allowlist*\n{items}",
        "admin_empty": "Allowlist empty (only admin).",
        "admin_bad_id": "Invalid ID. Example: `/admin add 123456789`",
    },
    "ku": {
        "welcome": (
            "⚽ *Football AI*\n\n"
            "وێنەی *یاری* بنێرە (نمرە یان ئاماری تەواو).\n"
            "*باشترین BET* (خەمڵاندنی ~90% پارێزراو) لە سەرەوە دیاری دەکەم و\n"
            "لیستی تەواوی بازاڕە کراوەکانیش دەنێرم.\n\n"
            "زمان: /lang en · /lang ku"
        ),
        "btn_send": "📷 وێنەی یاری بنێرە",
        "hint": "ئێستا وێنەی نمرە یان ئامار بنێرە.",
        "analyzing": "⏳ شیکاری قووڵ… نمرە و ئامار",
        "empty": "❌ وێنەکە نەخوێندرایەوە. دووبارە بنێرە.",
        "ocr_missing": "📷 OCR دامەزرێنە: pytesseract + pillow + tesseract-ocr",
        "lang": "✅ کوردی",
        "unknown_lang": "/lang en یان /lang ku",
        "help": "وێنە بنێرە → باشترین BET + لیست.\nئەدمین: /admin add ID · /admin del ID · /admin list",
        "denied": "🚫 تۆ ڕێگەپێنەدراویت.\nداوا لە ئەدمین بکە IDـەکەت زیاد بکات.",
        "admin_only": "⛔ تەنها ئەدمین.",
        "admin_usage": "*فەرمانی ئەدمین*\n`/admin add USER_ID`\n`/admin del USER_ID`\n`/admin list`",
        "admin_added": "✅ زیادکرا: `{id}`",
        "admin_removed": "✅ لابرا: `{id}`",
        "admin_list": "👥 *لیست*\n{items}",
        "admin_empty": "لیست بەتاڵە (تەنها ئەدمین).",
        "admin_bad_id": "ID هەڵەیە. نموونە: `/admin add 123456789`",
    },
}


def tr(uid: int, key: str, **kw) -> str:
    lang = LANG.get(uid, DEFAULT_LANG)
    tpl = TEXT.get(lang, TEXT["en"]).get(key) or TEXT["en"][key]
    return tpl.format(**kw)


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
        con.execute("INSERT OR IGNORE INTO allowed_users (user_id) VALUES (?)", (ADMIN_ID,))
        con.commit()


def is_allowed(user_id: int) -> bool:
    if user_id == ADMIN_ID:
        return True
    with sqlite3.connect(DB_PATH) as con:
        row = con.execute("SELECT 1 FROM allowed_users WHERE user_id=?", (user_id,)).fetchone()
    return row is not None


def allow_user(user_id: int) -> None:
    with sqlite3.connect(DB_PATH) as con:
        con.execute("INSERT OR IGNORE INTO allowed_users (user_id) VALUES (?)", (user_id,))
        con.commit()


def deny_user(user_id: int) -> None:
    if user_id == ADMIN_ID:
        return
    with sqlite3.connect(DB_PATH) as con:
        con.execute("DELETE FROM allowed_users WHERE user_id=?", (user_id,))
        con.commit()


def list_allowed() -> list[int]:
    with sqlite3.connect(DB_PATH) as con:
        rows = con.execute("SELECT user_id FROM allowed_users ORDER BY user_id").fetchall()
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


def _clean(s: str | None) -> str:
    if not s:
        return ""
    return re.sub(r"\s+", " ", str(s)).strip(" -:|/\\=+")


def _match_known_teams(ocr: str) -> list[str]:
    lower = (ocr or "").lower()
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
    stripped = re.sub(r"(?:1st|2nd|first|second)\s*half\s*\([^)]*\)", " ", ocr or "", flags=re.I)
    stripped = re.sub(r"\b\d{1,2}:\d{2}\s*(?:AM|PM)?\b", " ", stripped, flags=re.I)
    stripped = re.sub(r"(?:Match|Stage|Best Bet|Win rate|Expected goals)[^\n]*", " ", stripped, flags=re.I)

    m = re.search(
        r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.]{2,28}?)\s+(\d)\s*[-–:]\s*(\d)\s*\S{0,8}\s*([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.]{2,28})",
        stripped,
    )
    if m:
        bad = ("tour", "round", "spain", "liga", "time", "elapsed", "half", "football", "expected", "total")
        if not any(b in m.group(1).lower() for b in bad) and not any(b in m.group(4).lower() for b in bad):
            return f"{m.group(2)}:{m.group(3)}"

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
    for pat in (
        r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.'-]{2,40}?)\s+\bvs\.?\b\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.'-]{2,40})",
        r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.'-]{2,35}?)\s+(\d)\s*[-–:]\s*(\d)\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.'-]{2,35})",
    ):
        m = re.search(pat, ocr, re.I)
        if m:
            g_left = m.group(1)
            g_right = m.group(4) if m.lastindex and m.lastindex >= 4 else m.group(2)
            left, right = _clean(g_left), _clean(g_right)
            lk, rk = _match_known_teams(left), _match_known_teams(right)
            return (lk[0] if lk else left) or "Home Team", (rk[0] if rk else right) or "Away Team"
    if known:
        return known[0], "Away Team"
    return "Home Team", "Away Team"


def _detect_stage(ocr: str) -> str:
    low = (ocr or "").lower()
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
    if re.search(r"starts\s*in|not\s*started", low):
        return "pre"
    if re.search(r"(?<!\d)\d\s*[-–:]\s*\d(?!\d)", ocr):
        return "live_stats"
    return "pre"


def _extract_minute(ocr: str) -> int | None:
    m = re.search(r"time\s*elapsed[:\s]*(\d{1,3})", ocr or "", re.I)
    if m:
        v = int(m.group(1))
        if 1 <= v <= 120:
            return v
    return None


def _stat_pair(ocr: str, label_pat: str) -> tuple[float | None, float | None]:
    if not ocr:
        return None, None
    for pat in (
        rf"(\d+(?:[.,]\d+)?)\s*%?\s*{label_pat}\s*(\d+(?:[.,]\d+)?)\s*%?",
        rf"(\d+(?:[.,]\d+)?)\s+{label_pat}\s+(\d+(?:[.,]\d+)?)",
    ):
        m = re.search(pat, ocr, re.I | re.S)
        if m:
            try:
                h_s, a_s = m.group(1), m.group(2)
                if h_s is None or a_s is None:
                    continue
                return float(h_s.replace(",", ".")), float(a_s.replace(",", "."))
            except ValueError:
                pass
    return None, None


def extract_stats(ocr: str) -> dict[str, tuple[float, float]]:
    stats: dict[str, tuple[float, float]] = {}
    pairs = {
        "xg": r"expected\s*goals|xG\b",
        "possession": r"possession",
        "shots": r"total\s*shots",
        "sot": r"shots?\s*on\s*target",
        "big_chances": r"big\s*chances?",
        "corners": r"corners?",
        "yellow": r"yellow\s*cards?",
    }
    for key, pat in pairs.items():
        h, a = _stat_pair(ocr, pat)
        if h is not None and a is not None:
            stats[key] = (float(h), float(a))
    return stats


def _compute_best_bet(
    home: str,
    away: str,
    hg: int,
    ag: int,
    is_pre: bool,
    late: bool,
    sot_h: float | None,
    sot_a: float | None,
    cor_h: float | None,
    cor_a: float | None,
) -> tuple[str, int, str]:
    """Return (pick, estimated_conf, reason) for the single safest bet to place."""
    total = hg + ag
    sot_edge = (sot_h - sot_a) if (sot_h is not None and sot_a is not None) else 0.0
    cor_edge = (cor_h - cor_a) if (cor_h is not None and cor_a is not None) else 0.0

    if not is_pre:
        if hg > ag:
            conf = 92 if (late or sot_edge >= 2 or cor_edge >= 2) else 90
            return (
                f"1X ({home} / Draw)",
                conf,
                f"{home} لە پێشەوەیە ({hg}:{ag}) و پشتیوانی ئامارێکی باشی هەیە.",
            )
        if ag > hg:
            conf = 92 if (late or sot_edge <= -2 or cor_edge <= -2) else 90
            return (
                f"X2 (Draw / {away})",
                conf,
                f"{away} لە پێشەوەیە ({hg}:{ag}) و هێڵی دوو ئەگەری پارێزراوە.",
            )
        if late and total <= 2:
            return (
                f"Under {total + 1.5:.1f} Goals",
                90,
                f"یاری لە {hg}:{ag} یەکسانە لە خولەکەکانی کۆتاییدا.",
            )
        return (
            f"Under {max(3.5, total + 1.5):.1f} Goals",
            90,
            "سقفـی گۆڵی Under هێڵێکی کراوە و پارێزراوە بەپێی ڕێڕەوی یاری.",
        )

    return (
        f"1X ({home} / Draw)",
        90,
        "پێش دەستپێکردن، 1X مەترسی دۆڕانی ڕاستەوخۆ کەم دەکاتەوە.",
    )


def analyze(ocr: str) -> dict:
    ocr = ocr or ""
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
        "live_stats": "Live (stats)",
    }.get(stage, stage)

    cor_h, cor_a = stats.get("corners") or (None, None)
    sot_h, sot_a = stats.get("sot") or (None, None)
    xg_h, xg_a = stats.get("xg") or (None, None)
    yel_h, yel_a = stats.get("yellow") or (None, None)

    is_pre = stage == "pre"
    late = (minute or 0) >= 75

    best_pick, best_conf, best_reason = _compute_best_bet(
        home, away, hg, ag, is_pre, late, sot_h, sot_a, cor_h, cor_a
    )

    if is_pre:
        ft_res = f"1X ({home} / Draw)"
    elif hg > ag:
        ft_res = f"W1 ({home})" if late else f"1X ({home} / Draw)"
    elif ag > hg:
        ft_res = f"W2 ({away})" if late else f"X2 (Draw / {away})"
    else:
        ft_res = "X (Draw)" if late else f"1X ({home} / Draw)"

    if is_pre:
        goal_total = "Over 1.5 | Max Under 3.5"
    else:
        ceiling = max(3.5, total + 1.5) if total <= 2 else (total + 1.5)
        goal_total = (
            f"Under {ceiling:.1f}"
            if late
            else f"Over {total + 0.5:.1f} / Under {ceiling:.1f}"
        )

    if cor_h is not None and cor_a is not None:
        ct = int(cor_h + cor_a)
        corner_total = f"Over {ct + 0.5:.1f} / Under {max(12.5, ct + 3.5):.1f}"
    else:
        corner_total = "Over 8.5 / Under 12.5"

    if is_pre:
        btts = "YES (lean)"
    elif hg > 0 and ag > 0:
        btts = "YES (settled)"
    else:
        btts = "NO" if late else "YES / NO (check odds)"

    h1_goal = "Under 1.5" if total == 0 else f"Under {min(3.5, total + 1.5):.1f}"
    h1_corner = "Over 3.5 / Under 6.5"
    h1_res = "1X" if hg >= ag else "X2"
    h1_yc = "Under 3.5"

    h2_res = ft_res
    h2_corner = "Over 2.5 / Under 6.5"
    h2_yc = "Under 3.5"
    h2_goal = "Under 1.5" if late else "Over 0.5 / Under 2.5"

    if sot_h is not None and sot_a is not None:
        t1_line = f"Over {max(1.5, sot_h - 0.5):.1f}" if sot_h >= 2 else "Under 3.5"
        t2_line = f"Over {max(1.5, sot_a - 0.5):.1f}" if sot_a >= 2 else "Under 3.5"
        sot_txt = (
            f"T1 ({home}): {t1_line} | T2 ({away}): {t2_line} | "
            f"Total: Under {sot_h + sot_a + 3.5:.1f}"
        )
    else:
        sot_txt = f"T1 ({home}): Under 4.5 | T2 ({away}): Under 4.5 | Total: Under 9.5"

    items = [
        ("Match Result (W1/X/W2)", ft_res),
        ("Goal Total (Over/Under)", goal_total),
        ("Corner Total (Over/Under)", corner_total),
        ("BTTS (YES/NO)", btts),
        ("1st Half — Goal (O/U)", h1_goal),
        ("1st Half — Corner (O/U)", h1_corner),
        ("1st Half — W1/X/W2", h1_res),
        ("1st Half — Yellow Card (O/U)", h1_yc),
        ("2nd Half — W1/X/W2", h2_res),
        ("2nd Half — Corner (O/U)", h2_corner),
        ("2nd Half — Yellow Card (O/U)", h2_yc),
        ("2nd Half — Goal (O/U)", h2_goal),
        ("Shots on Target (T1/T2 O/U)", sot_txt),
    ]

    bits = []
    if xg_h is not None and xg_a is not None:
        bits.append(f"xG {xg_h:.2f}-{xg_a:.2f}")
    if sot_h is not None and sot_a is not None:
        bits.append(f"SoT {int(sot_h)}-{int(sot_a)}")
    if cor_h is not None and cor_a is not None:
        bits.append(f"Corners {int(cor_h)}-{int(cor_a)}")
    if yel_h is not None and yel_a is not None:
        bits.append(f"YC {int(yel_h)}-{int(yel_a)}")

    return {
        "match": f"{home} vs {away}",
        "score": score or ("—" if is_pre else "N/A"),
        "stage": stage_label,
        "minute": minute,
        "stats_line": " · ".join(bits) if bits else "—",
        "best_pick": best_pick,
        "best_conf": best_conf,
        "best_reason": best_reason,
        "items": items,
    }


def format_msg(res: dict) -> str:
    minute_txt = f" · {res['minute']}'" if res.get("minute") is not None else ""
    lines = [
        f"⚽ *{res['match']}*",
        f"📊 `{res['score']}` · ⏱ *{res['stage']}*{minute_txt}",
        f"📈 `{res['stats_line']}`",
        "━━━━━━━━━━━━━━━━",
        f"🔥 *BEST BET:* `{res['best_pick']}`  (~*{res['best_conf']}%* est.)",
        f"💡 _{res['best_reason']}_",
        "━━━━━━━━━━━━━━━━",
    ]
    for i, (label, val) in enumerate(res.get("items") or [], 1):
        lines.append(f"{i}. *{label}:* `{val}`")
    lines.append("━━━━━━━━━━━━━━━━")
    lines.append("⚠️ هێڵی کراوە و خەمڵێنراون؛ ڕێژەی 90% گەرەنتی نییە، ئۆد بپشکنە.")
    return "\n".join(lines)


def _ocr_once(img: Image.Image) -> str:
    out = pytesseract.image_to_string(img, lang="eng", config="--oem 1 --psm 6", timeout=25)
    return out if isinstance(out, str) else ""


def run_ocr(path: str) -> str:
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    img = Image.open(path).convert("RGB")
    w, h = img.size
    if h > w * 1.1:
        boxes = [
            (int(w * 0.02), int(h * 0.04), int(w * 0.98), int(h * 0.28)),
            (int(w * 0.02), int(h * 0.22), int(w * 0.98), int(h * 0.75)),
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
            t = re.sub(r"\n{3,}", "\n\n", t or "").strip()
            if len(t) < 8:
                continue
            key = t[:90]
            if key not in seen:
                seen.add(key)
                texts.append(t)
    combined = "\n\n".join(texts)
    noise = re.compile(r"(win rate|best bet|always check live odds|analyzing image|strongest bet)", re.I)
    return "\n".join(ln for ln in combined.splitlines() if not noise.search(ln)).strip()


def start_kb(uid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(tr(uid, "btn_send"), callback_data="hint")]])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_access(update):
        return
    uid = update.effective_user.id
    await update.message.reply_text(tr(uid, "welcome"), parse_mode="Markdown", reply_markup=start_kb(uid))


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

        if not ocr or len(ocr.strip()) < 8:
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
