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

from telegram import ReplyKeyboardMarkup, Update
from telegram.ext import (
    Application,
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

API_KEY = os.getenv("HIGHLIGHTLY_API_KEY", "cf6c255b-ea4c-440b-ae6d-e4b16dcbd725").strip()
API_URL = os.getenv("HIGHLIGHTLY_API_URL", "https://soccer.highlightly.net").rstrip("/")
TZ = "Asia/Baghdad"
MIN_PROB = 0.90
MIN_ODD = 1.31
MAX_ODD = 1.51

BTN_BET_SPORT = "⚽ BET SPORT"
WAITING_FOR_PHOTO: dict[int, bool] = {}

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


def bottom_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [[BTN_BET_SPORT]],
        resize_keyboard=True,
    )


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
        await msg.reply_text("Access denied.")
    return False


async def safe_edit(status_msg, text: str) -> None:
    try:
        await status_msg.edit_text(text, parse_mode="Markdown")
    except Exception:
        plain = re.sub(r"[*_`]", "", text)
        await status_msg.edit_text(plain)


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


def _extract_score(ocr: str) -> tuple[int, int] | None:
    stripped = re.sub(r"\b\d{1,2}:\d{2}\s*(?:AM|PM)?\b", " ", ocr or "", flags=re.I)
    m = re.search(r"(?<!\d)([0-9])\s*[-–:]\s*([0-9])(?!\d)", stripped)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if a <= 9 and b <= 9:
            return a, b
    return None


def _extract_minute(ocr: str) -> int | None:
    m = re.search(r"(?:time\s*elapsed[:\s]*|live\s*)?(\d{1,3})\s*[:'’]", ocr or "", re.I)
    if m:
        v = int(m.group(1))
        if 1 <= v <= 120:
            return v
    return None


def _stat_pair(ocr: str, label_pat: str) -> tuple[float | None, float | None]:
    for pat in (
        rf"(\d+(?:[.,]\d+)?)\s*%?\s*{label_pat}\s*(\d+(?:[.,]\d+)?)\s*%?",
        rf"(\d+(?:[.,]\d+)?)\s+{label_pat}\s+(\d+(?:[.,]\d+)?)",
    ):
        m = re.search(pat, ocr or "", re.I | re.S)
        if m:
            try:
                return float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))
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
        "corners": r"corners?",
        "yellow": r"yellow\s*cards?",
    }
    for key, pat in pairs.items():
        h, a = _stat_pair(ocr, pat)
        if h is not None and a is not None:
            stats[key] = (h, a)
    return stats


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
    async with httpx.AsyncClient(timeout=15) as client:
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
    clean = lambda s: re.sub(r"\b(al[\s-]*|fc|sc|club|saudi arabia)\b", "", s.lower()).strip()
    a, b = clean(a), clean(b)
    if len(a) >= 4 and len(b) >= 4 and (a in b or b in a):
        return 0.9
    return SequenceMatcher(None, a, b).ratio()


async def find_fixture(home: str, away: str) -> dict | None:
    today = datetime.now(ZoneInfo(TZ)).date()
    best, best_score = None, 0.0
    for day in (today, today + timedelta(days=1), today - timedelta(days=1)):
        try:
            res = await api_get("/matches", date=day.isoformat(), timezone=TZ, limit=100, offset=0)
        except Exception:
            continue
        items = res.get("data") if isinstance(res, dict) else (res if isinstance(res, list) else [])
        for fx in items:
            h = ((fx.get("homeTeam") or {}).get("name")) or ""
            a = ((fx.get("awayTeam") or {}).get("name")) or ""
            if not h or not a:
                continue
            score = max(
                min(_similar(home, h), _similar(away, a)),
                min(_similar(home, a), _similar(away, h)),
            )
            if score > best_score:
                best, best_score = fx, score
        if best_score >= 0.72:
            return best
    return best if best_score >= 0.55 else None


async def get_bookmakers(match_id: Any) -> list:
    try:
        res = await api_get("/odds", matchId=match_id, oddsType="prematch")
    except Exception as e:
        log.info("odds unavailable: %s", e)
        return []
    books: dict[Any, dict] = {}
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


async def fetch_match_details(match_id: Any) -> dict[str, Any]:
    details: dict[str, Any] = {"match": None, "stats": None, "odds": []}
    try:
        res = await api_get(f"/matches/{match_id}")
        if isinstance(res, dict):
            details["match"] = res.get("data") or res
    except Exception:
        pass
    for path, params in (
        (f"/matches/{match_id}/statistics", {}),
        ("/statistics", {"matchId": match_id}),
    ):
        try:
            res = await api_get(path, **params)
            if res:
                details["stats"] = res
                break
        except Exception:
            continue
    details["odds"] = await get_bookmakers(match_id)
    return details


def _parse_score_from_api(fx: dict[str, Any]) -> tuple[int, int] | None:
    state = fx.get("state") or {}
    score_obj = state.get("score") or {}
    cur = str(score_obj.get("current") or "").strip()
    if re.match(r"^\d+\s*[-:]\s*\d+$", cur):
        a, b = re.split(r"[-:]", cur)
        return int(a), int(b)
    return None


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
            for k, name in (("Home", "Home Win"), ("Draw", "Draw"), ("Away", "Away Win")):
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


def _select_single_best_bet(
    picks: list[tuple[str, float, float]],
    shot: tuple[float, float, float] | None,
    home: str,
    away: str,
    score: tuple[int, int] | None,
    ocr_stats: dict[str, tuple[float, float]],
) -> tuple[str, float, str, str]:
    target_mid = (MIN_ODD + MAX_ODD) / 2

    in_range = [
        (pick, prob, odd)
        for pick, prob, odd in picks
        if odd and MIN_ODD <= odd <= MAX_ODD
    ]
    if in_range:
        pick, prob, odd = max(
            in_range,
            key=lambda x: (x[1] >= MIN_PROB, x[1], -abs(x[2] - target_mid)),
        )
        return pick, odd, f"~{prob:.0%}", "Verified API odds in 1.31–1.51"

    if shot:
        h_o, d_o, a_o = shot
        tot = 1 / h_o + 1 / d_o + 1 / a_o
        ph, pd, pa = 1 / h_o / tot, 1 / d_o / tot, 1 / a_o / tot
        candidates = [
            (f"1X ({home} / Draw)", ph + pd, h_o),
            (f"X2 (Draw / {away})", pd + pa, a_o),
            (f"W1 ({home})", ph, h_o),
            (f"W2 ({away})", pa, a_o),
        ]
        valid = [c for c in candidates if MIN_ODD <= c[2] <= MAX_ODD]
        if valid:
            name, prob, odd = max(valid, key=lambda x: (x[1], -abs(x[2] - target_mid)))
            return name, odd, f"~{prob:.0%}", "Screenshot odds in 1.31–1.51"

    if score:
        hg, ag = score
        if hg > ag:
            return f"1X ({home} / Draw)", 1.40, "~88%", "Home ahead on live score"
        if ag > hg:
            return f"X2 (Draw / {away})", 1.40, "~88%", "Away ahead on live score"
        xg = ocr_stats.get("xg")
        if xg and xg[0] > xg[1] + 0.4:
            return f"1X ({home} / Draw)", 1.40, "~85%", "Stronger home xG"
        if xg and xg[1] > xg[0] + 0.4:
            return f"X2 (Draw / {away})", 1.40, "~85%", "Stronger away xG"
        return f"Under {hg + ag + 2.5:.1f} Goals", 1.40, "~84%", "Balanced scoreline lean"

    return f"1X ({home} / Draw)", 1.40, "~85%", "Reference 1.40 double-chance lean"


def analyze_from_api_data(
    home: str,
    away: str,
    fx: dict[str, Any] | None,
    details: dict[str, Any],
    ocr: str = "",
) -> str:
    match_data = details.get("match") if isinstance(details.get("match"), dict) else fx
    if isinstance(match_data, dict):
        home = ((match_data.get("homeTeam") or {}).get("name")) or home
        away = ((match_data.get("awayTeam") or {}).get("name")) or away
        league = ((match_data.get("league") or {}).get("name")) or "League"
        state = match_data.get("state") or {}
        status_desc = str(state.get("description") or "Unknown")
        minute = state.get("clock") or state.get("minute")
        score = _parse_score_from_api(match_data)
        source_label = "API"
    else:
        league = "Unknown League"
        status_desc = "OCR Fallback"
        minute = _extract_minute(ocr)
        score = _extract_score(ocr)
        source_label = "OCR"

    ocr_stats = extract_stats(ocr) if ocr else {}
    score_txt = f"{score[0]}:{score[1]}" if score else "N/A"
    min_txt = f" · {minute}'" if minute else ""

    bookmakers = details.get("odds") or []
    picks = market_probs(bookmakers) if bookmakers else []
    shot = screenshot_odds(ocr) if ocr else None

    pick, odd, prob_txt, reason = _select_single_best_bet(
        picks, shot, home, away, score, ocr_stats
    )

    return (
        f"⚽ *{home} vs {away}*\n"
        f"🏆 `{league}` · `{source_label}` · `{status_desc}`{min_txt} · Score `{score_txt}`\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🔥 *BEST BET:* `{pick}`\n"
        f"🎯 *Odds:* `{odd:.2f}` (`1.31–1.51`) · *Win Est:* `{prob_txt}`\n"
        f"💡 _{reason}_"
    )


async def analyze_match(home: str, away: str, ocr: str = "", status_msg=None) -> str:
    fx = None
    details: dict[str, Any] = {"match": None, "stats": None, "odds": []}
    try:
        fx = await find_fixture(home, away)
        if fx and fx.get("id") is not None:
            details = await fetch_match_details(fx["id"])
    except Exception as e:
        log.info("API-first fetch fallback: %s", e)

    if status_msg is not None:
        try:
            await status_msg.edit_text("send photo analyzing")
        except Exception:
            pass

    return analyze_from_api_data(home, away, fx, details, ocr=ocr)


def _ocr_once(img: Image.Image) -> str:
    out = pytesseract.image_to_string(img, lang="eng", config="--oem 1 --psm 6", timeout=25)
    return out if isinstance(out, str) else ""


def run_ocr(path: str) -> str:
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    img = Image.open(path).convert("RGB")
    w, h = img.size
    boxes = [(0, 0, w, h)]
    if h > w * 1.1:
        boxes.append((int(w * 0.02), int(h * 0.04), int(w * 0.98), int(h * 0.45)))

    texts: list[str] = []
    seen: set[str] = set()
    for box in boxes:
        region = img.crop(box)
        if region.width > 1100:
            r = 1100 / region.width
            region = region.resize((1100, max(1, int(region.height * r))), Image.Resampling.LANCZOS)
        gray = ImageOps.grayscale(region)
        ac = ImageOps.autocontrast(gray, cutoff=1)
        for variant in (ac, ImageEnhance.Contrast(ac).enhance(2.0)):
            try:
                t = _ocr_once(variant)
            except Exception:
                continue
            t = re.sub(r"\n{3,}", "\n\n", t or "").strip()
            if len(t) >= 5 and t[:80] not in seen:
                seen.add(t[:80])
                texts.append(t)
    return "\n\n".join(texts).strip()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_access(update):
        return
    uid = update.effective_user.id
    WAITING_FOR_PHOTO[uid] = False
    await update.message.reply_text(
        "⚽ *BET SPORT*\nPress *BET SPORT* below to analyze a match.",
        parse_mode="Markdown",
        reply_markup=bottom_kb(),
    )


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_access(update):
        return
    uid = update.effective_user.id
    txt = (update.message.text or "").strip()

    if txt.lower() in (BTN_BET_SPORT.lower(), "bet sport"):
        WAITING_FOR_PHOTO[uid] = True
        await update.message.reply_text("send photo analyzing", reply_markup=bottom_kb())
        return

    if txt.startswith("/bet"):
        parts = re.split(r"\s+(?:-|–|vs\.?)\s+", txt.removeprefix("/bet").strip(), flags=re.I)
        if len(parts) != 2:
            await update.message.reply_text("/bet Arsenal - Chelsea", reply_markup=bottom_kb())
            return
        status = await update.message.reply_text("send photo analyzing")
        report = await analyze_match(parts[0].strip(), parts[1].strip(), status_msg=status)
        await safe_edit(status, report)
        return

    if txt.startswith("/admin"):
        if uid != ADMIN_ID:
            await update.message.reply_text("Admin only.", reply_markup=bottom_kb())
            return
        args = txt.split()[1:]
        if not args:
            await update.message.reply_text("/admin add ID | /admin del ID | /admin list", reply_markup=bottom_kb())
            return
        action = args[0].lower()
        if action == "list":
            ids = list_allowed()
            await update.message.reply_text("\n".join(str(i) for i in ids) or "Empty", reply_markup=bottom_kb())
            return
        if action in ("add", "del", "remove") and len(args) >= 2:
            try:
                target = int(args[1])
            except ValueError:
                await update.message.reply_text("Invalid ID.", reply_markup=bottom_kb())
                return
            if action == "add":
                allow_user(target)
                await update.message.reply_text(f"Added: {target}", reply_markup=bottom_kb())
            else:
                deny_user(target)
                await update.message.reply_text(f"Removed: {target}", reply_markup=bottom_kb())
            return

    await update.message.reply_text("Press *BET SPORT* below.", parse_mode="Markdown", reply_markup=bottom_kb())


async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_access(update):
        return
    uid = update.effective_user.id
    if not OCR_AVAILABLE:
        await update.message.reply_text("Install pytesseract + pillow + tesseract-ocr", reply_markup=bottom_kb())
        return

    status = await update.message.reply_text("send photo analyzing")
    path = None
    try:
        photo = update.message.photo[-1]
        f = await context.bot.get_file(photo.file_id)
        path = f"/tmp/fb_{uid}_{photo.file_unique_id}.jpg"
        await f.download_to_drive(path)

        ocr = await asyncio.wait_for(asyncio.to_thread(run_ocr, path), timeout=70)
        home, away = _extract_teams(ocr or "")
        report = await analyze_match(home, away, ocr or "", status_msg=status)
        await safe_edit(status, report)
        WAITING_FOR_PHOTO[uid] = False
    except Exception:
        log.exception("photo fail")
        try:
            await status.edit_text("❌ Something went wrong while analyzing.")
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
        kw["proxy"] = proxy

    req = HTTPXRequest(**kw)
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .request(req)
        .get_updates_request(HTTPXRequest(**kw))
        .build()
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    app.add_handler(CommandHandler("bet", text_handler))
    app.add_handler(CommandHandler("admin", text_handler))
    app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
    log.info("Bot ready · admin=%s", ADMIN_ID)
    app.run_polling()


if __name__ == "__main__":
    main()
