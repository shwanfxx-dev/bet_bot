from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes, MessageHandler, filters
import asyncio
import math
import requests
import json
import os
from datetime import datetime

# ==================== CONFIGURATION ====================
TOKEN = "8718142315:AAGC6HJIohd61szN8LFzKSPH1rtz5-12iUg"
TWELVE_DATA_API_KEY = "682a563ee5d54784acef97d228a52b20"
ADMIN_ID = 6434238864  # ✅ ADMIN ID

# ==================== فایلی بەکارهێنەرەکان ====================
USERS_FILE = "allowed_users.json"

def load_allowed_users():
    """بارکردنی لیستی بەکارهێنەرە ڕێگەپێدراوەکان"""
    if os.path.exists(USERS_FILE):
        try:
            with open(USERS_FILE, 'r') as f:
                return json.load(f)
        except:
            return []
    return []

def save_allowed_users(users):
    """پاشەکەوتکردنی لیستی بەکارهێنەرەکان"""
    with open(USERS_FILE, 'w') as f:
        json.dump(users, f)

def is_user_allowed(user_id):
    """پشکنینی ئەگەر بەکارهێنەر ڕێگەپێدراوە"""
    # ADMIN هەمیشە ڕێگەپێدراوە
    if user_id == ADMIN_ID:
        return True
    
    allowed = load_allowed_users()
    # گۆڕینی هەمووان بۆ string بۆ بەراوردکردن
    return str(user_id) in [str(uid) for uid in allowed]

# ==================== PAIRS MAPPING ====================
PAIR_SYMBOLS = {
    "EUR/USD OTC": "EUR/USD",
    "GBP/JPY OTC": "GBP/JPY",
    "AUD/USD OTC": "AUD/USD",
    "AUD/NZD OTC": "AUD/NZD",
    "USD/BRL OTC": "USD/BRL",
    "EUR/CHF OTC": "EUR/CHF",
    "EUR/JPY OTC": "EUR/JPY",
    "EUR/GBP OTC": "EUR/GBP",
    "AUD/CAD OTC": "AUD/CAD",
    "AUD/CHF OTC": "AUD/CHF",
    "CAD/CHF OTC": "CAD/CHF",
    "CAD/JPY OTC": "CAD/JPY",
    "CHF/JPY OTC": "CHF/JPY",
    "GBP/AUD OTC": "GBP/AUD",
    "GBP/USD OTC": "GBP/USD",
    "USD/CAD OTC": "USD/CAD",
    "USD/CHF OTC": "USD/CHF",
    "USD/JPY OTC": "USD/JPY",
    "USD/MXN OTC": "USD/MXN",
    "NZD/JPY OTC": "NZD/JPY",
    "GBP/NZD OTC": "GBP/NZD"
}

PAIRS = list(PAIR_SYMBOLS.keys())

TIMES = [
    "1 minute", "5 minutes", "10 minutes", "15 minutes",
    "30 minutes", "1 hour", "3 hours", "6 hours", "12 hours"
]

# ==================== API FUNCTIONS ====================
def fetch_market_data(symbol, interval="1min", outputsize=300):
    interval_map = {
        "1 minute": "1min",
        "5 minutes": "5min",
        "10 minutes": "10min",
        "15 minutes": "15min",
        "30 minutes": "30min",
        "1 hour": "1h",
        "3 hours": "3h",
        "6 hours": "6h",
        "12 hours": "12h"
    }
    
    api_interval = interval_map.get(interval, "1min")
    
    url = "https://api.twelvedata.com/time_series"
    params = {
        "apikey": TWELVE_DATA_API_KEY,
        "symbol": symbol,
        "interval": api_interval,
        "outputsize": outputsize,
        "format": "json"
    }
    
    try:
        response = requests.get(url, params=params, timeout=30)
        
        if response.status_code == 200:
            data = response.json()
            
            if "values" in data and len(data["values"]) > 0:
                prices = []
                for candle in data["values"]:
                    prices.append(float(candle["close"]))
                
                prices.reverse()
                
                return {
                    "prices": prices,
                    "current_price": prices[-1] if prices else 1.0,
                    "timestamp": datetime.now(),
                    "symbol": symbol
                }
            else:
                print(f"No data for {symbol}: {data}")
                return None
        else:
            print(f"API Error {response.status_code}: {response.text}")
            return None
            
    except Exception as e:
        print(f"Error fetching data: {e}")
        return None

# ==================== MARKET ANALYZER ====================
class AdvancedMarketAnalyzer:
    def __init__(self):
        self.market_data = {}
    
    def get_market_data(self, pair, timeframe):
        symbol = PAIR_SYMBOLS.get(pair)
        if not symbol:
            return None
        
        cache_key = f"{pair}_{timeframe}"
        
        if cache_key in self.market_data:
            cached = self.market_data[cache_key]
            if (datetime.now() - cached["timestamp"]).seconds < 60:
                return cached
        
        data = fetch_market_data(symbol, timeframe, outputsize=300)
        
        if data:
            self.market_data[cache_key] = data
            return data
        
        return None
    
    def calculate_ema(self, prices, period):
        if len(prices) < period:
            return prices[-1]
        multiplier = 2 / (period + 1)
        ema = prices[0]
        for price in prices[1:]:
            ema = price * multiplier + ema * (1 - multiplier)
        return ema
    
    def calculate_sma(self, prices, period):
        if len(prices) < period:
            return sum(prices) / len(prices)
        return sum(prices[-period:]) / period
    
    def calculate_rsi(self, prices, period=14):
        if len(prices) < period + 1:
            return 50
        
        gains = []
        losses = []
        
        for i in range(1, len(prices)):
            change = prices[i] - prices[i-1]
            if change > 0:
                gains.append(change)
                losses.append(0)
            else:
                gains.append(0)
                losses.append(abs(change))
        
        avg_gain = sum(gains[-period:]) / period
        avg_loss = sum(losses[-period:]) / period
        
        if avg_loss == 0:
            return 70
        
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        return rsi
    
    def calculate_macd(self, prices):
        if len(prices) < 26:
            return {'macd': 0, 'signal': 0, 'histogram': 0}
        
        ema12 = self.calculate_ema(prices, 12)
        ema26 = self.calculate_ema(prices, 26)
        macd = ema12 - ema26
        
        if len(prices) >= 34:
            macd_values = []
            for i in range(30, len(prices)):
                e12 = self.calculate_ema(prices[:i+1], 12)
                e26 = self.calculate_ema(prices[:i+1], 26)
                macd_values.append(e12 - e26)
            
            if len(macd_values) >= 9:
                signal_line = self.calculate_ema(macd_values, 9)
            else:
                signal_line = macd
        else:
            signal_line = macd
        
        return {
            'macd': macd,
            'signal': signal_line,
            'histogram': macd - signal_line
        }
    
    def calculate_bollinger_bands(self, prices, period=20):
        if len(prices) < period:
            return {'upper': prices[-1], 'middle': prices[-1], 'lower': prices[-1], 'width': 0}
        
        sma = self.calculate_sma(prices, period)
        variance = sum((p - sma) ** 2 for p in prices[-period:]) / period
        std_dev = math.sqrt(variance)
        
        return {
            'upper': sma + (2 * std_dev),
            'middle': sma,
            'lower': sma - (2 * std_dev),
            'width': (4 * std_dev) / sma * 100
        }
    
    def calculate_stochastic(self, prices, period=14, smooth=3):
        if len(prices) < period:
            return {'k': 50, 'd': 50}
        
        low = min(prices[-period:])
        high = max(prices[-period:])
        current = prices[-1]
        
        if high == low:
            return {'k': 50, 'd': 50}
        
        k = ((current - low) / (high - low)) * 100
        
        if len(prices) >= period + smooth:
            k_values = []
            for i in range(smooth):
                idx = -period - i
                if idx < 0:
                    continue
                low_i = min(prices[idx:idx+period])
                high_i = max(prices[idx:idx+period])
                if high_i != low_i:
                    k_values.append(((prices[idx+period-1] - low_i) / (high_i - low_i)) * 100)
            
            if k_values:
                d = sum(k_values) / len(k_values)
            else:
                d = k
        else:
            d = k
        
        return {'k': k, 'd': d}
    
    def calculate_ichimoku(self, prices):
        if len(prices) < 26:
            return {'tenkan': prices[-1], 'kijun': prices[-1], 'senkou_a': prices[-1], 'senkou_b': prices[-1]}
        
        tenkan_high = max(prices[-9:])
        tenkan_low = min(prices[-9:])
        tenkan = (tenkan_high + tenkan_low) / 2
        
        kijun_high = max(prices[-26:])
        kijun_low = min(prices[-26:])
        kijun = (kijun_high + kijun_low) / 2
        
        if len(prices) >= 52:
            senkou_b_high = max(prices[-52:])
            senkou_b_low = min(prices[-52:])
            senkou_b = (senkou_b_high + senkou_b_low) / 2
        else:
            senkou_b = kijun
        
        senkou_a = (tenkan + kijun) / 2
        
        return {
            'tenkan': tenkan,
            'kijun': kijun,
            'senkou_a': senkou_a,
            'senkou_b': senkou_b
        }
    
    def calculate_adx(self, prices, period=14):
        if len(prices) < period + 1:
            return {'adx': 25, 'plus_di': 25, 'minus_di': 25}
        
        high = max(prices[-period:])
        low = min(prices[-period:])
        current = prices[-1]
        
        if current > high:
            plus_dm = current - high
            minus_dm = 0
        elif current < low:
            plus_dm = 0
            minus_dm = low - current
        else:
            plus_dm = 0
            minus_dm = 0
        
        tr = (current - low) if (current - low) > 0 else 1
        plus_di = (plus_dm / tr) * 100 if tr > 0 else 25
        minus_di = (minus_dm / tr) * 100 if tr > 0 else 25
        
        if plus_di + minus_di > 0:
            dx = abs(plus_di - minus_di) / (plus_di + minus_di) * 100
        else:
            dx = 0
        
        adx = 25 + (dx * 0.5)
        adx = min(100, max(0, adx))
        
        return {'adx': adx, 'plus_di': plus_di, 'minus_di': minus_di}
    
    def analyze_trend(self, prices):
        if len(prices) < 50:
            return {'direction': 'SIDEWAYS', 'strength': 0, 'signal': 'HOLD'}
        
        ema20 = self.calculate_ema(prices, 20)
        ema50 = self.calculate_ema(prices, 50)
        ema100 = self.calculate_ema(prices, 100) if len(prices) >= 100 else ema50
        current = prices[-1]
        
        price_10_ago = prices[-10] if len(prices) >= 10 else prices[0]
        price_20_ago = prices[-20] if len(prices) >= 20 else prices[0]
        price_50_ago = prices[-50] if len(prices) >= 50 else prices[0]
        
        higher_highs = 0
        higher_lows = 0
        lower_highs = 0
        lower_lows = 0
        
        for i in range(1, min(20, len(prices) - 1)):
            if prices[-i] > prices[-i-1]:
                if prices[-i] > max(prices[-i-5:-i]):
                    higher_highs += 1
                if prices[-i] > min(prices[-i-5:-i]):
                    higher_lows += 1
            else:
                if prices[-i] < max(prices[-i-5:-i]):
                    lower_highs += 1
                if prices[-i] < min(prices[-i-5:-i]):
                    lower_lows += 1
        
        adx = self.calculate_adx(prices, 14)
        macd = self.calculate_macd(prices)
        
        up_score = 0
        down_score = 0
        
        if current > ema20 and current > ema50 and current > ema100:
            up_score += 3
        elif current < ema20 and current < ema50 and current < ema100:
            down_score += 3
        elif current > ema20 and current > ema50:
            up_score += 2
        elif current < ema20 and current < ema50:
            down_score += 2
        elif current > ema20:
            up_score += 1
        else:
            down_score += 1
        
        if current > price_10_ago:
            up_score += 1.5
        else:
            down_score += 1.5
        
        if current > price_20_ago:
            up_score += 1.5
        else:
            down_score += 1.5
        
        if len(prices) >= 50:
            if current > price_50_ago:
                up_score += 2
            else:
                down_score += 2
        
        if higher_highs > lower_highs and higher_lows > lower_lows:
            up_score += 2
        elif lower_highs > higher_highs and lower_lows > higher_lows:
            down_score += 2
        elif higher_highs > lower_highs:
            up_score += 1
        elif lower_highs > higher_highs:
            down_score += 1
        
        if adx['adx'] > 25:
            if adx['plus_di'] > adx['minus_di']:
                up_score += 2
            else:
                down_score += 2
        
        if macd['histogram'] > 0:
            up_score += 1.5
        else:
            down_score += 1.5
        
        total = up_score + down_score
        
        if total > 0:
            up_percent = (up_score / total) * 100
            down_percent = (down_score / total) * 100
        else:
            up_percent = 50
            down_percent = 50
        
        if up_percent > 65:
            direction = "📈 UPTREND"
            signal = "BUY 📈"
            strength = min(100, up_percent)
        elif down_percent > 65:
            direction = "📉 DOWNTREND"
            signal = "SELL 📉"
            strength = min(100, down_percent)
        elif up_percent > 55:
            direction = "↗️ WEAK UPTREND"
            signal = "BUY 📈"
            strength = up_percent
        elif down_percent > 55:
            direction = "↘️ WEAK DOWNTREND"
            signal = "SELL 📉"
            strength = down_percent
        else:
            direction = "➡️ SIDEWAYS"
            signal = "HOLD ⏸️"
            strength = 50
        
        return {
            'direction': direction,
            'signal': signal,
            'strength': round(strength, 1),
            'up_percent': round(up_percent, 1),
            'down_percent': round(down_percent, 1),
            'up_score': round(up_score, 2),
            'down_score': round(down_score, 2),
            'adx': round(adx['adx'], 1)
        }
    
    def analyze_pair(self, pair, timeframe):
        data = self.get_market_data(pair, timeframe)
        
        if not data:
            return {
                'signal': 'ERROR ⚠️',
                'confidence': 0,
                'error': 'Unable to fetch market data'
            }
        
        prices = data['prices']
        current_price = data['current_price']
        
        if len(prices) < 50:
            return {
                'signal': 'ERROR ⚠️',
                'confidence': 0,
                'error': 'Insufficient data for analysis'
            }
        
        trend = self.analyze_trend(prices)
        
        rsi = self.calculate_rsi(prices, 14)
        macd = self.calculate_macd(prices)
        bb = self.calculate_bollinger_bands(prices, 20)
        stoch = self.calculate_stochastic(prices, 14, 3)
        ichimoku = self.calculate_ichimoku(prices)
        adx = self.calculate_adx(prices, 14)
        
        ema20 = self.calculate_ema(prices, 20)
        ema50 = self.calculate_ema(prices, 50)
        
        support = min(prices[-30:])
        resistance = max(prices[-30:])
        
        buy_score = 0
        sell_score = 0
        
        if rsi > 70:
            sell_score += 2.5
        elif rsi < 30:
            buy_score += 2.5
        elif rsi > 60:
            sell_score += 1.5
        elif rsi < 40:
            buy_score += 1.5
        
        if macd['histogram'] > 0:
            buy_score += 2
        else:
            sell_score += 2
        
        if current_price > bb['upper']:
            sell_score += 2
        elif current_price < bb['lower']:
            buy_score += 2
        
        if stoch['k'] > 80:
            sell_score += 1.5
        elif stoch['k'] < 20:
            buy_score += 1.5
        
        if current_price > ichimoku['senkou_a'] and current_price > ichimoku['senkou_b']:
            buy_score += 2
        elif current_price < ichimoku['senkou_a'] and current_price < ichimoku['senkou_b']:
            sell_score += 2
        
        if current_price < support * 1.005:
            buy_score += 2
        elif current_price > resistance * 0.995:
            sell_score += 2
        
        if adx['adx'] > 25:
            if adx['plus_di'] > adx['minus_di']:
                buy_score += 2
            else:
                sell_score += 2
        
        if current_price > ema20 and current_price > ema50:
            buy_score += 2
        elif current_price < ema20 and current_price < ema50:
            sell_score += 2
        
        if trend['strength'] > 60:
            if trend['direction'] == "📈 UPTREND":
                buy_score += 3
            elif trend['direction'] == "📉 DOWNTREND":
                sell_score += 3
            elif trend['direction'] == "↗️ WEAK UPTREND":
                buy_score += 1.5
            elif trend['direction'] == "↘️ WEAK DOWNTREND":
                sell_score += 1.5
        
        buy_score = buy_score * 0.92
        
        if buy_score > sell_score:
            signal = "BUY 📈"
            diff = buy_score - sell_score
            total = buy_score + sell_score
            if total > 0:
                confidence = 55 + (diff / total) * 40
            else:
                confidence = 55
        else:
            signal = "SELL 📉"
            diff = sell_score - buy_score
            total = buy_score + sell_score
            if total > 0:
                confidence = 55 + (diff / total) * 40
            else:
                confidence = 55
        
        confidence = max(55, min(95, confidence))
        
        return {
            'signal': signal,
            'confidence': round(confidence, 1),
            'current_price': round(current_price, 5),
            'symbol': data.get('symbol', pair)
        }

# ==================== TELEGRAM BOT ====================
analyzer = AdvancedMarketAnalyzer()

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    
    # پشکنینی ڕێگەپێدان
    if not is_user_allowed(chat_id):
        await update.message.reply_text(
            "⛔ **Access Denied!**\n\n"
            "You don't have permission to use this bot.\n"
            "Please contact the administrator.",
            parse_mode='Markdown'
        )
        return
    
    if 'bot_messages' in context.user_data:
        for msg_id in context.user_data['bot_messages']:
            try:
                await context.bot.delete_message(chat_id=chat_id, message_id=msg_id)
            except:
                pass
        context.user_data['bot_messages'] = []
    
    kb = []
    
    if chat_id == ADMIN_ID:
        kb.append([InlineKeyboardButton("👑 ADDMIN", callback_data="admin_panel")])
    
    row = []
    for i, p in enumerate(PAIRS):
        display_name = p.replace(" OTC", "")
        row.append(InlineKeyboardButton(display_name, callback_data=f"pair|{p}"))
        if len(row) == 3 or i == len(PAIRS) - 1:
            kb.append(row)
            row = []
    
    msg = await update.message.reply_text(
        "📊 **SIGNAL QUOTEX VIP**\n\n"
        "🔹 Choose a currency pair:",
        reply_markup=InlineKeyboardMarkup(kb),
        parse_mode='Markdown'
    )
    
    if 'bot_messages' not in context.user_data:
        context.user_data['bot_messages'] = []
    context.user_data['bot_messages'].append(msg.message_id)

async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    chat_id = q.message.chat.id
    
    if chat_id != ADMIN_ID:
        await q.answer("⛔ You are not authorized!", show_alert=True)
        return
    
    await q.answer()
    
    kb = [
        [InlineKeyboardButton("➕ ID Activity", callback_data="admin_activity")],
        [InlineKeyboardButton("❌ ID Kick", callback_data="admin_kick")],
        [InlineKeyboardButton("📋 Show All Users", callback_data="admin_list")],
        [InlineKeyboardButton("🔙 Back", callback_data="back_to_main")]
    ]
    
    await q.message.edit_text(
        "👑 **ADMIN PANEL**\n\n"
        "• ID Activity: Add a user to allowed list\n"
        "• ID Kick: Remove a user from allowed list\n"
        "• Show All Users: View all allowed users",
        reply_markup=InlineKeyboardMarkup(kb),
        parse_mode='Markdown'
    )

async def admin_activity(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    chat_id = q.message.chat.id
    
    if chat_id != ADMIN_ID:
        await q.answer("⛔ Not authorized!", show_alert=True)
        return
    
    await q.answer()
    
    await q.message.edit_text(
        "➕ **Add User - ID Activity**\n\n"
        "Please send the Telegram ID of the user you want to allow.\n\n"
        "Example: `6434238864`\n\n"
        "Type /cancel to cancel.",
        parse_mode='Markdown'
    )
    
    context.user_data['awaiting_id'] = 'add_user'

async def admin_kick(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    chat_id = q.message.chat.id
    
    if chat_id != ADMIN_ID:
        await q.answer("⛔ Not authorized!", show_alert=True)
        return
    
    await q.answer()
    
    await q.message.edit_text(
        "❌ **Remove User - ID Kick**\n\n"
        "Please send the Telegram ID of the user you want to remove.\n\n"
        "Example: `6434238864`\n\n"
        "Type /cancel to cancel.",
        parse_mode='Markdown'
    )
    
    context.user_data['awaiting_id'] = 'remove_user'

async def admin_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    chat_id = q.message.chat.id
    
    if chat_id != ADMIN_ID:
        await q.answer("⛔ Not authorized!", show_alert=True)
        return
    
    await q.answer()
    
    users = load_allowed_users()
    
    if users:
        user_list = "\n".join([f"• `{uid}`" for uid in users])
        text = f"📋 **Allowed Users**\n\n{user_list}\n\nTotal: {len(users)} users"
    else:
        text = "📋 **Allowed Users**\n\nNo users allowed yet."
    
    kb = [[InlineKeyboardButton("🔙 Back", callback_data="admin_panel")]]
    
    await q.message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(kb),
        parse_mode='Markdown'
    )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    
    if chat_id != ADMIN_ID:
        return
    
    text = update.message.text
    
    if text == "/cancel":
        context.user_data.pop('awaiting_id', None)
        await update.message.reply_text("✅ Cancelled.")
        return
    
    if 'awaiting_id' not in context.user_data:
        return
    
    action = context.user_data['awaiting_id']
    user_id = text.strip()
    
    if not user_id.isdigit():
        await update.message.reply_text("❌ Invalid ID! Please send a valid numeric ID.")
        return
    
    user_id = int(user_id)
    allowed_users = load_allowed_users()
    
    # گۆڕینی هەمووان بۆ string بۆ بەراوردکردن
    allowed_users_str = [str(uid) for uid in allowed_users]
    
    if action == 'add_user':
        if str(user_id) in allowed_users_str:
            await update.message.reply_text(f"⚠️ User `{user_id}` is already allowed.", parse_mode='Markdown')
        else:
            allowed_users.append(user_id)
            save_allowed_users(allowed_users)
            await update.message.reply_text(f"✅ User `{user_id}` has been added successfully!", parse_mode='Markdown')
    
    elif action == 'remove_user':
        if str(user_id) not in allowed_users_str:
            await update.message.reply_text(f"⚠️ User `{user_id}` is not in the allowed list.", parse_mode='Markdown')
        else:
            allowed_users.remove(user_id)
            save_allowed_users(allowed_users)
            await update.message.reply_text(f"❌ User `{user_id}` has been removed successfully!", parse_mode='Markdown')
    
    context.user_data.pop('awaiting_id', None)

async def back_to_main(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    chat_id = q.message.chat.id
    
    await q.answer()
    
    if 'bot_messages' in context.user_data:
        for msg_id in context.user_data['bot_messages']:
            try:
                await context.bot.delete_message(chat_id=chat_id, message_id=msg_id)
            except:
                pass
        context.user_data['bot_messages'] = []
    
    kb = []
    
    if chat_id == ADMIN_ID:
        kb.append([InlineKeyboardButton("👑 ADDMIN", callback_data="admin_panel")])
    
    row = []
    for i, p in enumerate(PAIRS):
        display_name = p.replace(" OTC", "")
        row.append(InlineKeyboardButton(display_name, callback_data=f"pair|{p}"))
        if len(row) == 3 or i == len(PAIRS) - 1:
            kb.append(row)
            row = []
    
    await q.message.edit_text(
        "📊 **SIGNAL QUOTEX VIP**\n\n"
        "🔹 Choose a currency pair:",
        reply_markup=InlineKeyboardMarkup(kb),
        parse_mode='Markdown'
    )

async def cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    chat_id = q.message.chat.id
    
    # پشکنینی ڕێگەپێدان
    if not is_user_allowed(chat_id):
        await q.answer("⛔ Access Denied!", show_alert=True)
        return
    
    await q.answer()
    
    if q.data == "admin_panel":
        await admin_panel(update, context)
        return
    
    if q.data == "admin_activity":
        await admin_activity(update, context)
        return
    
    if q.data == "admin_kick":
        await admin_kick(update, context)
        return
    
    if q.data == "admin_list":
        await admin_list(update, context)
        return
    
    if q.data == "back_to_main":
        await back_to_main(update, context)
        return
    
    if q.data == "back_to_start":
        await start(update, context)
        return
    
    if q.data == "back_to_times":
        pair = context.user_data.get("pair", "EUR/USD OTC")
        await show_time_menu(q, pair, context)
        return
    
    kind, *rest = q.data.split("|", 1)
    
    if kind == "pair":
        context.user_data["pair"] = rest[0]
        await show_time_menu(q, rest[0], context)
    
    elif kind == "time":
        pair = context.user_data.get("pair", "EUR/USD OTC")
        timeframe = rest[0]
        
        if 'bot_messages' in context.user_data:
            for msg_id in context.user_data['bot_messages']:
                try:
                    await context.bot.delete_message(chat_id=chat_id, message_id=msg_id)
                except:
                    pass
            context.user_data['bot_messages'] = []
        
        msg = await q.message.reply_text("⏳ **Analyzing...**")
        context.user_data['bot_messages'].append(msg.message_id)
        
        await asyncio.sleep(1.5)
        
        analysis = analyzer.analyze_pair(pair, timeframe)
        
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=msg.message_id)
        except:
            pass
        
        if 'error' in analysis:
            signal_message = (
                "⚠️ **Error**\n"
                "```\n"
                f"{analysis['error']}\n"
                "```\n\n"
                f"💠 Asset: {pair.replace(' OTC', '')}\n"
                f"⏱ Time: {timeframe}"
            )
        else:
            display_pair = pair.replace(" OTC", "")
            signal_message = (
                f"🧭 Signal: {analysis['signal']}\n\n"
                f"💠 Asset: {display_pair}\n"
                f"⏱ Timeframe: {timeframe}"
            )
        
        msg2 = await q.message.reply_text(
            signal_message,
            parse_mode='Markdown'
        )
        context.user_data['bot_messages'].append(msg2.message_id)
        
        kb_back = [[InlineKeyboardButton("🔙 Back", callback_data="back_to_times")]]
        msg3 = await q.message.reply_text(
            "─────────────",
            reply_markup=InlineKeyboardMarkup(kb_back)
        )
        context.user_data['bot_messages'].append(msg3.message_id)

async def show_time_menu(q, pair, context):
    chat_id = q.message.chat.id
    
    if 'bot_messages' in context.user_data:
        for msg_id in context.user_data['bot_messages']:
            try:
                await context.bot.delete_message(chat_id=chat_id, message_id=msg_id)
            except:
                pass
        context.user_data['bot_messages'] = []
    
    kb = []
    row = []
    for i, t in enumerate(TIMES):
        row.append(InlineKeyboardButton(t, callback_data=f"time|{t}"))
        if len(row) == 3 or i == len(TIMES) - 1:
            kb.append(row)
            row = []
    
    kb.append([InlineKeyboardButton("🔙 Back", callback_data="back_to_start")])
    
    display_pair = pair.replace(" OTC", "")
    msg = await q.message.reply_text(
        f"💠 Asset: {display_pair}\n\n"
        "⏱ Select Time:",
        reply_markup=InlineKeyboardMarkup(kb),
        parse_mode='Markdown'
    )
    
    if 'bot_messages' not in context.user_data:
        context.user_data['bot_messages'] = []
    context.user_data['bot_messages'].append(msg.message_id)

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop('awaiting_id', None)
    await update.message.reply_text("✅ Cancelled.")

# ==================== MAIN ====================
app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("cancel", cancel))
app.add_handler(CallbackQueryHandler(cb))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

print("🚀 SIGNAL QUOTEX VIP Bot is running...")
print(f"👑 Admin ID: {ADMIN_ID}")
print(f"📊 Using Twelve Data API Key: {TWELVE_DATA_API_KEY[:15]}...")
print(f"💱 Monitoring {len(PAIRS)} currency pairs")
print("🔐 Only Admin and allowed users can use the bot")
print(f"📋 Allowed users: {len(load_allowed_users())}")
app.run_polling()
