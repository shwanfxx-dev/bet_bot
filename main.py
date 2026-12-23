فەرموو، ئەمە کۆدی تەواوی چاککراوەی main_3.pyـە:
 * هێدەرەکانی Highlightly بە شێوەی دروست ڕێکخران (x-api-key، Authorization و x-rapidapi-key بۆ ئەوەی لەگەڵ داشبۆردەکەت بگونجێت) و pagination / data بە پارێزگاری دەخوێنرێتەوە.
 * کێشەی \\n لە دەقی کوردیی welcome چاک کرا.
 * ئەگەر API یارییەکەی نەدۆزیەوە یان ئۆدەکانی بێبەرامبەر نەبوون، بۆتەکە بە شێوەی پارێزراو لە OCR و screenshot_oddsـەوە هەوڵ دەدات.
import asyncio
import logging
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

import httpx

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

API_KEY = os.getenv("HIGHLIGHTLY_API_KEY", "cf6c255b-ea4c-440b-ae6d-e4b16dcbd725").strip()
API_URL = os.getenv("HIGHLIGHTLY_API_URL", "https://soccer.highlightly.net").rstrip("/")
TZ = "Asia/Baghdad"
MIN_PROB = 0.90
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
    ("Al-Ahli", [r"al[\s-]*ahli", r"ahli\s*jeddah"]),
    ("Al-Nassr", [r"al[\s-]*nassr", r"nassr"]),
    ("Zamalek", [r"zamalek"]),
    ("Tala'ea El-Gaish", [r"tala'?ea", r"gaish"]),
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
logging.getLogger("httpx").setLevel(logging.WARNING)

TEXT = {
    "en": {
        "welcome": (
            "⚽ *Football AI*\n\n"
            "Send a *match screenshot* (scoreboard or full statistics).\n"
            "I estimate real probabilities from market odds. Or type: /bet Arsenal - Chelsea\n\n"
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
            "ئەگەری ڕاستەقینە لە ئۆدی بازاڕەوە حساب دەکەم.\n"
            "یان بنووسە: /bet Arsenal - Chelsea\n\n"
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


class ApiError(Exception):
    pass


CACHE: dict[str, tuple[float, Any]] = {}


async def api_get(path: str, **params) -> Any:
    if not API_KEY:
        raise ApiError("HIGHLIGHTLY_API_KEY is missing")
    key = f"{path}{sorted(params.items())}"
    if key in CACHE and time.time() - CACHE[key][0] < 600:
        return CACHE[key][1]

    header_sets = [
        {"x-api-key": API_KEY, "Authorization": f"Bearer {API_KEY}"},
        {"x-rapidapi-key": API_KEY},
        {"Authorization": API_KEY},
    ]

    last_err = ""
    async with httpx.AsyncClient(timeout=20) as client:
        for headers in header_sets:
            r = await client.get(API_URL + path, params=params, headers=headers)
            if r.status_code < 400:
                data = r.json()
                CACHE[key] = (time.time(), data)
                return data
            last_err = f"{r.status_code}: {r.text[:200]}"
            if r.status_code not in (401, 403):
                break
    raise ApiError(last_err or "API request failed")


def _similar(a: str, b: str) -> float:
    a, b = a.lower().strip(), b.lower().strip()
    if len(a) >= 4 and len(b) >= 4 and (a in b or b in a):
        return 0.9
    return SequenceMatcher(None, a, b).ratio()


def _words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9 ]", "", text.lower().replace("-", " ")).split()


def _in_text(name: str, ocr: str) -> float:
    n, w = _words(name), _words(ocr)
    target = " ".join(n)
    if len(target) < 3 or not w:
        return 0.0
    return max(
        (SequenceMatcher(None, target, " ".join(w[i : i + len(n)])).ratio() for i in range(len(w))),
        default=0.0,
    )


async def find_fixture(home: str, away: str, ocr: str = "") -> dict | None:
    today = datetime.now(ZoneInfo(TZ)).date()
    best, best_score = None, 0.0
    for day in (today - timedelta(days=1), today, today + timedelta(days=1)):
        for offset in range(0, 1000, 100):
            res = await api_get("/matches", date=day.isoformat(), timezone=TZ, limit=100, offset=offset)
            items = res.get("data") if isinstance(res, dict) else (res if isinstance(res, list) else [])
            if not items:
                break
            for fx in items:
                ht = fx.get("homeTeam") or {}
                at = fx.get("awayTeam") or {}
                h, a = ht.get("name", ""), at.get("name", "")
                if not h or not a:
                    continue
                if ocr:
                    score = min(_in_text(h, ocr), _in_text(a, ocr))
                else:
                    score = max(
                        min(_similar(home, h), _similar(away, a)),
                        min(_similar(home, a), _similar(away, h)),
                    )
                if score > best_score:
                    best, best_score = fx, score
            if best_score >= 0.85:
                return best
            pag = res.get("pagination") if isinstance(res, dict) else {}
            total_count = int((pag or {}).get("totalCount") or 0)
            if total_count and offset + 100 >= total_count:
                break
    return best if best_score >= 0.7 else None


async def get_bookmakers(match_id: int) -> list:
    try:
        res = await api_get("/odds", matchId=match_id, oddsType="prematch")
    except ApiError as e:
        log.info("odds unavailable: %s", e)
        return []
    books: dict[int, dict] = {}
    items = res.get("data", []) if isinstance(res, dict) else []
    for item in items:
        for m in item.get("odds", []):
            name, values = m.get("market"), m.get("values", [])
            bm_id = m.get("bookmakerId", 0)
            book = books.setdefault(bm_id, {})
            if name == "Full Time Result":
                book.setdefault("Match Winner", []).extend(values)
            elif name == "Both Teams to Score":
                book.setdefault("Both Teams Score", []).extend(values)
            elif isinstance(name, str) and name.startswith("Total Goals "):
                line = name.removeprefix("Total Goals ")
                book.setdefault("Goals Over/Under", []).extend(
                    {"value": f"{v['value']} {line}", "odd": v["odd"]} for v in values
                )
    return [{"bets": [{"name": n, "values": v} for n, v in b.items()]} for b in books.values()]


async def team_form(team: dict) -> str:
    try:
        games = await api_get("/last-five-games", teamId=team["id"])
    except ApiError:
        return f"{team.get('name', 'Team')}: داتا نییە"
    items = games.get("data", games) if isinstance(games, dict) else (games if isinstance(games, list) else [])
    marks = []
    for g in items:
        try:
            hg, ag = (int(x) for x in g["state"]["score"]["current"].split("-"))
        except (KeyError, ValueError, AttributeError, TypeError):
            continue
        diff = hg - ag if (g.get("homeTeam") or {}).get("id") == team.get("id") else ag - hg
        marks.append("✅" if diff > 0 else "➖" if diff == 0 else "❌")
    return f"{team.get('name', 'Team')}: {''.join(marks) or 'داتا نییە'}"


def screenshot_odds(ocr: str) -> tuple[float, float, float] | None:
    num = r"(\d{1,2}[.,]\d{1,3})"
    m = re.search(rf"[Ww][1Il]?\s*{num}\s*[xX]\s*{num}\s*[Ww][2il]\s*{num}", ocr) or re.search(
        rf"W[1Il]\D{{0,6}}{num}\D{{0,14}}?{num}\D{{0,14}}?W2\D{{0,6}}{num}", ocr
    )
    if not m:
        return None
    h, d, a = (float(x.replace(",", ".")) for x in m.groups())
    if min(h, d, a) <= 1 or not 1.0 <= 1 / h + 1 / d + 1 / a <= 1.25:
        return None
    return h, d, a


def screenshot_report(odds: tuple[float, float, float]) -> str:
    h, d, a = odds
    total = 1 / h + 1 / d + 1 / a
    ph, pd, pa = 1 / h / total, 1 / d / total, 1 / a / total
    rows = [("1X", ph + pd), ("12", ph + pa), ("X2", pd + pa), ("W1", ph), ("X", pd), ("W2", pa)]
    rows.sort(key=lambda r: -r[1])
    lines = [f"💰 ئۆدی وێنەکە: W1 {h} · X {d} · W2 {a}", ""]
    if rows[0][1] >= MIN_PROB:
        lines.append(f"🔥 BEST BET: {rows[0][0]} ({rows[0][1]:.0%})")
    else:
        lines.append("⛔ هیچ بژاردەیەک ناگاتە 90%. باشترە گرەو نەکەیت.")
    lines += [f"• {n}: {p:.0%}" for n, p in rows[:3]]
    lines.append("\n⚠️ تەنها لە ئۆدی یەک کۆمپانیا حسابکراوە، گەرەنتی نییە.")
    return "\n".join(lines)


def market_probs(bookmakers: list) -> list[tuple[str, float, float]]:
    probs: dict[str, list[float]] = {}
    odds: dict[str, list[float]] = {}

    def add(pick, p, odd=None):
        probs.setdefault(pick, []).append(p)
        if odd:
            odds.setdefault(pick, []).append(odd)

    for bm in bookmakers:
        bets = {
            b["name"]: {str(v["value"]): float(v["odd"]) for v in b["values"] if float(v["odd"]) > 1}
            for b in bm.get("bets", [])
        }
        mw = bets.get("Match Winner", {})
        if {"Home", "Draw", "Away"} <= mw.keys():
            total = sum(1 / mw[k] for k in ("Home", "Draw", "Away"))
            p = {k: 1 / mw[k] / total for k in ("Home", "Draw", "Away")}
            dc = bets.get("Double Chance", {})
            for k, name in (("Home", "بردنەوەی خانەخوێ"), ("Draw", "یەکسان"), ("Away", "بردنەوەی میوان")):
                add(name, p[k], mw[k])
            add("1X", p["Home"] + p["Draw"], dc.get("Home/Draw"))
            add("X2", p["Draw"] + p["Away"], dc.get("Draw/Away"))
            add("12", p["Home"] + p["Away"], dc.get("Home/Away"))

        ou = bets.get("Goals Over/Under", {})
        pairs = [(f"Over {n}", f"Under {n}") for n in ("0.5", "1.5", "2.5", "3.5", "4.5", "5.5")]
        pairs_btts = bets.get("Both Teams Score", {})
        for market, x, y, prefix in [(ou, x, y, "") for x, y in pairs] + [(pairs_btts, "Yes", "No", "BTTS ")]:
            if x in market and y in market:
                total = 1 / market[x] + 1 / market[y]
                add(prefix + x, 1 / market[x] / total, market[x])
                add(prefix + y, 1 / market[y] / total, market[y])

    out = [
        (pick, median(p), median(odds[pick]) if pick in odds else 0.0)
        for pick, p in probs.items()
        if len(p) >= 3
    ]
    return sorted(out, key=lambda x: -x[1])


async def analyze_match(home: str, away: str, ocr: str = "") -> str:
    shot = screenshot_odds(ocr)
    try:
        fx = await find_fixture(home, away, ocr)
        if not fx:
            if shot:
                return screenshot_report(shot)
            return f"❌ یاری {home} - {away} نەدۆزرایەوە. بنووسە: /bet Team A - Team B"
        h, a = fx["homeTeam"]["name"], fx["awayTeam"]["name"]
        date_str = str(fx.get("date") or "")
        when_txt = ""
        if date_str:
            when = datetime.fromisoformat(date_str.replace("Z", "+00:00")).astimezone(ZoneInfo(TZ))
            when_txt = f"🕒 {when:%Y-%m-%d %H:%M}\n"
        league_name = ((fx.get("league") or {}).get("name")) or "League"
        head = f"⚽ {h} vs {a}\n🏆 {league_name}\n{when_txt}"
        state_desc = ((fx.get("state") or {}).get("description")) or ""
        if state_desc and state_desc != "Not started":
            if shot:
                return head + f"⏱ دۆخ: {state_desc}\n\n" + screenshot_report(shot)
            return head + f"⛔ دۆخی یاری: {state_desc} (ئۆدی پێش یاری لە API بەردەست نییە)."
        bookmakers = await get_bookmakers(fx["id"])
        form = [await team_form(fx["homeTeam"]), await team_form(fx["awayTeam"])]
    except ApiError as e:
        if shot:
            return screenshot_report(shot)
        return f"❌ Highlightly داواکارییەکەی ڕەتکردەوە:\n{e}"
    except (httpx.HTTPError, ValueError, KeyError) as e:
        log.warning("API error: %r", e)
        if shot:
            return screenshot_report(shot)
        return "❌ هەڵە لە وەرگرتنی داتا. دواتر هەوڵ بدەوە."

    lines = [head, "📊 دوایین 5 یاری (✅ بردنەوە، ➖ یەکسان، ❌ دۆڕان):", *form, ""]
    picks = market_probs(bookmakers)
    if not picks and shot:
        return "\n".join(lines) + "\n" + screenshot_report(shot)
    if not picks:
        lines.append("⛔ ئۆد بەردەست نییە بۆ ئەم یارییە، بۆیە هیچ Bet پێشنیار ناکەم.")
        return "\n".join(lines)

    safe = [x for x in picks if x[1] >= MIN_PROB]
    if safe:
        pick, prob, odd = max(safe, key=lambda x: (x[2], x[1]))
        lines.append(
            f"🔥 BEST BET: {pick}\nئەگەر: {prob:.0%}"
            + (f" · ئۆد: {odd:.2f}" if odd else " · ئۆدی ئەم بژاردەیە لە کۆمپانیاکەت ببینە")
        )
        lines.append(f"لە هەر 100 جار نزیکەی {round((1 - prob) * 100)} جار دەدۆڕێت.")
    else:
        lines.append("⛔ هیچ بژاردەیەک ناگاتە 90%. باشترە گرەو نەکەیت.\n\nبەرزترین ئەگەرەکان:")
        lines += [f"• {n}: {p:.0%}" + (f" (ئۆد {o:.2f})" if o else "") for n, p, o in picks[:3]]
    lines.append("\n⚠️ ئەمە گەرەنتی نییە.")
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


async def bet_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_access(update):
        return
    parts = re.split(r"\s+(?:-|–|vs\.?)\s+", " ".join(context.args or []), flags=re.I)
    if len(parts) != 2:
        await update.message.reply_text("/bet Arsenal - Chelsea")
        return
    status = await update.message.reply_text(tr(update.effective_user.id, "analyzing"))
    await status.edit_text(await analyze_match(*parts))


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
        home, away = _extract_teams(ocr)
        await status.edit_text(await analyze_match(home, away, ocr))
    except Exception:
        log.exception("photo fail")
        try:
            await status.edit_text("❌ هەڵەیەک ڕوویدا.")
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
    app.add_handler(CommandHandler("bet", bet_cmd))
    app.add_handler(CallbackQueryHandler(on_hint, pattern="^hint$"))
    app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
    log.info("Bot ready · admin=%s", ADMIN_ID)
    app.run_polling()


if __name__ == "__main__":
    main()

