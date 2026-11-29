import os
import discord
from discord.ext import commands, tasks
import yfinance as yf
import pandas as pd
import asyncio
import nest_asyncio
import time
import random
import requests
import ccxt
import io
from collections import defaultdict
from flask import Flask
from threading import Thread
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
import xml.etree.ElementTree as ET
import finnhub
import numpy as np
from dotenv import load_dotenv
from ml_engine import ml_engine

load_dotenv()
nest_asyncio.apply()

SCHEMA_VERSION = "V10.0"
NY_TZ = ZoneInfo("America/New_York")

print(
    "⚡ Initialisation de Symbiosis Algorithm Trading V10.0 "
    "(100 Bots | 20 Marchés | Hybride 5m vs 15m/1h | Gardien TP/SL 2m | Audit 12 Sections)...",
    flush=True
)
analyzer = SentimentIntensityAnalyzer()
binance = ccxt.binance({'enableRateLimit': True})

# --- SERVEUR WEB (Render / Keep-Alive) ---
app = Flask('')

@app.route('/')
def home():
    return "🟢 Symbiosis Algorithm Trading V10.0 (100 Bots | 20 Marchés | Hybride 5m/15m | Audit V10) Online."

def run():
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port)

def keep_alive():
    Thread(target=run, daemon=True).start()

# --- CONFIGURATION SÉCURISÉE ---
TOKEN = os.getenv('DISCORD_TOKEN')
CHANNEL_ID = int(os.getenv('DISCORD_CHANNEL_ID', '0'))
JSONBIN_ID = os.getenv('JSONBIN_ID')
JSONBIN_KEY = os.getenv('JSONBIN_KEY')
FINNHUB_KEY = os.getenv('FINNHUB_KEY')
finnhub_client = finnhub.Client(api_key=FINNHUB_KEY) if FINNHUB_KEY else None


# =====================================================================
# UNIVERS V10.0 : 20 MARCHÉS MONDIAUX À TRÈS FORT VOLUME
# =====================================================================
ASSETS = {
    # 1. Crypto Majeures 24/7 (3)
    'Bitcoin':     'BTC/USDT',
    'Ethereum':    'ETH/USDT',
    'Solana':      'SOL/USDT',
    # 2. Grands Indices Américains (2)
    'S&P 500':     'SPY',
    'Nasdaq 100':  'QQQ',
    # 3. Matières Premières Stratégiques (4)
    'Or':          'GC=F',
    'Argent':      'SI=F',
    'Crude Oil':   'CL=F',
    'Platine':     'PL=F',
    # 4. Actions US Mega-Volume (11)
    'NVIDIA':      'NVDA',
    'Tesla':       'TSLA',
    'Apple':       'AAPL',
    'Microsoft':   'MSFT',
    'Amazon':      'AMZN',
    'Meta':        'META',
    'Alphabet':    'GOOGL',
    'AMD':         'AMD',
    'Palantir':    'PLTR',
    'Coinbase':    'COIN',
    'Broadcom':    'AVGO',
}

CRYPTO_ASSETS = {'Bitcoin', 'Ethereum', 'Solana'}
FUTURES_ASSETS = {'Or', 'Argent', 'Crude Oil', 'Platine'}
INDEX_ASSETS = {'S&P 500', 'Nasdaq 100'}
US_STOCK_ASSETS = {
    'NVIDIA', 'Tesla', 'Apple', 'Microsoft', 'Amazon',
    'Meta', 'Alphabet', 'AMD', 'Palantir', 'Coinbase', 'Broadcom'
}
US_EQUITY_SESSION_ASSETS = INDEX_ASSETS | US_STOCK_ASSETS

ASSET_CLASS = {}
for _a in ASSETS:
    if _a in CRYPTO_ASSETS:
        ASSET_CLASS[_a] = 'Crypto'
    elif _a in INDEX_ASSETS:
        ASSET_CLASS[_a] = 'Indices US'
    elif _a in FUTURES_ASSETS:
        ASSET_CLASS[_a] = 'Matières Premières'
    else:
        ASSET_CLASS[_a] = 'Actions US'

# CORRECTIF #1 : Leviers institutionnels réalistes (fini le 15x-20x destructeur de frais)
LEVERAGE_MAP = {
    'Bitcoin': 5, 'Ethereum': 4, 'Solana': 4,
    'S&P 500': 5, 'Nasdaq 100': 5,
    'Or': 6, 'Argent': 5, 'Crude Oil': 5, 'Platine': 4,
    'NVIDIA': 3, 'Apple': 3, 'Microsoft': 3, 'Amazon': 3,
    'Meta': 3, 'Alphabet': 3, 'AMD': 3, 'Broadcom': 3,
    'Tesla': 2, 'Palantir': 2, 'Coinbase': 2,
}

# ETFs temps réel Finnhub pour croiser/fiabiliser le prix spot des Futures COMEX/NYMEX
REALTIME_FINNHUB_QUOTE_MAP = {
    'S&P 500': 'SPY', 'Nasdaq 100': 'QQQ',
    'NVIDIA': 'NVDA', 'Tesla': 'TSLA', 'Apple': 'AAPL', 'Microsoft': 'MSFT',
    'Amazon': 'AMZN', 'Meta': 'META', 'Alphabet': 'GOOGL', 'AMD': 'AMD',
    'Palantir': 'PLTR', 'Coinbase': 'COIN', 'Broadcom': 'AVGO',
}

FRAIS_EXCHANGE = 0.0002    # 0.02% Maker fee
SPREAD = 0.00025           # 0.025% sur actifs ultra-liquides
SLIPPAGE = 0.00035         # 0.035%
FUNDING_RATE_DAY = 0.0004  # 0.04% / jour
COUT_PAR_LEG = FRAIS_EXCHANGE + SPREAD + SLIPPAGE  # 0.0008 (0.08% par leg, 0.16% A/R)

INITIAL_BOT_CAPITAL = 300.0
MARGIN_PER_TRADE = 0.22       # 22% du capital réel par trade
SIGNAL_THRESHOLD = 70         # Seuil de confluence calibré V10.0
MAX_POSITIONS_PER_BOT = 2     # Jusqu'à 2 positions sur actifs décorrélés (univers 20 marchés)
INCUBATION_DAYS = 10          # 10 jours d'observation avant l'entrée en chasse des Méta-Bots
COOLDOWN_WIN_SECONDS = 1800   # 30 min après un gain
COOLDOWN_LOSS_SECONDS = 3600  # 60 min après une perte

# Planchers d'ATR distincts selon le mode d'horizon (garantit que 1 ATR >> frais A/R)
MIN_ATR_FLOOR_5M_PCT = 0.28   # Exige au moins 0.28% d'ATR en 5m (frais A/R = 0.16%)
MIN_ATR_FLOOR_15M_PCT = 0.48  # Exige au moins 0.48% d'ATR en 15m (frais < 1/3 d'ATR !)

# Paramètres TP / SL / Trailing recalibrés V10.0 (Correctif #2)
SL_ATR_MULT = 1.85
TP1_ATR_MULT = 2.10
TP1_CLOSE_FRAC = 0.35         # On sécurise 35% au TP1 et on laisse courir 65% vers TP2 !
TP2_ATR_MULT = 4.40
TRAIL_ACTIVATE_ATR = 2.50     # Trailing activé seulement APRÈS TP1 (+2.5 ATR)
TRAIL_DIST_ATR = 1.75

FINNHUB_SYMBOLS = {
    'Bitcoin': ['IBIT', 'MSTR', 'COIN'],
    'Ethereum': ['ETHA', 'COIN'],
    'Solana': ['COIN', 'HOOD'],
    'S&P 500': ['SPY'],
    'Nasdaq 100': ['QQQ'],
    'Or': ['GLD', 'NEM'],
    'Argent': ['SLV', 'PAAS'],
    'Crude Oil': ['USO', 'XOM', 'CVX'],
    'Platine': ['PPLT', 'SBSW'],
    'NVIDIA': ['NVDA'],
    'Tesla': ['TSLA'],
    'Apple': ['AAPL'],
    'Microsoft': ['MSFT'],
    'Amazon': ['AMZN'],
    'Meta': ['META'],
    'Alphabet': ['GOOGL'],
    'AMD': ['AMD'],
    'Palantir': ['PLTR'],
    'Coinbase': ['COIN'],
    'Broadcom': ['AVGO'],
}

TICKER_TO_NAME = {v: k for k, v in ASSETS.items()}

RSS_FALLBACK = {
    'Bitcoin':   'https://news.google.com/rss/search?q=Bitcoin+BTC&hl=en&gl=US&ceid=US:en',
    'Ethereum':  'https://news.google.com/rss/search?q=Ethereum+ETH+crypto&hl=en&gl=US&ceid=US:en',
    'Solana':    'https://news.google.com/rss/search?q=Solana+SOL+crypto&hl=en&gl=US&ceid=US:en',
    'S&P 500':   'https://news.google.com/rss/search?q=S%26P+500+Wall+Street+Fed&hl=en&gl=US&ceid=US:en',
    'Nasdaq 100':'https://news.google.com/rss/search?q=Nasdaq+100+tech+stocks&hl=en&gl=US&ceid=US:en',
    'Or':        'https://news.google.com/rss/search?q=gold+price+XAU&hl=en&gl=US&ceid=US:en',
    'Argent':    'https://news.google.com/rss/search?q=silver+price+XAG&hl=en&gl=US&ceid=US:en',
    'Crude Oil': 'https://news.google.com/rss/search?q=crude+oil+WTI+OPEC&hl=en&gl=US&ceid=US:en',
    'Platine':   'https://news.google.com/rss/search?q=platinum+price&hl=en&gl=US&ceid=US:en',
    'NVIDIA':    'https://news.google.com/rss/search?q=NVIDIA+NVDA+stock+AI&hl=en&gl=US&ceid=US:en',
    'Tesla':     'https://news.google.com/rss/search?q=Tesla+TSLA+stock&hl=en&gl=US&ceid=US:en',
    'Apple':     'https://news.google.com/rss/search?q=Apple+AAPL+stock&hl=en&gl=US&ceid=US:en',
    'Microsoft': 'https://news.google.com/rss/search?q=Microsoft+MSFT+stock&hl=en&gl=US&ceid=US:en',
    'Amazon':    'https://news.google.com/rss/search?q=Amazon+AMZN+stock&hl=en&gl=US&ceid=US:en',
    'Meta':      'https://news.google.com/rss/search?q=Meta+Platforms+META+stock&hl=en&gl=US&ceid=US:en',
    'Alphabet':  'https://news.google.com/rss/search?q=Alphabet+Google+GOOGL+stock&hl=en&gl=US&ceid=US:en',
    'AMD':       'https://news.google.com/rss/search?q=AMD+stock+chips&hl=en&gl=US&ceid=US:en',
    'Palantir':  'https://news.google.com/rss/search?q=Palantir+PLTR+stock&hl=en&gl=US&ceid=US:en',
    'Coinbase':  'https://news.google.com/rss/search?q=Coinbase+COIN+stock&hl=en&gl=US&ceid=US:en',
    'Broadcom':  'https://news.google.com/rss/search?q=Broadcom+AVGO+stock&hl=en&gl=US&ceid=US:en',
}


# =====================================================================
# AGENT WEB INTÉGRÉ : SCRUTATION DES INITIÉS (SEC FORM 4 DIRECT + WHALES)
# =====================================================================
class InsiderEngine:
    CACHE_TTL = 4 * 3600  # Cache 4h pour couvrir 20 marchés sans saturer le quota Finnhub

    INSIDER_PROXIES = {
        'Or':         ['NEM', 'GOLD', 'AEM'],
        'Argent':     ['PAAS', 'AG', 'WPM'],
        'Platine':    ['SBSW', 'PLG'],
        'Crude Oil':  ['XOM', 'CVX', 'OXY'],
        'Bitcoin':    ['MSTR', 'COIN', 'MARA'],
        'Ethereum':   ['COIN', 'HOOD'],
        'Solana':     ['COIN', 'HOOD'],
        'S&P 500':    ['MSFT', 'AAPL', 'NVDA', 'JPM'],
        'Nasdaq 100': ['NVDA', 'AAPL', 'MSFT', 'META'],
        # Actions US : inspection directe du vrai formulaire SEC Form 4 de l'entreprise !
        'NVIDIA':     ['NVDA'],
        'Tesla':      ['TSLA'],
        'Apple':      ['AAPL'],
        'Microsoft':  ['MSFT'],
        'Amazon':     ['AMZN'],
        'Meta':       ['META'],
        'Alphabet':   ['GOOGL'],
        'AMD':        ['AMD'],
        'Palantir':   ['PLTR'],
        'Coinbase':   ['COIN'],
        'Broadcom':   ['AVGO'],
    }

    def __init__(self, fh_client):
        self.client = fh_client
        self.cache = {}

    def analyze_insiders(self, asset_name: str, binance_client=None) -> tuple[float, dict]:
        now = time.time()
        cached = self.cache.get(asset_name)
        if cached and (now - cached['timestamp']) < self.CACHE_TTL:
            return cached['score'], cached['details']

        empty_det = {
            'score': 0.0, 'buy_usd': 0.0, 'sell_usd': 0.0,
            'buyers_count': 0, 'sellers_count': 0, 'mspr_avg': 0.0,
            'ob_imbalance_pct': 0.0, 'notable_trades': []
        }
        if not self.client and asset_name not in CRYPTO_ASSETS:
            return 0.0, empty_det

        tickers = self.INSIDER_PROXIES.get(asset_name, [])
        today_str = datetime.now().strftime('%Y-%m-%d')
        from_30d = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
        from_90d = (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')

        total_buy_usd = 0.0
        total_sell_usd = 0.0
        unique_buyers = set()
        unique_sellers = set()
        mspr_values = []
        notable_trades = []

        if self.client:
            for sym in tickers:
                try:
                    tx_resp = self.client.stock_insider_transactions(sym, _from=from_30d, to=today_str)
                    transactions = tx_resp.get('data', []) if isinstance(tx_resp, dict) else []

                    for tx in transactions:
                        code = str(tx.get('transactionCode', '')).upper().strip()
                        change = float(tx.get('change', 0) or 0)
                        price = float(tx.get('transactionPrice', 0) or 0)
                        insider_name = tx.get('name', 'Dirigeant')
                        usd_val = abs(change * price)
                        if usd_val < 25000:
                            continue

                        if code == 'P' and change > 0:
                            total_buy_usd += usd_val
                            unique_buyers.add(f"{sym}:{insider_name}")
                            if usd_val >= 100000:
                                notable_trades.append(f"🟢 ACHAT {sym} par {insider_name} ({usd_val:,.0f}$)")
                        elif code == 'S' and change < 0:
                            total_sell_usd += usd_val
                            unique_sellers.add(f"{sym}:{insider_name}")
                            if usd_val >= 1000000:
                                notable_trades.append(f"🔴 VENTE {sym} par {insider_name} ({usd_val:,.0f}$)")

                    sent_resp = self.client.stock_insider_sentiment(sym, _from=from_90d, to=today_str)
                    sent_data = sent_resp.get('data', []) if isinstance(sent_resp, dict) else []
                    if sent_data:
                        latest_mspr = float(sent_data[-1].get('mspr', 0) or 0)
                        mspr_values.append(max(-1.0, min(1.0, latest_mspr / 100.0)))
                except Exception:
                    pass

        # Pondération asymétrique : un achat sur fonds propres (Code P) en Big Tech US
        # a 4x plus de valeur informationnelle qu'une vente de stock-options programmée (10b5-1).
        buy_mult = 4.0 if asset_name in US_EQUITY_SESSION_ASSETS else 2.8
        weighted_buy = total_buy_usd * buy_mult
        weighted_sell = total_sell_usd * 1.0
        total_flow = weighted_buy + weighted_sell
        flow_score = (weighted_buy - weighted_sell) / total_flow if total_flow > 0 else 0.0

        cluster_bonus = 0.25 if len(unique_buyers) >= 3 else (0.12 if len(unique_buyers) == 2 else 0.0)
        if len(unique_sellers) >= 6 and len(unique_buyers) == 0:
            cluster_bonus = -0.18

        mspr_avg = sum(mspr_values) / len(mspr_values) if mspr_values else 0.0

        ob_imbalance = 0.0
        if asset_name in CRYPTO_ASSETS and binance_client is not None:
            try:
                pair = ASSETS[asset_name]
                ob = binance_client.fetch_order_book(pair, limit=50)
                bid_vol = sum(b[0] * b[1] for b in ob['bids'][:50])
                ask_vol = sum(a[0] * a[1] for a in ob['asks'][:50])
                if (bid_vol + ask_vol) > 0:
                    ob_imbalance = (bid_vol - ask_vol) / (bid_vol + ask_vol)
            except Exception:
                ob_imbalance = 0.0

        if asset_name in CRYPTO_ASSETS:
            final_score = (flow_score * 0.35) + (mspr_avg * 0.20) + (ob_imbalance * 0.45) + cluster_bonus
        else:
            final_score = (flow_score * 0.65) + (mspr_avg * 0.35) + cluster_bonus

        final_score = max(-1.0, min(1.0, round(final_score, 4)))
        details = {
            'score': final_score,
            'buy_usd': total_buy_usd,
            'sell_usd': total_sell_usd,
            'buyers_count': len(unique_buyers),
            'sellers_count': len(unique_sellers),
            'mspr_avg': round(mspr_avg * 100, 1),
            'ob_imbalance_pct': round(ob_imbalance * 100, 1),
            'notable_trades': notable_trades[:3]
        }
        self.cache[asset_name] = {'score': final_score, 'details': details, 'timestamp': now}
        return final_score, details

insider_engine = InsiderEngine(finnhub_client)


# =====================================================================
# GESTION DES HORAIRES (NYSE/NASDAQ, FUTURES CME, CRYPTO 24/7) & SESSIONS
# =====================================================================
def get_current_session_label() -> str:
    now_utc = datetime.now(timezone.utc)
    if now_utc.weekday() >= 5:
        return "WEEKEND_CRYPTO"
    now_ny = now_utc.astimezone(NY_TZ)
    ny_mins = now_ny.hour * 60 + now_ny.minute
    if 570 <= ny_mins < 660:    # 09:30 - 11:00 NY
        return "US_OPEN_930_1100"
    if 660 <= ny_mins < 870:    # 11:00 - 14:30 NY
        return "US_MIDDAY"
    if 870 <= ny_mins < 960:    # 14:30 - 16:00 NY
        return "US_POWER_HOUR"
    h = now_utc.hour
    if 7 <= h < 13:
        return "LONDON_MORNING"
    return "ASIA_NIGHT"

def is_market_open(asset_name: str) -> bool:
    if asset_name in CRYPTO_ASSETS:
        return True

    now_utc = datetime.now(timezone.utc)
    weekday = now_utc.weekday()

    if asset_name in US_EQUITY_SESSION_ASSETS:
        now_ny = now_utc.astimezone(NY_TZ)
        if now_ny.weekday() >= 5:
            return False
        mins = now_ny.hour * 60 + now_ny.minute
        return 570 <= mins < 960  # 09:30 à 16:00 heure de New York (gère EST/EDT auto)

    if asset_name in FUTURES_ASSETS:
        hour = now_utc.hour
        if weekday == 4 and hour >= 22:
            return False
        if weekday == 5:
            return False
        if weekday == 6 and hour < 22:
            return False
        return True

    return True

def can_open_new_trade(asset_name: str, bot_name: str) -> bool:
    if not is_market_open(asset_name):
        return False

    now_utc = datetime.now(timezone.utc)
    weekday = now_utc.weekday()
    hour = now_utc.hour

    if asset_name in FUTURES_ASSETS:
        if weekday == 4 and hour >= 19:
            return False
        if weekday == 6 and hour < 23:
            return False

    if asset_name in US_EQUITY_SESSION_ASSETS:
        now_ny = now_utc.astimezone(NY_TZ)
        mins = now_ny.hour * 60 + now_ny.minute
        # Évite les 5 premières minutes de spread chaotique et les 20 dernières minutes avant le gap overnight
        if mins < 575 or mins >= 940:
            return False

    if "Killzone" in bot_name:
        now_ny = now_utc.astimezone(NY_TZ)
        ny_mins = now_ny.hour * 60 + now_ny.minute
        in_london_open = (7 <= hour < 11)
        in_ny_open = (570 <= ny_mins < 690)  # 09:30 - 11:30 NY
        if not (in_london_open or in_ny_open):
            return False

    return True

def is_pre_close_shield_window(asset_name: str, pos_horizon: str = '15M') -> bool:
    now_utc = datetime.now(timezone.utc)
    if asset_name in FUTURES_ASSETS:
        return now_utc.weekday() == 4 and now_utc.hour == 21
    if asset_name in US_EQUITY_SESSION_ASSETS:
        now_ny = now_utc.astimezone(NY_TZ)
        mins = now_ny.hour * 60 + now_ny.minute
        # Vendredi soir pour tous, ou chaque soir à 15h50 NY pour les scalps 5M exposés au gap overnight
        if now_ny.weekday() == 4 and mins >= 948:
            return True
        if pos_horizon == '5M' and mins >= 950:
            return True
    return False


intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents)
bot.remove_command('help')

def create_pb(value, min_val, max_val, length=10):
    value = max(min_val, min(value, max_val))
    percent = (value - min_val) / (max_val - min_val) if max_val > min_val else 0
    return "█" * int(length * percent) + "░" * (length - int(length * percent))


# =====================================================================
# GÉNÉRATION DES 100 BOTS V10.0 (MODE HYBRIDE : 5M vs 15M vs ADAPTATIF)
# =====================================================================
TRADER_PROFILES = {}
BOT_META = {}

def register_bot(name, weights, mode, famille, stars_val, desc, horizon_pref='HYBRID', meta_type=None, lr=0.0, special=None):
    TRADER_PROFILES[name] = dict(weights)
    BOT_META[name] = {
        "stars": stars_val,
        "famille": famille,
        "mode": mode,                  # 'CONFIRM', 'RETOURN', 'CAMELEON', 'META', 'TEMOIN'
        "horizon_pref": horizon_pref,  # '5M', '15M', ou 'HYBRID' (choisit 5M/15M par actif !)
        "desc": desc,
        "meta_type": meta_type,
        "lr": lr,
        "special": special,
        "initial_weights": dict(weights)
    }

# ── 1. FAMILLE CONFIRMATION, INSIDERS & RELATIVE STRENGTH US (22 Bots : 9 en 5M, 9 en 15M, 4 en HYBRID) ──
CONFIRM_SPECS = [
    ("Kelly_Optimizer_V7_Confirm",    {"ema":0.25,"rsi":0.20,"stoch":0.10,"macd":0.25,"bb":0.10,"news":0.10}, 5.0, '15M', None, "Champion historique V7 recalibré en Swing 15m/1h avec vrai Kelly."),
    ("Opti_Data_Driven_Confirm",      {"ema":0.25,"macd":0.25,"rsi":0.25,"news":0.25}, 5.0, '5M', None, "Équilibre 4 piliers en mode confirmation rapide 5m."),
    ("Insider_SEC_Whale_Confirm",     {"insider":0.45,"obv":0.30,"ema":0.25}, 5.0, '15M', "INSIDER", "Suit les achats directs SEC Form 4 (NVDA, MSFT...) en Swing 15m."),
    ("Insider_Cluster_Sniper_Confirm",{"insider":0.45,"supertrend":0.30,"rel_spy":0.25}, 5.0, '15M', "INSIDER", "Cluster Buying d'initiés + Force Relative face au S&P 500."),
    ("Insider_Orderbook_Wall_Confirm",{"insider":0.40,"vwap":0.30,"obv":0.30}, 5.0, '5M', "INSIDER", "Murs d'achat du carnet d'ordres et flux institutionnel 5m."),
    ("Ichimoku_MACD_Confirm",         {"ichimoku":0.45,"macd":0.35,"ema":0.20}, 5.0, '15M', None, "Structure temporelle Ichimoku 15m + accélération MACD."),
    ("Supertrend_Pure_Confirm",       {"supertrend":0.45,"ema":0.30,"macd":0.25}, 4.5, '15M', None, "Supertrend ATR 15m filtré par la tendance macro 1h."),
    ("OBV_Flow_Confirm",              {"obv":0.45,"ema":0.30,"macd":0.25}, 4.5, '5M', None, "Suit l'accumulation rapide des volumes 5m."),
    ("VWAP_Breakout_Confirm",         {"vwap":0.40,"ema":0.25,"macd":0.20,"obv":0.15}, 5.0, '5M', None, "Top performer brut V9 (+101$) : cassure franche au-dessus du VWAP."),
    ("Kelly_Trend_Confirm",           {"ema":0.35,"supertrend":0.25,"macd":0.25,"news":0.15}, 5.0, '15M', None, "Demi-Kelly empirique sur tendance 15m/1h."),
    ("WallStreet_RelStrength_Confirm",{"rel_spy":0.45,"ema":0.25,"vwap":0.15,"obv":0.15}, 5.0, '15M', None, "NOUVEAU V10 : Achète les leaders US qui surperforment le S&P 500."),
    ("MTF_Gold_Pullback_Confirm",     {"pullback":0.55,"ema":0.25,"obv":0.20}, 5.0, '15M', "PULLBACK", "Pépite V9 (+50$ brut) : achète les replis 15m dans la tendance 1h."),
    ("MTF_Fiber_Pullback_Confirm",    {"pullback":0.50,"supertrend":0.30,"vwap":0.20}, 5.0, '5M', "PULLBACK", "Pépite V9 (+55$ brut) : repli 5m aligné sur Supertrend."),
    ("MTF_Volume_Pullback_Confirm",   {"pullback":0.45,"obv":0.35,"rel_spy":0.20}, 5.0, '15M', "PULLBACK", "Repli soutenu par l'OBV et la force relative S&P 500."),
    ("MTF_Smart_Pullback_Confirm",    {"pullback":0.50,"ichimoku":0.30,"news":0.20}, 5.0, 'HYBRID', "PULLBACK", "#2 V9 (+13.5$ net) : adapte dynamiquement son horizon 5m/15m par marché."),
    ("Keltner_Squeeze_Confirm",       {"squeeze":0.55,"macd":0.25,"obv":0.20}, 5.0, '15M', "SQUEEZE", "Vrai Squeeze corrigé V10 (cassure hors Bollinger + volume)."),
    ("Opening_Range_Breakout_Confirm",{"orb":0.50,"vwap":0.25,"obv":0.25}, 5.0, '5M', "KILLZONE", "NOUVEAU V10 : Cassure de l'Opening Range Wall Street / Londres en 5m."),
    ("London_Open_Killzone_Confirm",  {"ema":0.35,"vwap":0.35,"obv":0.30}, 5.0, '5M', "KILLZONE", "Pépite V9 (+63$ brut, 56.7% WR) : impulsion d'ouverture Londres/NY."),
    ("NY_WallStreet_Killzone_Confirm",{"orb":0.35,"rel_spy":0.35,"vwap":0.30}, 5.0, '5M', "KILLZONE", "Capte le flux directionnel d'ouverture NYSE (9h30-11h30 NY)."),
    ("Instit_Flow_Killzone_Confirm",  {"ichimoku":0.40,"obv":0.35,"ml":0.25}, 5.0, 'HYBRID', "KILLZONE", "Flux institutionnel haute liquidité, horizon adaptatif par actif."),
    ("Asset_Master_Specialist_Confirm",{"ema":0.30,"macd":0.25,"supertrend":0.25,"rel_spy":0.20}, 5.0, 'HYBRID', "SPECIALIST", "Sélectionne ses meilleurs marchés ET le meilleur horizon (5m vs 15m)."),
    ("Sector_Hunter_Specialist_Confirm",{"ichimoku":0.30,"vwap":0.30,"insider":0.25,"rel_spy":0.15}, 5.0, 'HYBRID', "SPECIALIST", "Chasseur sectoriel Actions/Matières Premières à horizon auto-adapté."),
]
for n, w, s, hz, spec, d in CONFIRM_SPECS:
    register_bot(n, w, "CONFIRM", "Confirmation", s, d, horizon_pref=hz, special=spec)

# ── 2. FAMILLE RETOURNEMENT PROTÉGÉE PAR FILTRE ADX/MACRO (18 Bots : 7 en 5M, 8 en 15M, 3 en HYBRID) ──
RETOURN_SPECS = [
    ("RSI_Extreme_Retourn",           {"rsi":0.55,"bb":0.25,"stoch":0.20}, 4.5, '15M', None, "Survente/surachat 15m filtré contre les tendances fortes ADX>=28."),
    ("VWAP_Bounce_Retourn",           {"vwap":0.50,"rsi":0.30,"bb":0.20}, 4.5, '5M', None, "Retour élastique vers le VWAP en marché calme (ADX<28)."),
    ("OBV_Divergence_Retourn",        {"obv":0.50,"rsi":0.30,"bb":0.20}, 4.5, '15M', None, "Divergence Prix vs Volume OBV sur bougies 15m."),
    ("Insider_Divergence_Retourn",    {"insider":0.45,"stophunt":0.35,"rsi":0.20}, 5.0, '15M', "INSIDER", "Pépite V9 (+22$ brut, 52% WR) : rachète les paniques si les Insiders accumulent."),
    ("Williams_Snap_Retourn",         {"williams":0.50,"rsi":0.25,"stoch":0.25}, 4.0, '5M', None, "Rebond rapide Williams %R en range certifié."),
    ("Double_Band_Retourn",           {"bb":0.45,"vwap":0.45,"rsi":0.10}, 4.5, '15M', None, "Double élastique Bollinger + VWAP en 15m."),
    ("Exhaustion_Hunter_Retourn",     {"rsi":0.35,"stoch":0.35,"obv":0.30}, 4.5, '15M', None, "Essoufflement 15m avec divergence de volume."),
    ("Mean_Revert_Pure_Retourn",      {"vwap":0.40,"bb":0.40,"williams":0.20}, 4.5, '5M', None, "Mean reversion rapide sur actions et crypto en range."),
    ("Z_Score_Sniper_Retourn",        {"bb":0.60,"rsi":0.25,"vwap":0.15}, 4.5, '15M', None, "Intervention uniquement au-delà de 2.2 écarts-types."),
    ("Value_Zone_Retourn",            {"vwap":0.55,"obv":0.25,"rsi":0.20}, 4.5, '15M', None, "Défense de la valeur institutionnelle VWAP 15m."),
    ("Swing_Reversal_Retourn",        {"rsi":0.30,"bb":0.30,"vwap":0.20,"obv":0.20}, 4.5, '15M', None, "Confluence complète de retournement Swing 15m."),
    ("Wick_Sniper_StopHunt_Retourn",  {"stophunt":0.60,"rsi":0.20,"obv":0.20}, 5.0, '5M', "STOPHUNT", "Chasse aux mèches de liquidation 5m."),
    ("Liquidity_Trap_StopHunt_Retourn",{"stophunt":0.55,"bb":0.25,"vwap":0.20}, 5.0, '15M', "STOPHUNT", "Fausses cassures de sommets/creux sur 15m."),
    ("Whale_Absorption_StopHunt_Retourn",{"stophunt":0.50,"obv":0.35,"williams":0.15}, 5.0, '5M', "STOPHUNT", "Pépite V9 (+28$ brut, 51.7% WR) : absorption des liquidations par les baleines."),
    ("Fakeout_Master_StopHunt_Retourn",{"stophunt":0.55,"stoch":0.25,"ml":0.20}, 5.0, '5M', "STOPHUNT", "Rejet sur mèche extrême validé par le ML."),
    ("Reversal_Specialist_Retourn",   {"vwap":0.40,"bb":0.35,"rsi":0.25}, 5.0, 'HYBRID', "SPECIALIST", "Joue les retournements sur ses actifs et horizons gagnants."),
    ("MeanRevert_Specialist_Retourn", {"stophunt":0.40,"obv":0.30,"rsi":0.30}, 5.0, 'HYBRID', "SPECIALIST", "Spécialiste adaptatif 5m/15m des rebonds sur mèches."),
    ("US_Midday_Revert_Retourn",      {"vwap":0.45,"bb":0.35,"rsi":0.20}, 4.5, 'HYBRID', None, "NOUVEAU V10 : Remplace London_Fade par le retour au VWAP calme de mi-séance."),
]
for n, w, s, hz, spec, d in RETOURN_SPECS:
    register_bot(n, w, "RETOURN", "Retournement", s, d, horizon_pref=hz, special=spec)

# ── 3. FAMILLE CAMÉLÉON (15 Bots : 4 en 5M, 4 en 15M, 7 en HYBRID adaptatif par marché !) ──
CAMELEON_SPECS = [
    ("Mirage_Tactique_Cameleon",    {"pullback":0.40,"ema":0.20,"stophunt":0.25,"rsi":0.15}, 5.0, 'HYBRID', None, "CORRIGÉ V10 (fini l'auto-annulation) : Pullback en tendance, StopHunt en range."),
    ("Insider_SmartMoney_Cameleon", {"insider":0.35,"pullback":0.25,"stophunt":0.20,"obv":0.20}, 5.0, '15M', "INSIDER", "Caméléon 15m guidé par les initiés SEC et l'OBV."),
    ("Proteus_Alpha_Cameleon",      {"ema":0.25,"macd":0.25,"rsi":0.25,"bb":0.25}, 5.0, '5M', None, "Caméléon rapide 5m : EMA/MACD (ADX>=25) vs RSI/BB (ADX<25)."),
    ("Morph_Instit_Cameleon",       {"vwap":0.35,"obv":0.35,"ema":0.15,"rsi":0.15}, 5.0, 'HYBRID', None, "#1 Brut de toute la V9 (+124.4$ brut, 54.5% WR) : libre de choisir 5m ou 15m par actif !"),
    ("Regime_Master_Cameleon",      {"supertrend":0.30,"macd":0.20,"rsi":0.25,"bb":0.25}, 5.0, '15M', None, "Caméléon Swing 15m Supertrend / Bollinger."),
    ("Dual_Brain_Cameleon",         {"ema":0.20,"macd":0.20,"vwap":0.30,"rsi":0.30}, 5.0, '5M', None, "#3 Brut V9 (+80.3$ brut) : testé en pur 5m avec frais réduits."),
    ("Quantum_Switch_Cameleon",     {"supertrend":0.25,"ichimoku":0.25,"bb":0.25,"obv":0.25}, 5.0, '15M', None, "Bascule structurelle Ichimoku/Bollinger en 15m."),
    ("Adaptive_Kelly_Cameleon",     {"ema":0.25,"macd":0.25,"rsi":0.20,"bb":0.20,"rel_spy":0.10}, 5.0, 'HYBRID', None, "Demi-Kelly empirique + bascule ADX + choix d'horizon par marché."),
    ("Janus_Bidirection_Cameleon",  {"squeeze":0.35,"supertrend":0.20,"bb":0.25,"vwap":0.20}, 5.0, '5M', None, "Squeeze en tendance 5m, retour VWAP en range."),
    ("Synapse_Flex_Cameleon",       {"ema":0.20,"obv":0.30,"bb":0.25,"williams":0.25}, 4.5, '5M', None, "Lecture adaptative du flux OBV en 5m."),
    ("Horizon_Switch_Cameleon",     {"ema":0.25,"rel_spy":0.25,"rsi":0.25,"vwap":0.25}, 5.0, 'HYBRID', None, "Pépite V9 (+61.7$ brut) : arbitre en direct entre 5m et 15m sur les 20 actifs."),
    ("Prism_Specialist_Cameleon",   {"supertrend":0.20,"macd":0.20,"bb":0.20,"rsi":0.20,"vwap":0.20}, 5.0, 'HYBRID', "SPECIALIST", "Mémoire de rentabilité par actif et par horizon."),
    ("Killzone_Elite_Cameleon",     {"orb":0.25,"vwap":0.25,"stophunt":0.25,"obv":0.25}, 5.0, '15M', "KILLZONE", "Caméléon actif sur les ouvertures Londres & Wall Street."),
    ("Omni_Weather_Cameleon",       {"ema":0.20,"macd":0.20,"rsi":0.20,"bb":0.20,"ml":0.20}, 5.0, 'HYBRID', None, "Pépite V9 (+70.4$ brut) : All-Weather ADX + ML multi-horizon."),
    ("AutoThresh_Prime_Cameleon",   {"pullback":0.30,"squeeze":0.25,"stophunt":0.25,"ml":0.20}, 5.0, 'HYBRID', "AUTOTHRESH", "Caméléon d'élite à seuil borné auto-régulé."),
]
for n, w, s, hz, spec, d in CAMELEON_SPECS:
    register_bot(n, w, "CAMELEON", "Caméléon", s, d, horizon_pref=hz, special=spec)

# ── 4. FAMILLE MACHINE LEARNING (15 Bots : 6 en 5M, 6 en 15M, 3 en HYBRID) ──
ML_SPECS = [
    ("ML_Pur_Sniper_Confirm",       {"ml":1.00}, "CONFIRM", 5.0, '15M', None, "100% piloté par le modèle Triple-Barrier 15m."),
    ("ML_Scalp_Sniper_Confirm",     {"ml":0.75,"vwap":0.15,"obv":0.10}, "CONFIRM", 5.0, '5M', None, "Modèle ML 5m dédié au scalping rapide haute liquidité."),
    ("ML_Trend_Leader_Confirm",     {"ml":0.55,"ema":0.25,"rel_spy":0.20}, "CONFIRM", 5.0, '15M', None, "ML 15m validé par la tendance 1h et la force relative S&P 500."),
    ("ML_Pullback_Pro_Confirm",     {"ml":0.50,"pullback":0.35,"obv":0.15}, "CONFIRM", 5.0, '15M', "PULLBACK", "Prédiction ML 15m combinée à l'achat sur repli."),
    ("ML_Squeeze_Break_Confirm",    {"ml":0.50,"squeeze":0.35,"macd":0.15}, "CONFIRM", 5.0, '5M', "SQUEEZE", "Sortie de compression 5m validée par le GradientBoosting."),
    ("ML_Insider_Quant_Confirm",    {"ml":0.45,"insider":0.35,"obv":0.20}, "CONFIRM", 5.0, '15M', "INSIDER", "Positif en Brut V9 : fusionne ML 15m et SEC Form 4 direct."),
    ("ML_Macro_News_Confirm",       {"ml":0.50,"news":0.30,"ema":0.20}, "CONFIRM", 4.5, '15M', None, "IA prédictive 15m + sentiment NLP des dépêches."),
    ("ML_Killzone_Sniper_Confirm",  {"ml":0.50,"orb":0.25,"vwap":0.25}, "CONFIRM", 5.0, '5M', "KILLZONE", "ML 5m concentré sur l'ouverture de Londres et Wall Street."),
    ("ML_Contre_Exces_Retourn",     {"ml":0.45,"rsi":0.30,"bb":0.25}, "RETOURN", 5.0, '15M', None, "CORRIGÉ V10 (signe ML aligné) : retournement 15m validé par l'IA."),
    ("ML_StopHunt_Sniper_Retourn",  {"ml":0.45,"stophunt":0.40,"obv":0.15}, "RETOURN", 5.0, '5M', "STOPHUNT", "Positif en Brut V9 (+10.4$) : chasse aux stops 5m validée par le ML."),
    ("ML_VWAP_Revert_Retourn",      {"ml":0.45,"vwap":0.35,"rsi":0.20}, "RETOURN", 4.5, '5M', None, "Retour au VWAP 5m confirmé par la probabilité ML."),
    ("ML_Divergence_Retourn",       {"ml":0.45,"obv":0.35,"williams":0.20}, "RETOURN", 4.5, '5M', None, "Divergence OBV 5m appuyée par l'arbre de décision."),
    ("ML_Proteus_Cameleon",         {"ml":0.50,"ema":0.25,"rsi":0.25}, "CAMELEON", 5.0, 'HYBRID', None, "Choisit l'horizon (5m ou 15m) où le Profit Factor OOS du ML est maximal !"),
    ("ML_Specialist_Cameleon",      {"ml":0.45,"supertrend":0.20,"stophunt":0.20,"obv":0.15}, "CAMELEON", 5.0, 'HYBRID', "SPECIALIST", "Meilleur bot ML de la V9 (59.1% WR) : sélectionne actif ET horizon."),
    ("ML_AutoThresh_Cameleon",      {"ml":0.55,"vwap":0.25,"obv":0.20}, "CAMELEON", 5.0, 'HYBRID', "AUTOTHRESH", "IA multi-horizon à seuil dynamique borné."),
]
for n, w, m, s, hz, spec, d in ML_SPECS:
    register_bot(n, w, m, "Machine Learning", s, d, horizon_pref=hz, special=spec)

# ── 5. FAMILLE AUTO-ADAPTATIVE RL CORRIGÉE (15 Bots : R-Multiple & Seuil Borné 67-77.5%) ──
RL_SPECS = [
    ("RL_Explorer_Fast_Confirm",    {"ema":0.20,"macd":0.20,"supertrend":0.20,"obv":0.20,"ml":0.20}, "CONFIRM", 0.06, '5M', None, "Apprentissage R-multiple rapide (LR=6%) en 5m."),
    ("RL_Conservative_Confirm",     {"ema":0.25,"macd":0.25,"ichimoku":0.20,"rsi":0.15,"news":0.15}, "CONFIRM", 0.03, '15M', None, "Apprentissage progressif (LR=3%) en Swing 15m."),
    ("RL_Pullback_Learner_Confirm", {"pullback":0.30,"ema":0.25,"obv":0.25,"rel_spy":0.20}, "CONFIRM", 0.05, '15M', "PULLBACK", "Apprend à doser ses entrées sur repli 15m."),
    ("RL_Squeeze_Mutant_Confirm",   {"squeeze":0.30,"supertrend":0.25,"macd":0.25,"obv":0.20}, "CONFIRM", 0.05, '5M', "SQUEEZE", "Optimise ses poids sur les sorties de compression 5m."),
    ("RL_Volume_Specialist_Confirm",{"obv":0.30,"vwap":0.25,"rel_spy":0.25,"insider":0.20}, "CONFIRM", 0.04, 'HYBRID', "SPECIALIST", "Adapte ses poids, ses actifs favoris et son horizon."),
    ("RL_AutoThresh_Confirm",       {"ema":0.25,"supertrend":0.25,"obv":0.25,"ml":0.25}, "CONFIRM", 0.04, '15M', "AUTOTHRESH", "Pépite V9 (+30$ brut, 56% WR) avec seuil corrigé anti-blocage."),
    ("RL_Killzone_Adapt_Confirm",   {"orb":0.25,"vwap":0.30,"obv":0.25,"ml":0.20}, "CONFIRM", 0.05, '5M', "KILLZONE", "RL dédié aux sessions de Londres et Wall Street."),
    ("RL_Balanced_Confirm",         {"ema":0.15,"pullback":0.20,"insider":0.20,"rel_spy":0.25,"ml":0.20}, "CONFIRM", 0.04, '15M', None, "Profil institutionnel équilibré 15m."),
    ("RL_Reversal_Fast_Retourn",    {"rsi":0.25,"bb":0.25,"vwap":0.25,"obv":0.25}, "RETOURN", 0.05, '5M', None, "RL retournement 5m protégé par le filtre ADX."),
    ("RL_StopHunt_Learner_Retourn", {"stophunt":0.35,"vwap":0.25,"obv":0.20,"rsi":0.20}, "RETOURN", 0.05, '5M', "STOPHUNT", "Apprend à filtrer les meilleures mèches 5m."),
    ("RL_AutoThresh_Retourn",       {"stophunt":0.30,"bb":0.25,"vwap":0.25,"ml":0.20}, "RETOURN", 0.04, '15M', "AUTOTHRESH", "RL retournement Swing 15m à seuil auto-régulé."),
    ("RL_Specialist_Retourn",       {"rsi":0.25,"stophunt":0.25,"bb":0.25,"vwap":0.25}, "RETOURN", 0.05, 'HYBRID', "SPECIALIST", "Mémorise les actifs et horizons propices au rebond."),
    ("RL_Omni_Brain_Cameleon",      {"ema":0.15,"pullback":0.20,"stophunt":0.20,"insider":0.15,"rel_spy":0.10,"ml":0.20}, "CAMELEON", 0.04, 'HYBRID', None, "Cerveau complet multi-marchés et multi-horizons."),
    ("RL_Apex_Predator_Cameleon",   {"squeeze":0.20,"pullback":0.20,"stophunt":0.20,"obv":0.20,"ml":0.20}, "CAMELEON", 0.05, 'HYBRID', "AUTOTHRESH", "Top 10 V9 (75% WR) : Caméléon + RL + Horizon adaptatif."),
    ("RL_Kelly_Master_Cameleon",    {"ema":0.25,"macd":0.20,"bb":0.20,"vwap":0.15,"ml":0.20}, "CAMELEON", 0.04, 'HYBRID', "SPECIALIST", "Demi-Kelly empirique + Caméléon + Spécialiste 5m/15m."),
]
for n, w, m, lr_val, hz, spec, d in RL_SPECS:
    register_bot(n, w, m, "Auto-Adaptatif RL", 5.0, d, horizon_pref=hz, lr=lr_val, special=spec)

# ── 6. FAMILLE MÉTA-ESSAIM & CORRÉLATION (12 Bots : signaux frais uniquement !) ──
META_SPECS = [
    ("Crowd_Top10_Meta_Confirm",        "TOP10_FOLLOW",    'HYBRID', "Entre quand l'élite du Top 10 converge avec des signaux frais."),
    ("Elite_Top5_Sniper_Meta_Confirm",  "TOP5_FOLLOW",     '15M',    "Copie le consensus fort du Top 5 général en gestion Swing 15m."),
    ("Fade_Bottom5_Meta_Retourn",       "FADE_BOTTOM5",    '5M',     "Pépite V9 (+47$ brut) : inverse les 5 pires bots en exécution 5m."),
    ("Fade_Bottom10_Meta_Retourn",      "FADE_BOTTOM10",   '15M',    "CHAMPION #1 V9 (+45.8$ net, 68.2% WR) : inverse le Bottom 10 en 15m !"),
    ("Darwin_Top3_Clone_Meta_Confirm",  "DARWIN_TOP3",     'HYBRID', "Clone en temps réel les 3 meilleurs bots et leur horizon gagnant."),
    ("Correl_Confirm_ML_Meta_Confirm",  "CORREL_CONF_ML",  '15M',    "#8 V9 : entre quand Confirmation et ML convergent."),
    ("Correl_Retourn_ML_Meta_Retourn",  "CORREL_RET_ML",   '15M',    "Entre si Retournement (filtré ADX) et ML convergent."),
    ("Correl_RL_Cameleon_Meta_Confirm", "CORREL_RL_CAM",   'HYBRID', "#11 V9 : croise l'intelligence des bots RL et Caméléons."),
    ("Consensus_Global_Meta_Confirm",   "GLOBAL_FOLLOW",   '15M',    "CORRIGÉ V10 (fini les 0 trades) : suit la majorité nette des familles directionnelles."),
    ("Contrarien_Foule_Meta_Retourn",   "GLOBAL_FADE",     '5M',     "CORRIGÉ V10 : vend l'euphorie unanime extrême des bots standards."),
    ("Hot_Hand_Tracker_Meta_Confirm",   "WINRATE_LEADERS", 'HYBRID', "Suit les 5 bots ayant le meilleur Profit Factor récent."),
    ("Horizon_Arbiter_Meta_Confirm",    "BEST_HORIZON",    'HYBRID', "NOUVEAU V10 : copie uniquement la cohorte (5M ou 15M) qui domine sur l'actif !"),
]
for n, m_type, hz, d in META_SPECS:
    register_bot(n, {}, "META", "Méta-Essaim", 5.0, d, horizon_pref=hz, meta_type=m_type)

# ── 7. FAMILLE TÉMOINS SCIENTIFIQUES (3 Bots : Baseline 5M / 15M / Hybride) ──
register_bot("Singe_Aleatoire_Temoin", {}, "TEMOIN", "Témoin", 0.5, "Score et horizon (5M/15M) aléatoires. Baseline scientifique.", horizon_pref='HYBRID')
register_bot("Le_Permabull_Temoin",    {}, "TEMOIN", "Témoin", 1.0, "Toujours LONG (+100%) en Swing 15m. Référence Buy & Hold.", horizon_pref='15M')
register_bot("Le_Permabear_Temoin",    {}, "TEMOIN", "Témoin", 1.0, "Toujours SHORT (-100%) en Scalp 5m. Référence vendeuse.", horizon_pref='5M')


# =====================================================================
# ÉTAT DU PORTEFEUILLE (300$ NEUFS V10.0) & TÉLÉMÉTRIE D'AUDIT AVANCÉE
# =====================================================================
def _empty_bucket():
    return {'trades': 0, 'wins': 0, 'gross_pnl': 0.0, 'fees': 0.0, 'net_pnl': 0.0, 'gross_wins': 0.0, 'gross_losses': 0.0}

def create_fresh_portfolio():
    return {
        n: {
            'capital': INITIAL_BOT_CAPITAL,
            'initial_capital': INITIAL_BOT_CAPITAL,
            'peak_capital': INITIAL_BOT_CAPITAL,
            'max_drawdown': 0.0,
            'trades': 0,
            'wins': 0,
            'long_trades': 0,
            'long_wins': 0,
            'short_trades': 0,
            'short_wins': 0,
            'gross_pnl': 0.0,
            'total_fees': 0.0,
            'sum_win_net': 0.0,
            'sum_loss_net': 0.0,
            'kelly_wins': 0,
            'kelly_losses': 0,
            'mfe_atr_sum': 0.0,
            'mae_atr_sum': 0.0,
            'positions': {},
            'custom_weights': dict(TRADER_PROFILES[n]) if BOT_META[n]['lr'] > 0 else {},
            'dynamic_threshold': float(SIGNAL_THRESHOLD),
            'last_threshold_decay_ts': time.time(),
            'asset_stats': {},
            'horizon_stats': {'5M': _empty_bucket(), '15M': _empty_bucket()},
            'exit_reasons': {'tp1_be': 0, 'tp2': 0, 'sl': 0, 'trail': 0, 'shield': 0, 'reversal': 0},
            'win_durations_min': [],
            'loss_durations_min': [],
            'cooldowns': {},
            'bottlenecks': {'max_score_seen': 0.0, 'below_thresh': 0, 'adx_blocked': 0, 'atr_low': 0, 'cooldown': 0, 'max_pos': 0}
        }
        for n in TRADER_PROFILES.keys()
    }

def create_fresh_meta_state():
    return {
        'schema_version': SCHEMA_VERSION,
        'experiment_start_time': time.time(),
        'hunt_opened_alert_sent': False,
        'last_crowd_alert': {},
        'fee_breakdown': {'exchange': 0.0, 'spread_slippage': 0.0, 'funding': 0.0, 'atr_pct_sum': 0.0, 'trades_count': 0},
        'global_asset_audit': {
            a: {
                'trades': 0, 'wins': 0, 'gross_pnl': 0.0, 'fees': 0.0, 'net_pnl': 0.0,
                'long_t': 0, 'long_w': 0, 'long_net': 0.0,
                'short_t': 0, 'short_w': 0, 'short_net': 0.0,
                '5M': _empty_bucket(),
                '15M': _empty_bucket(),
            }
            for a in ASSETS.keys()
        },
        'regime_audit': {},
        'session_audit': {},
        'weekday_audit': {},
        'score_band_audit': {},
        'indicator_alpha': {
            k: {'win_align_sum': 0.0, 'win_count': 0, 'loss_align_sum': 0.0, 'loss_count': 0, 'pnl_weighted': 0.0}
            for k in ['ema', 'rsi', 'stoch', 'macd', 'bb', 'news', 'obv', 'supertrend', 'ichimoku', 'vwap', 'williams', 'pullback', 'squeeze', 'stophunt', 'insider', 'ml', 'rel_spy', 'orb']
        },
        'mfe_mae_global': {
            'win_mfe_sum': 0.0, 'win_mae_sum': 0.0, 'win_n': 0,
            'loss_mfe_sum': 0.0, 'loss_mae_sum': 0.0, 'loss_n': 0,
            'sl_reached_1atr': 0, 'sl_reached_15atr': 0, 'sl_total': 0
        },
        'recent_trades_log': [],
        'equity_snapshots': []
    }

paper_portfolio = create_fresh_portfolio()
meta_state = create_fresh_meta_state()
db_loaded_successfully = False

HUMAN_NAME = "👤 Vous"
def create_fresh_human():
    return {
        'capital': INITIAL_BOT_CAPITAL,
        'initial_capital': INITIAL_BOT_CAPITAL,
        'peak_capital': INITIAL_BOT_CAPITAL,
        'max_drawdown': 0.0,
        'trades': 0,
        'wins': 0,
        'total_fees': 0.0,
        'positions': {},
        'trade_history': [],
    }

human_trader = create_fresh_human()

# Cache mémoire court terme pour le prix du S&P 500 (calcul Force Relative US) et suivi positions 2m
runtime_cache = {
    'spy_change_1h': 0.0,
    'spy_change_15m': 0.0,
    'spy_updated_ts': 0.0,
    'ml_trains_this_cycle': 0,
}


# =====================================================================
# ENREGISTREMENT EXPÉRIENCE, VRAI KELLY, RL R-MULTIPLE & AUDIT 12 SECTIONS
# =====================================================================
def _update_bucket(b: dict, net_profit: float, gross_profit: float, fees: float):
    b['trades'] = b.get('trades', 0) + 1
    if net_profit > 0:
        b['wins'] = b.get('wins', 0) + 1
        b['gross_wins'] = round(b.get('gross_wins', 0.0) + net_profit, 2)
    else:
        b['gross_losses'] = round(b.get('gross_losses', 0.0) + abs(net_profit), 2)
    b['gross_pnl'] = round(b.get('gross_pnl', 0.0) + gross_profit, 2)
    b['fees'] = round(b.get('fees', 0.0) + fees, 2)
    b['net_pnl'] = round(b.get('net_pnl', 0.0) + net_profit, 2)

def record_bot_experience(
    bot_name: str, asset_name: str, pos: dict,
    gross_profit: float, fee_exch: float, fee_slip: float, fee_fund: float,
    net_profit: float, exit_reason_key: str, duration_minutes: float
):
    p = paper_portfolio[bot_name]
    meta = BOT_META.get(bot_name, {})
    total_fees = fee_exch + fee_slip + fee_fund
    trade_type = pos.get('type', 'LONG')
    horizon = pos.get('horizon', '15M')
    signals_snapshot = pos.get('signals_snapshot', {})
    initial_risk_usd = max(0.50, pos.get('initial_risk_usd', 5.0))
    mfe_atr = float(pos.get('mfe_atr', 0.0))
    mae_atr = float(pos.get('mae_atr', 0.0))

    # Cooldown adapté à l'horizon
    hz_mult = 0.75 if horizon == '5M' else 1.15
    cd_time = (COOLDOWN_WIN_SECONDS if net_profit > 0 else COOLDOWN_LOSS_SECONDS) * hz_mult
    p.setdefault('cooldowns', {})[asset_name] = time.time() + cd_time
    p.setdefault('cooldowns', {})['__GLOBAL__'] = time.time() + (cd_time * 0.35)

    p['gross_pnl'] = round(p.get('gross_pnl', 0.0) + gross_profit, 2)
    p['mfe_atr_sum'] = round(p.get('mfe_atr_sum', 0.0) + mfe_atr, 3)
    p['mae_atr_sum'] = round(p.get('mae_atr_sum', 0.0) + mae_atr, 3)

    if trade_type == 'LONG':
        p['long_trades'] = p.get('long_trades', 0) + 1
        if net_profit > 0:
            p['long_wins'] = p.get('long_wins', 0) + 1
    else:
        p['short_trades'] = p.get('short_trades', 0) + 1
        if net_profit > 0:
            p['short_wins'] = p.get('short_wins', 0) + 1

    # Séparation stricte des vrais gains vs miettes Break-Even pour le calcul de Kelly (Correctif #3)
    if net_profit > 0:
        p['sum_win_net'] = round(p.get('sum_win_net', 0.0) + net_profit, 3)
        if net_profit >= 0.20 * initial_risk_usd:
            p['kelly_wins'] = p.get('kelly_wins', 0) + 1
        w_dur = p.setdefault('win_durations_min', [])
        w_dur.append(round(duration_minutes, 1))
        if len(w_dur) > 60:
            p['win_durations_min'] = w_dur[-60:]
    else:
        p['sum_loss_net'] = round(p.get('sum_loss_net', 0.0) + abs(net_profit), 3)
        if abs(net_profit) >= 0.15 * initial_risk_usd:
            p['kelly_losses'] = p.get('kelly_losses', 0) + 1
        l_dur = p.setdefault('loss_durations_min', [])
        l_dur.append(round(duration_minutes, 1))
        if len(l_dur) > 60:
            p['loss_durations_min'] = l_dur[-60:]

    ex_dict = p.setdefault('exit_reasons', {'tp1_be': 0, 'tp2': 0, 'sl': 0, 'trail': 0, 'shield': 0, 'reversal': 0})
    ex_dict[exit_reason_key] = ex_dict.get(exit_reason_key, 0) + 1

    # Stats par actif ET par horizon du bot
    ast_stats = p.setdefault('asset_stats', {}).setdefault(
        asset_name, {
            'wins': 0, 'trades': 0, 'pnl': 0.0, 'gross': 0.0, 'fees': 0.0,
            '5M_pnl': 0.0, '5M_trades': 0, '15M_pnl': 0.0, '15M_trades': 0
        }
    )
    ast_stats['trades'] += 1
    ast_stats['pnl'] = round(ast_stats.get('pnl', 0.0) + net_profit, 2)
    ast_stats['gross'] = round(ast_stats.get('gross', 0.0) + gross_profit, 2)
    ast_stats['fees'] = round(ast_stats.get('fees', 0.0) + total_fees, 2)
    ast_stats[f'{horizon}_pnl'] = round(ast_stats.get(f'{horizon}_pnl', 0.0) + net_profit, 2)
    ast_stats[f'{horizon}_trades'] = ast_stats.get(f'{horizon}_trades', 0) + 1
    if net_profit > 0:
        ast_stats['wins'] += 1

    hz_bucket = p.setdefault('horizon_stats', {}).setdefault(horizon, _empty_bucket())
    _update_bucket(hz_bucket, net_profit, gross_profit, total_fees)

    # ── Télémétrie Globale Audit 12 Sections ──
    fb = meta_state.setdefault('fee_breakdown', {'exchange': 0.0, 'spread_slippage': 0.0, 'funding': 0.0, 'atr_pct_sum': 0.0, 'trades_count': 0})
    fb['exchange'] = round(fb.get('exchange', 0.0) + fee_exch, 3)
    fb['spread_slippage'] = round(fb.get('spread_slippage', 0.0) + fee_slip, 3)
    fb['funding'] = round(fb.get('funding', 0.0) + fee_fund, 3)
    fb['atr_pct_sum'] = round(fb.get('atr_pct_sum', 0.0) + float(pos.get('entry_atr_pct', 0.5)), 4)
    fb['trades_count'] = fb.get('trades_count', 0) + 1

    g_ast = meta_state.setdefault('global_asset_audit', {}).setdefault(
        asset_name, {
            'trades': 0, 'wins': 0, 'gross_pnl': 0.0, 'fees': 0.0, 'net_pnl': 0.0,
            'long_t': 0, 'long_w': 0, 'long_net': 0.0,
            'short_t': 0, 'short_w': 0, 'short_net': 0.0,
            '5M': _empty_bucket(), '15M': _empty_bucket()
        }
    )
    g_ast['trades'] += 1
    if net_profit > 0:
        g_ast['wins'] += 1
    g_ast['gross_pnl'] = round(g_ast.get('gross_pnl', 0.0) + gross_profit, 2)
    g_ast['fees'] = round(g_ast.get('fees', 0.0) + total_fees, 2)
    g_ast['net_pnl'] = round(g_ast.get('net_pnl', 0.0) + net_profit, 2)
    if trade_type == 'LONG':
        g_ast['long_t'] = g_ast.get('long_t', 0) + 1
        if net_profit > 0:
            g_ast['long_w'] = g_ast.get('long_w', 0) + 1
        g_ast['long_net'] = round(g_ast.get('long_net', 0.0) + net_profit, 2)
    else:
        g_ast['short_t'] = g_ast.get('short_t', 0) + 1
        if net_profit > 0:
            g_ast['short_w'] = g_ast.get('short_w', 0) + 1
        g_ast['short_net'] = round(g_ast.get('short_net', 0.0) + net_profit, 2)
    _update_bucket(g_ast.setdefault(horizon, _empty_bucket()), net_profit, gross_profit, total_fees)

    # Régime, Session, Jour, Tranche de Score
    reg_key = pos.get('entry_regime', 'RANGE')
    if pos.get('entry_shock'):
        _update_bucket(meta_state.setdefault('regime_audit', {}).setdefault('SHOCK_ACTIVE', _empty_bucket()), net_profit, gross_profit, total_fees)
    _update_bucket(meta_state.setdefault('regime_audit', {}).setdefault(reg_key, _empty_bucket()), net_profit, gross_profit, total_fees)

    sess_key = pos.get('entry_session', 'UNKNOWN')
    _update_bucket(meta_state.setdefault('session_audit', {}).setdefault(sess_key, _empty_bucket()), net_profit, gross_profit, total_fees)

    wday_key = pos.get('entry_weekday', 'Mon')
    _update_bucket(meta_state.setdefault('weekday_audit', {}).setdefault(wday_key, _empty_bucket()), net_profit, gross_profit, total_fees)

    sc_abs = abs(float(pos.get('score_entry', 70.0)))
    if sc_abs < 75:
        band = "70-74%"
    elif sc_abs < 80:
        band = "75-79%"
    elif sc_abs < 85:
        band = "80-84%"
    elif sc_abs < 90:
        band = "85-89%"
    else:
        band = "90-100%"
    _update_bucket(meta_state.setdefault('score_band_audit', {}).setdefault(band, _empty_bucket()), net_profit, gross_profit, total_fees)

    # MFE / MAE Global
    mm = meta_state.setdefault('mfe_mae_global', {
        'win_mfe_sum': 0.0, 'win_mae_sum': 0.0, 'win_n': 0,
        'loss_mfe_sum': 0.0, 'loss_mae_sum': 0.0, 'loss_n': 0,
        'sl_reached_1atr': 0, 'sl_reached_15atr': 0, 'sl_total': 0
    })
    if net_profit > 0:
        mm['win_mfe_sum'] = round(mm.get('win_mfe_sum', 0.0) + mfe_atr, 3)
        mm['win_mae_sum'] = round(mm.get('win_mae_sum', 0.0) + mae_atr, 3)
        mm['win_n'] = mm.get('win_n', 0) + 1
    else:
        mm['loss_mfe_sum'] = round(mm.get('loss_mfe_sum', 0.0) + mfe_atr, 3)
        mm['loss_mae_sum'] = round(mm.get('loss_mae_sum', 0.0) + mae_atr, 3)
        mm['loss_n'] = mm.get('loss_n', 0) + 1
    if exit_reason_key == 'sl':
        mm['sl_total'] = mm.get('sl_total', 0) + 1
        if mfe_atr >= 1.0:
            mm['sl_reached_1atr'] = mm.get('sl_reached_1atr', 0) + 1
        if mfe_atr >= 1.5:
            mm['sl_reached_15atr'] = mm.get('sl_reached_15atr', 0) + 1

    # Attribution d'Alpha par Indicateur
    direction = 1.0 if trade_type == 'LONG' else -1.0
    ind_alpha = meta_state.setdefault('indicator_alpha', {})
    for k_ind, val_ind in signals_snapshot.items():
        align = float(val_ind) * direction
        ia = ind_alpha.setdefault(k_ind, {'win_align_sum': 0.0, 'win_count': 0, 'loss_align_sum': 0.0, 'loss_count': 0, 'pnl_weighted': 0.0})
        if net_profit > 0:
            ia['win_align_sum'] = round(ia['win_align_sum'] + align, 4)
            ia['win_count'] += 1
        else:
            ia['loss_align_sum'] = round(ia['loss_align_sum'] + align, 4)
            ia['loss_count'] += 1
        ia['pnl_weighted'] = round(ia['pnl_weighted'] + align * net_profit, 3)

    # Journal des 30 derniers trades
    r_log = meta_state.setdefault('recent_trades_log', [])
    r_log.append({
        'ts': datetime.now(timezone.utc).strftime('%m-%d %H:%M'),
        'bot': bot_name, 'asset': asset_name, 'dir': trade_type, 'hz': horizon,
        'net': round(net_profit, 2), 'fees': round(total_fees, 2),
        'reason': exit_reason_key, 'mfe': round(mfe_atr, 2), 'mae': round(mae_atr, 2),
        'dur': round(duration_minutes, 0)
    })
    if len(r_log) > 35:
        meta_state['recent_trades_log'] = r_log[-35:]

    # ── CORRECTIF #5 : Seuil dynamique borné [67.0, 77.5] sans dérive vers 86% ──
    cur_thresh = p.get('dynamic_threshold', float(SIGNAL_THRESHOLD))
    if meta.get('special') == 'AUTOTHRESH' or meta.get('lr', 0) > 0:
        if exit_reason_key == 'tp1_be':
            p['dynamic_threshold'] = max(67.0, round(cur_thresh - 0.3, 1))
        elif net_profit > 0:
            p['dynamic_threshold'] = max(67.0, round(cur_thresh - 1.5, 1))
        else:
            p['dynamic_threshold'] = min(77.5, round(cur_thresh + 1.8, 1))
        p['last_threshold_decay_ts'] = time.time()

    # ── CORRECTIF #5bis : Apprentissage RL pondéré par le R-Multiple Brut (hors bruit de frais) ──
    lr = meta.get('lr', 0.0)
    if lr <= 0 or not signals_snapshot:
        return

    weights = p.get('custom_weights') or dict(TRADER_PROFILES[bot_name])
    if not weights:
        return

    r_multiple = max(-1.5, min(2.2, gross_profit / initial_risk_usd))
    new_weights = {}
    for k, w in weights.items():
        sig_val = float(signals_snapshot.get(k, 0.0))
        alignment = sig_val * direction
        delta = lr * r_multiple * alignment * 0.5
        new_weights[k] = max(0.05, min(0.55, w + delta))

    total_w = sum(new_weights.values())
    if total_w > 0:
        new_weights = {k: round(v / total_w, 4) for k, v in new_weights.items()}
        p['custom_weights'] = new_weights
        TRADER_PROFILES[bot_name] = dict(new_weights)


# =====================================================================
# SAUVEGARDE ET CHARGEMENT JSONBIN (AVEC MIGRATION PROPRE V10.0 À 300$)
# =====================================================================
async def load_portfolio():
    global paper_portfolio, human_trader, meta_state, db_loaded_successfully
    if not JSONBIN_ID or not JSONBIN_KEY:
        print("⚠️ Clés JSONBin manquantes : mode mémoire locale uniquement.", flush=True)
        db_loaded_successfully = True
        return

    for attempt in range(1, 4):
        try:
            r = await asyncio.wait_for(
                asyncio.to_thread(
                    requests.get,
                    f"https://api.jsonbin.io/v3/b/{JSONBIN_ID}",
                    headers={'X-Master-Key': JSONBIN_KEY},
                    timeout=12
                ),
                timeout=16
            )
            if r.status_code == 200:
                data = r.json().get('record', {})
                remote_meta = data.get('__meta__', {})
                if remote_meta.get('schema_version') != SCHEMA_VERSION:
                    print(
                        f"🆕 Migration détectée ({remote_meta.get('schema_version', 'V9.0')} -> {SCHEMA_VERSION}) : "
                        f"Réinitialisation propre des 100 bots à {INITIAL_BOT_CAPITAL:.0f}$ pour l'expérience V10.0 !",
                        flush=True
                    )
                    paper_portfolio = create_fresh_portfolio()
                    human_trader = create_fresh_human()
                    meta_state = create_fresh_meta_state()
                    db_loaded_successfully = True
                    await save_portfolio()
                    return

                for p_name, s in data.items():
                    if p_name in paper_portfolio and isinstance(s, dict):
                        paper_portfolio[p_name].update(s)
                        paper_portfolio[p_name]['dynamic_threshold'] = min(
                            77.5, max(67.0, float(paper_portfolio[p_name].get('dynamic_threshold', SIGNAL_THRESHOLD)))
                        )
                        if paper_portfolio[p_name].get('custom_weights'):
                            TRADER_PROFILES[p_name] = dict(paper_portfolio[p_name]['custom_weights'])
                if '__human__' in data and isinstance(data['__human__'], dict):
                    human_trader.update(data['__human__'])
                if '__meta__' in data and isinstance(data['__meta__'], dict):
                    for mk, mv in data['__meta__'].items():
                        if mk == 'global_asset_audit' and isinstance(mv, dict):
                            meta_state['global_asset_audit'].update(mv)
                        else:
                            meta_state[mk] = mv
                db_loaded_successfully = True
                print(f"🟢 Portfolio {SCHEMA_VERSION} ({len(paper_portfolio)} bots) chargé avec succès.", flush=True)
                return
            else:
                print(f"⚠️ JSONBin load HTTP {r.status_code} (tentative {attempt}/3)", flush=True)
        except Exception as e:
            print(f"⚠️ Erreur DB load tentative {attempt}/3 : {e}", flush=True)
        await asyncio.sleep(3)

    print("🛑 ÉCHEC DU CHARGEMENT JSONBIN APRÈS 3 TENTATIVES : Sauvegarde bloquée par sécurité.", flush=True)

async def save_portfolio():
    if not JSONBIN_ID or not JSONBIN_KEY or not db_loaded_successfully:
        return
    try:
        meta_state['schema_version'] = SCHEMA_VERSION
        payload = dict(paper_portfolio)
        payload['__human__'] = human_trader
        payload['__meta__'] = meta_state
        await asyncio.wait_for(
            asyncio.to_thread(
                requests.put,
                f"https://api.jsonbin.io/v3/b/{JSONBIN_ID}",
                json=payload,
                headers={'Content-Type': 'application/json', 'X-Master-Key': JSONBIN_KEY},
                timeout=14
            ),
            timeout=18
        )
    except Exception as e:
        print(f"⚠️ Erreur DB save : {e}", flush=True)


# =====================================================================
# ACTUALITÉS AVEC CACHE 30 MIN (OPTIMISÉ POUR 20 MARCHÉS)
# =====================================================================
news_cache = {}

def _rss_fetch(url: str, max_items: int = 5) -> list:
    results = []
    try:
        headers = {'User-Agent': 'Mozilla/5.0', 'Accept': 'application/rss+xml, */*'}
        resp = requests.get(url, headers=headers, timeout=5)
        if resp.status_code != 200:
            return []
        root = ET.fromstring(resp.content)
        for item in root.findall('.//item')[:max_items]:
            title_el = item.find('title')
            link_el = item.find('link')
            title = title_el.text.strip() if title_el is not None and title_el.text else ''
            link = link_el.text.strip() if link_el is not None and link_el.text else ''
            if title and link:
                results.append({'title': title, 'link': link})
    except Exception:
        pass
    return results

def fetch_news_safe(asset_name: str) -> list:
    now = time.time()
    cached = news_cache.get(asset_name)
    if cached and (now - cached['ts']) < 1800:  # Cache 30 minutes
        return cached['items']

    results = []
    seen_titles = set()
    symbols = FINNHUB_SYMBOLS.get(asset_name, [])
    if finnhub_client and symbols:
        for sym in symbols[:2]:
            try:
                _today = datetime.now().strftime('%Y-%m-%d')
                _week = (datetime.now() - timedelta(days=5)).strftime('%Y-%m-%d')
                news = finnhub_client.company_news(sym, _from=_week, to=_today)
                for item in (news or [])[:4]:
                    title = (item.get('headline') or '').strip()
                    link = (item.get('url') or '').strip()
                    if title and link and title not in seen_titles:
                        seen_titles.add(title)
                        results.append({'title': title, 'link': link})
                    if len(results) >= 5:
                        break
            except Exception:
                pass
            if len(results) >= 5:
                break
    if not results:
        rss_url = RSS_FALLBACK.get(asset_name)
        if rss_url:
            for item in _rss_fetch(rss_url, max_items=5):
                if item['title'] not in seen_titles:
                    seen_titles.add(item['title'])
                    results.append(item)

    news_cache[asset_name] = {'ts': now, 'items': results}
    return results


# =====================================================================
# INDICATEURS, FILTRES ANTI-FRAIS & VRAI CRITÈRE DE KELLY EMPIRIQUE
# =====================================================================
def score_rsi_retournement(rsi_val: float) -> float:
    if rsi_val <= 22:
        return 1.0
    elif rsi_val <= 38:
        return (38.0 - rsi_val) / 16.0
    elif rsi_val >= 78:
        return -1.0
    elif rsi_val >= 62:
        return -(rsi_val - 62.0) / 16.0
    return 0.0

def score_rsi_confirmation(rsi_val: float) -> float:
    if 52 <= rsi_val <= 70:
        return (rsi_val - 50.0) / 20.0
    elif rsi_val > 70:
        return 0.20  # Évite d'acheter un surachat extrême
    elif 30 <= rsi_val <= 48:
        return (rsi_val - 50.0) / 20.0
    elif rsi_val < 30:
        return -0.20
    return 0.0

def score_stoch_retournement(stoch_val: float) -> float:
    if stoch_val <= 20:
        return 1.0 - (stoch_val / 20.0) * 0.5
    elif stoch_val >= 80:
        return -0.5 - ((stoch_val - 80.0) / 20.0) * 0.5
    return 0.0

def score_stoch_confirmation(stoch_val: float) -> float:
    if 25 <= stoch_val <= 82:
        return max(-1.0, min(1.0, (stoch_val - 50.0) / 35.0))
    return 0.20 if stoch_val > 82 else -0.20

def atr_is_favorable(atr: float, prix: float, asset_name: str, horizon: str = '15M') -> bool:
    if prix <= 0 or atr <= 0:
        return False
    atr_pct = (atr / prix) * 100.0
    floor = MIN_ATR_FLOOR_5M_PCT if horizon == '5M' else MIN_ATR_FLOOR_15M_PCT
    # Les matières premières sur yFinance ont plus de bruit en 5m : plancher relevé
    if asset_name in FUTURES_ASSETS and horizon == '5M':
        floor = max(floor, 0.34)
    ceiling = 9.0 if asset_name in CRYPTO_ASSETS else 6.5
    return floor <= atr_pct <= ceiling

def compute_empirical_kelly_fraction(bot_data: dict) -> float:
    """
    CORRECTIF #3 : Vrai Critère de Kelly basé sur le Payoff Ratio NET EMPIRIQUE réel du bot
    (Gain moyen réel / Perte moyenne réelle), et non un ratio 1.8 imaginaire codé en dur.
    """
    k_wins = bot_data.get('kelly_wins', 0)
    k_losses = bot_data.get('kelly_losses', 0)
    total_decisive = k_wins + k_losses
    if total_decisive < 10:
        return MARGIN_PER_TRADE

    win_prob = k_wins / total_decisive
    avg_win = bot_data.get('sum_win_net', 0.0) / max(1, bot_data.get('wins', 1))
    losses_count = max(1, bot_data.get('trades', 0) - bot_data.get('wins', 0))
    avg_loss = bot_data.get('sum_loss_net', 0.0) / losses_count
    payoff_b = max(0.35, min(4.0, avg_win / max(0.25, avg_loss)))

    full_kelly = win_prob - ((1.0 - win_prob) / payoff_b)
    if full_kelly <= 0:
        return 0.10  # Taille défensive minimale quand l'espérance prouvée est négative
    half_kelly = full_kelly * 0.55
    return max(0.10, min(0.30, half_kelly))


# =====================================================================
# CERVEAU QUANTITATIF MULTI-HORIZON V10.0 (5M + 15M + 1H + RELATIVE STRENGTH)
# =====================================================================
def _compute_pack_from_df(
    df_tf: pd.DataFrame, asset_name: str, horizon: str,
    macro_trend: float, wm: float, n_score_norm: float, s_insider: float,
    rel_spy_score: float
) -> dict:
    df = df_tf.copy()
    close = df['Close'].astype(float)
    high = df['High'].astype(float)
    low = df['Low'].astype(float)
    open_s = df['Open'].astype(float)
    vol = df['Volume'].astype(float).fillna(0.0)

    delta = close.diff()
    up = delta.clip(lower=0)
    down = -1.0 * delta.clip(upper=0)
    ema_up = up.ewm(com=13, adjust=False).mean()
    ema_down = down.ewm(com=13, adjust=False).mean()
    df['RSI_14'] = 100.0 - (100.0 / (1.0 + (ema_up / ema_down.replace(0, 1e-9))))

    df['MACD_12_26_9'] = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    df['MACDs_12_26_9'] = df['MACD_12_26_9'].ewm(span=9, adjust=False).mean()
    df['MACD_hist'] = df['MACD_12_26_9'] - df['MACDs_12_26_9']

    l14 = low.rolling(14).min()
    h14 = high.rolling(14).max()
    df['STOCHk_14_3_3'] = (100.0 * ((close - l14) / (h14 - l14).replace(0, 1e-9))).rolling(3).mean()

    hl = high - low
    hc = (high - close.shift()).abs()
    lc = (low - close.shift()).abs()
    df['ATRr_14'] = pd.concat([hl, hc, lc], axis=1).max(axis=1).rolling(14).mean()

    sma20 = close.rolling(20).mean()
    std20 = close.rolling(20).std().replace(0, 1e-9)
    df['BBL_20_2.0'] = sma20 - (2.0 * std20)
    df['BBU_20_2.0'] = sma20 + (2.0 * std20)

    df = df.ffill().bfill()
    last = df.iloc[-1]
    prix = float(last['Close'])
    open_p = float(last['Open'])
    high_p = float(last['High'])
    low_p = float(last['Low'])
    atr = float(last.get('ATRr_14', prix * 0.015))
    rsi_now = float(last['RSI_14'])
    stoch_now = float(last['STOCHk_14_3_3'])

    vol_sma20 = float(vol.rolling(20, min_periods=5).mean().iloc[-2]) if len(df) > 20 else 1.0
    vol_ratio = float(last['Volume']) / max(1e-9, vol_sma20)
    whale = bool(vol_ratio > wm)

    candle_range = max(1e-9, high_p - low_p)
    lower_wick_ratio = (min(open_p, prix) - low_p) / candle_range
    upper_wick_ratio = (high_p - max(open_p, prix)) / candle_range
    bullish_rebound_candle = (prix > open_p and lower_wick_ratio >= 0.25) or (lower_wick_ratio >= 0.48)
    bearish_rebound_candle = (prix < open_p and upper_wick_ratio >= 0.25) or (upper_wick_ratio >= 0.48)

    macd_range = df['MACD_hist'].abs().rolling(50, min_periods=10).max().iloc[-1]
    s_macd = max(-1.0, min(1.0, float(last['MACD_hist'] / macd_range))) if macd_range > 0 else 0.0

    bb_range = float(last['BBU_20_2.0'] - last['BBL_20_2.0'])
    bb_pos = float((prix - last['BBL_20_2.0']) / bb_range) if bb_range > 0 else 0.5
    s_bb_retourn = max(-1.0, min(1.0, -((bb_pos - 0.5) * 2.2)))
    s_bb_confirm = max(-1.0, min(1.0, (bb_pos - 0.5) * 2.0))

    obv_series = (np.sign(close.diff()).fillna(0.0) * vol).cumsum()
    obv_sma20 = obv_series.rolling(20, min_periods=5).mean()
    obv_std20 = float(obv_series.rolling(20, min_periods=5).std().iloc[-1] or 0.0)
    s_obv_confirm = max(-1.0, min(1.0, float((obv_series.iloc[-1] - obv_sma20.iloc[-1]) / (2.0 * obv_std20)))) if obv_std20 > 0 else 0.0

    lookback_div = min(10, len(df) - 1)
    price_slope = (close.iloc[-1] - close.iloc[-lookback_div]) / max(1e-9, atr * 3.0)
    obv_slope = (obv_series.iloc[-1] - obv_series.iloc[-lookback_div]) / max(1e-9, obv_std20 * 2.0) if obv_std20 > 0 else 0.0
    s_obv_retourn = max(-1.0, min(1.0, float(obv_slope - price_slope)))

    # Vrai Supertrend à bandes verrouillées
    hl2 = (high + low) / 2.0
    basic_ub = (hl2 + 2.5 * df['ATRr_14']).values
    basic_lb = (hl2 - 2.5 * df['ATRr_14']).values
    close_arr = close.values
    final_ub = np.copy(basic_ub)
    final_lb = np.copy(basic_lb)
    st_dir = 1.0
    start_i = max(1, len(close_arr) - 80)
    for i in range(start_i, len(close_arr)):
        final_ub[i] = basic_ub[i] if (basic_ub[i] < final_ub[i - 1] or close_arr[i - 1] > final_ub[i - 1]) else final_ub[i - 1]
        final_lb[i] = basic_lb[i] if (basic_lb[i] > final_lb[i - 1] or close_arr[i - 1] < final_lb[i - 1]) else final_lb[i - 1]
        if close_arr[i] > final_ub[i - 1]:
            st_dir = 1.0
        elif close_arr[i] < final_lb[i - 1]:
            st_dir = -1.0
    s_supertrend = st_dir

    tenkan = (high.rolling(9).max() + low.rolling(9).min()) / 2.0
    kijun = (high.rolling(26).max() + low.rolling(26).min()) / 2.0
    senkou_a = (tenkan + kijun) / 2.0
    senkou_b = (high.rolling(52, min_periods=26).max() + low.rolling(52, min_periods=26).min()) / 2.0
    cloud_top = max(float(senkou_a.iloc[-1]), float(senkou_b.iloc[-1]))
    cloud_bot = min(float(senkou_a.iloc[-1]), float(senkou_b.iloc[-1]))
    tk_cross = 0.4 if float(tenkan.iloc[-1]) > float(kijun.iloc[-1]) else -0.4
    s_ichimoku = min(1.0, 0.6 + tk_cross) if prix > cloud_top else (max(-1.0, -0.6 + tk_cross) if prix < cloud_bot else tk_cross * 0.5)

    session_bars = 78 if horizon == '5M' else 32
    df_session = df.iloc[-session_bars:]
    typ_p = (df_session['High'] + df_session['Low'] + df_session['Close']) / 3.0
    vwap_val = float((typ_p * df_session['Volume']).sum() / max(1e-9, df_session['Volume'].sum()))
    vwap_z = (prix - vwap_val) / max(1e-9, float(std20.iloc[-1]))
    s_vwap_confirm = max(-1.0, min(1.0, vwap_z / 1.8))
    s_vwap_retourn = max(-1.0, min(1.0, -vwap_z / 2.0))

    w_range = max(1e-9, float(h14.iloc[-1] - l14.iloc[-1]))
    williams_r = -100.0 * (float(h14.iloc[-1]) - prix) / w_range
    s_williams_retourn = 1.0 if williams_r < -80 else (-1.0 if williams_r > -20 else -(williams_r + 50.0) / 30.0)
    s_williams_confirm = max(-1.0, min(1.0, (williams_r + 50.0) / 45.0))

    # Pullback multi-timeframe
    if macro_trend > 0.15 and (rsi_now < 49 or bb_pos < 0.40) and bullish_rebound_candle:
        s_pullback = min(1.0, 0.72 + (49.0 - min(49.0, rsi_now)) / 24.0)
    elif macro_trend < -0.15 and (rsi_now > 51 or bb_pos > 0.60) and bearish_rebound_candle:
        s_pullback = max(-1.0, -0.72 - (max(51.0, rsi_now) - 51.0) / 24.0)
    else:
        s_pullback = macro_trend * 0.45

    # CORRECTIF #10 : Vrai Keltner/Bollinger Squeeze (exige une vraie cassure hors bande + volume !)
    keltner_width = 3.0 * df['ATRr_14']
    bb_width_s = df['BBU_20_2.0'] - df['BBL_20_2.0']
    was_squeezed = bool((bb_width_s.iloc[-7:-1] < keltner_width.iloc[-7:-1]).any())
    if was_squeezed and prix > float(last['BBU_20_2.0']) and vol_ratio >= 1.20 and s_macd > 0.15:
        s_squeeze = 1.0
    elif was_squeezed and prix < float(last['BBL_20_2.0']) and vol_ratio >= 1.20 and s_macd < -0.15:
        s_squeeze = -1.0
    else:
        s_squeeze = s_macd * 0.40

    # Opening Range Breakout (ORB) / Cassure de structure récente avec volume
    orb_lookback = 6 if horizon == '5M' else 4
    prev_orb_high = float(high.iloc[-orb_lookback - 1:-1].max())
    prev_orb_low = float(low.iloc[-orb_lookback - 1:-1].min())
    if prix > prev_orb_high and vol_ratio >= 1.25:
        s_orb = min(1.0, 0.75 + (vol_ratio - 1.25) * 0.25)
    elif prix < prev_orb_low and vol_ratio >= 1.25:
        s_orb = max(-1.0, -0.75 - (vol_ratio - 1.25) * 0.25)
    else:
        s_orb = s_vwap_confirm * 0.50

    prev_low_20 = float(low.iloc[-21:-1].min())
    prev_high_20 = float(high.iloc[-21:-1].max())
    if low_p <= prev_low_20 and prix > prev_low_20 and bullish_rebound_candle:
        s_stophunt = 1.0
    elif high_p >= prev_high_20 and prix < prev_high_20 and bearish_rebound_candle:
        s_stophunt = -1.0
    elif lower_wick_ratio >= 0.55 and rsi_now < 42:
        s_stophunt = 0.85
    elif upper_wick_ratio >= 0.55 and rsi_now > 58:
        s_stophunt = -0.85
    else:
        s_stophunt = s_bb_retourn * 0.40

    plus_dm = high.diff().clip(lower=0)
    minus_dm = (-low.diff()).clip(lower=0)
    plus_dm = plus_dm.where(plus_dm > minus_dm, 0.0)
    minus_dm = minus_dm.where(minus_dm > plus_dm, 0.0)
    atr_s = df['ATRr_14'].replace(0, 1e-9)
    plus_di = 100.0 * (plus_dm.ewm(span=14, adjust=False).mean() / atr_s)
    minus_di = 100.0 * (minus_dm.ewm(span=14, adjust=False).mean() / atr_s)
    dx = (abs(plus_di - minus_di) / (plus_di + minus_di).replace(0, 1e-9)) * 100.0
    adx_val = float(dx.ewm(span=14, adjust=False).mean().iloc[-1])

    shock_anticipation = bool(
        whale or
        abs(s_squeeze) >= 0.95 or
        abs(s_stophunt) >= 0.88 or
        (abs(s_macd) >= 0.70 and vol_ratio >= 1.6)
    )

    if adx_val >= 30.0:
        market_regime = 'TREND_STRONG'
    elif adx_val >= 25.0:
        market_regime = 'TREND'
    elif adx_val < 19.0 and not shock_anticipation:
        market_regime = 'UNCERTAIN'
    else:
        market_regime = 'RANGE'

    # ML spécifique à l'horizon ('5M' ou '15M')
    if ml_engine.needs_retrain(asset_name, horizon) and runtime_cache['ml_trains_this_cycle'] < 3:
        runtime_cache['ml_trains_this_cycle'] += 1
        ml_engine.train(asset_name, df, horizon)

    ml_feats = ml_engine.extract_latest_feature_dict(df)
    s_ml = ml_engine.predict(asset_name, ml_feats, horizon)

    sig_confirm = {
        'ema': macro_trend,
        'rsi': score_rsi_confirmation(rsi_now),
        'stoch': score_stoch_confirmation(stoch_now),
        'macd': s_macd,
        'bb': s_bb_confirm,
        'news': n_score_norm,
        'obv': s_obv_confirm,
        'supertrend': s_supertrend,
        'ichimoku': s_ichimoku,
        'vwap': s_vwap_confirm,
        'williams': s_williams_confirm,
        'pullback': s_pullback,
        'squeeze': s_squeeze,
        'stophunt': s_stophunt,
        'insider': s_insider,
        'ml': s_ml,
        'rel_spy': rel_spy_score,
        'orb': s_orb,
    }

    # CORRECTIF #7 : Alignement cohérent des signaux en mode Retournement
    sig_retourn = {
        'ema': -macro_trend * 0.25,
        'rsi': score_rsi_retournement(rsi_now),
        'stoch': score_stoch_retournement(stoch_now),
        'macd': -s_macd * 0.25,
        'bb': s_bb_retourn,
        'news': n_score_norm * 0.5,
        'obv': s_obv_retourn,
        'supertrend': -s_supertrend * 0.25,
        'ichimoku': -s_ichimoku * 0.25,
        'vwap': s_vwap_retourn,
        'williams': s_williams_retourn,
        'pullback': s_pullback,
        'squeeze': s_squeeze,
        'stophunt': s_stophunt,
        'insider': s_insider,
        'ml': s_ml,  # Utilisé comme validateur directionnel du rebond !
        'rel_spy': rel_spy_score * 0.5,
        'orb': -s_orb * 0.3,
    }

    ret_4bars = float((close.iloc[-1] / close.iloc[-min(5, len(close))] - 1.0) * 100.0)
    atr_pct = (atr / prix * 100.0) if prix > 0 else 0.0

    return {
        'horizon': horizon,
        'prix': prix,
        'high': high_p,
        'low': low_p,
        'atr': atr,
        'atr_pct': atr_pct,
        'atr_ok': atr_is_favorable(atr, prix, asset_name, horizon),
        'rsi': rsi_now,
        'stoch': stoch_now,
        'macd': float(last['MACD_12_26_9']),
        'sig': float(last['MACDs_12_26_9']),
        'macd_hist': float(last['MACD_hist']),
        's_macd': s_macd,
        's_obv_confirm': s_obv_confirm,
        's_stophunt': s_stophunt,
        'bb_pos': bb_pos,
        'adx': adx_val,
        'vol_ratio': vol_ratio,
        'whale': whale,
        'bullish_rebound': bullish_rebound_candle,
        'bearish_rebound': bearish_rebound_candle,
        'market_regime': market_regime,
        'shock_anticipation': shock_anticipation,
        'ml_score': s_ml,
        'sig_confirm': sig_confirm,
        'sig_retourn': sig_retourn,
        'ret_4bars': ret_4bars,
    }


def choose_optimal_horizon(bot_name: str, asset_name: str, pack_5m: dict, pack_15m: dict) -> str:
    """
    MOTEUR HYBRIDE V10.0 :
    - Bots '5M' -> '5M'
    - Bots '15M' -> '15M'
    - Bots 'HYBRID' -> choisit dynamiquement par actif entre '5M' et '15M' selon la
      rentabilité empirique observée sur CET actif (ex: NVDA en 15M vs AAPL en 5M),
      et à défaut selon le ratio signal / friction !
    """
    pref = BOT_META.get(bot_name, {}).get('horizon_pref', '15M')
    if pref == '5M':
        return '5M'
    if pref == '15M':
        return '15M'
    if "Singe" in bot_name:
        return random.choice(['5M', '15M'])

    # 1. Mémoire propre du bot sur cet actif
    b_ast = paper_portfolio[bot_name].get('asset_stats', {}).get(asset_name, {})
    t5_b = b_ast.get('5M_trades', 0)
    t15_b = b_ast.get('15M_trades', 0)
    if t5_b >= 3 and t15_b >= 3:
        avg5_b = b_ast.get('5M_pnl', 0.0) / t5_b
        avg15_b = b_ast.get('15M_pnl', 0.0) / t15_b
        if abs(avg15_b - avg5_b) >= 0.40:
            return '15M' if avg15_b > avg5_b else '5M'

    # 2. Mémoire collective de l'essaim sur ce marché précis (ex: NVDA vs AAPL)
    g_ast = meta_state.get('global_asset_audit', {}).get(asset_name, {})
    b5 = g_ast.get('5M', {})
    b15 = g_ast.get('15M', {})
    if b5.get('trades', 0) >= 8 and b15.get('trades', 0) >= 8:
        exp5 = b5.get('net_pnl', 0.0) / b5['trades']
        exp15 = b15.get('net_pnl', 0.0) / b15['trades']
        if abs(exp15 - exp5) >= 0.25:
            return '15M' if exp15 > exp5 else '5M'

    # 3. Cold-start intelligent : si 5m n'a pas assez de volatilité pour absorber les frais, bascule en 15m
    if not pack_5m['atr_ok'] and pack_15m['atr_ok']:
        return '15M'
    if pack_5m['atr_ok'] and not pack_15m['atr_ok']:
        return '5M'
    if asset_name in FUTURES_ASSETS:
        return '15M'  # Protège contre le délai 5m des Futures yFinance
    return '15M' if pack_15m['adx'] >= pack_5m['adx'] else '5M'


def _score_single_bot_on_pack(n_bot: str, weights: dict, meta: dict, pack: dict, macro_trend: float, n_score_norm: float):
    mode = meta.get('mode', 'CONFIRM')
    adx_val = pack['adx']
    active_mode = ('CONFIRM' if adx_val >= 25.0 else 'RETOURN') if mode == 'CAMELEON' else mode

    # CORRECTIF #6 : Mirage_Tactique_Cameleon & Caméléons hybrides utilisent uniquement les poids adaptés au régime !
    if mode == 'CAMELEON':
        trend_keys = {'ema', 'macd', 'supertrend', 'ichimoku', 'pullback', 'squeeze', 'orb', 'rel_spy'}
        range_keys = {'stophunt', 'williams'}
        filtered_w = {}
        for k, v in weights.items():
            if active_mode == 'CONFIRM' and k in range_keys:
                continue
            if active_mode == 'RETOURN' and k in trend_keys:
                continue
            filtered_w[k] = v
        w_sum = sum(filtered_w.values())
        eff_weights = {k: v / w_sum for k, v in filtered_w.items()} if w_sum > 0.15 else weights
    else:
        eff_weights = weights

    if n_bot == "Kelly_Optimizer_V7_Confirm":
        rsi_v = pack['rsi']
        stoch_v = pack['stoch']
        rsi_s = score_rsi_retournement(rsi_v) if abs(score_rsi_retournement(rsi_v)) >= 0.65 else score_rsi_confirmation(rsi_v)
        bb_s = pack['sig_retourn']['bb'] if abs(pack['sig_retourn']['bb']) >= 0.75 else pack['sig_confirm']['bb']
        stoch_s = score_stoch_retournement(stoch_v) if abs(rsi_s) >= 0.65 else score_stoch_confirmation(stoch_v)
        b_v7 = (
            macro_trend * eff_weights['ema']
            + rsi_s * eff_weights['rsi']
            + stoch_s * eff_weights['stoch']
            + pack['s_macd'] * eff_weights['macd']
            + bb_s * eff_weights['bb']
            + n_score_norm * eff_weights['news']
        ) * 1.15
        raw_score = max(-100.0, min(100.0, b_v7 * 100.0))
        snap = {'ema': macro_trend, 'rsi': rsi_s, 'macd': pack['s_macd'], 'bb': bb_s, 'news': n_score_norm}
    else:
        vec = pack['sig_confirm'] if active_mode == 'CONFIRM' else pack['sig_retourn']
        b = sum(vec.get(k, 0.0) * w for k, w in eff_weights.items())
        raw_score = max(-100.0, min(100.0, b * 100.0))
        snap = {k: round(float(vec.get(k, 0.0)), 4) for k in eff_weights.keys()}

    adx_blocked = False
    # CORRECTIF #4 : Bouclier Anti-Tendance sur la famille Retournement (-862$ Brut en V9 éliminé !)
    if active_mode == 'RETOURN':
        extreme_capitulation = (abs(pack['s_stophunt']) >= 0.90 and pack['vol_ratio'] >= 2.2)
        if adx_val >= 28.0 and not extreme_capitulation:
            if raw_score < 0 and macro_trend >= 0.35:
                raw_score *= 0.35
                adx_blocked = True
            elif raw_score > 0 and macro_trend <= -0.35:
                raw_score *= 0.35
                adx_blocked = True
        if raw_score > 0 and not (pack['bullish_rebound'] or pack['shock_anticipation']):
            raw_score *= 0.72
        elif raw_score < 0 and not (pack['bearish_rebound'] or pack['shock_anticipation']):
            raw_score *= 0.72

    if active_mode == 'CONFIRM' and not pack['shock_anticipation']:
        if raw_score > 0 and pack['s_macd'] < -0.25 and pack['s_obv_confirm'] < -0.25:
            raw_score *= 0.55
        elif raw_score < 0 and pack['s_macd'] > 0.25 and pack['s_obv_confirm'] > 0.25:
            raw_score *= 0.55

    if pack['market_regime'] == 'UNCERTAIN' and abs(raw_score) < 76.0:
        raw_score *= 0.82

    return raw_score, snap, adx_blocked


async def analyze_asset(name: str, ticker: str):
    try:
        def fetch_multi_horizon():
            is_crypto = ticker.endswith('USDT')
            if is_crypto:
                ohlcv_5m = binance.fetch_ohlcv(ticker, timeframe='5m', limit=650)
                ohlcv_15m = binance.fetch_ohlcv(ticker, timeframe='15m', limit=500)
                ohlcv_1h = binance.fetch_ohlcv(ticker, timeframe='1h', limit=260)
                df5 = pd.DataFrame(ohlcv_5m, columns=['Datetime', 'Open', 'High', 'Low', 'Close', 'Volume'])
                df15 = pd.DataFrame(ohlcv_15m, columns=['Datetime', 'Open', 'High', 'Low', 'Close', 'Volume'])
                df1h = pd.DataFrame(ohlcv_1h, columns=['Datetime', 'Open', 'High', 'Low', 'Close', 'Volume'])
                w_m = 3.8
            else:
                stock = yf.Ticker(ticker)
                df5 = stock.history(period="15d", interval="5m")
                df15 = stock.history(period="1mo", interval="15m")
                df1h = stock.history(period="3mo", interval="1h")
                # Vérification du dernier prix temps réel via Finnhub Quote sur Actions/Indices US
                fh_sym = REALTIME_FINNHUB_QUOTE_MAP.get(name)
                if finnhub_client and fh_sym and not df5.empty and is_market_open(name):
                    try:
                        q = finnhub_client.quote(fh_sym)
                        live_c = float(q.get('c') or 0.0)
                        if live_c > 0:
                            df5.iloc[-1, df5.columns.get_loc('Close')] = live_c
                            df5.iloc[-1, df5.columns.get_loc('High')] = max(float(df5['High'].iloc[-1]), live_c)
                            df5.iloc[-1, df5.columns.get_loc('Low')] = min(float(df5['Low'].iloc[-1]), live_c)
                            if not df15.empty:
                                df15.iloc[-1, df15.columns.get_loc('Close')] = live_c
                    except Exception:
                        pass
                w_m = 2.4
            return df5, df15, df1h, w_m

        df_5m, df_15m, df_1h, wm = await asyncio.to_thread(fetch_multi_horizon)
        if df_5m.empty or df_15m.empty or df_1h.empty or len(df_1h) < 40 or len(df_5m) < 60 or len(df_15m) < 50:
            return None

        # ── 1. TENDANCE MACRO 1H & FORCE RELATIVE S&P 500 ──
        close_1h = df_1h['Close'].astype(float)
        m_ema50 = float(close_1h.ewm(span=50, adjust=False).mean().iloc[-1])
        m_ema200 = float(close_1h.ewm(span=200, adjust=False).mean().iloc[-1])
        ema_diff_macro_pct = (m_ema50 - m_ema200) / max(1e-9, m_ema200) * 100.0
        macro_trend = max(-1.0, min(1.0, ema_diff_macro_pct / 1.5))
        asset_ret_1h = float((close_1h.iloc[-1] / close_1h.iloc[-2] - 1.0) * 100.0) if len(close_1h) >= 2 else 0.0

        if name == 'S&P 500':
            runtime_cache['spy_change_1h'] = asset_ret_1h
            runtime_cache['spy_updated_ts'] = time.time()

        if name in US_STOCK_ASSETS and (time.time() - runtime_cache.get('spy_updated_ts', 0)) < 1800:
            rel_diff = asset_ret_1h - runtime_cache.get('spy_change_1h', 0.0)
            rel_spy_score = max(-1.0, min(1.0, rel_diff / 1.2))
        else:
            rel_spy_score = macro_trend * 0.65

        # ── 2. SENTIMENT NEWS & AGENT INSIDERS SEC ──
        n_score, n_count = 0.0, 0
        try:
            news_items = await asyncio.wait_for(asyncio.to_thread(fetch_news_safe, name), timeout=6)
            for ni in news_items:
                title = ni.get('title', '')
                if title:
                    n_score += analyzer.polarity_scores(title)['compound']
                    n_count += 1
        except Exception:
            pass
        n_score_norm = max(-1.0, min(1.0, n_score / max(1, n_count)))

        try:
            s_insider, insider_details = await asyncio.wait_for(
                asyncio.to_thread(insider_engine.analyze_insiders, name, binance), timeout=8
            )
        except Exception:
            s_insider, insider_details = 0.0, {}

        # ── 3. CALCUL DES DEUX PACKS D'HORIZON : 5M ET 15M ──
        pack_5m, pack_15m = await asyncio.to_thread(
            lambda: (
                _compute_pack_from_df(df_5m, name, '5M', macro_trend, wm, n_score_norm, s_insider, rel_spy_score),
                _compute_pack_from_df(df_15m, name, '15M', macro_trend, wm, n_score_norm, s_insider, rel_spy_score)
            )
        )

        # ── 4. PASSE 1 : SCORES DES BOTS STANDARDS & CHOIX D'HORIZON ──
        scores = {}
        bot_horizons = {}
        bot_snapshots = {}
        bot_adx_blocked = {}

        for n_bot, weights in TRADER_PROFILES.items():
            meta = BOT_META.get(n_bot, {})
            mode = meta.get('mode', 'CONFIRM')
            chosen_hz = choose_optimal_horizon(n_bot, name, pack_5m, pack_15m)
            bot_horizons[n_bot] = chosen_hz
            active_pack = pack_5m if chosen_hz == '5M' else pack_15m

            if mode == 'TEMOIN':
                if "Singe" in n_bot:
                    scores[n_bot] = random.uniform(-100.0, 100.0)
                elif "Permabull" in n_bot:
                    scores[n_bot] = 100.0
                else:
                    scores[n_bot] = -100.0
                bot_snapshots[n_bot] = {}
                bot_adx_blocked[n_bot] = False
                continue

            if mode == 'META':
                continue

            sc, snap, adx_blk = _score_single_bot_on_pack(n_bot, weights, meta, active_pack, macro_trend, n_score_norm)
            scores[n_bot] = sc
            bot_snapshots[n_bot] = snap
            bot_adx_blocked[n_bot] = adx_blk

        # ── 5. PASSE 2 : MÉTA-BOTS (CORRIGÉS SUR SIGNAUX FRAIS < 35 MIN) ──
        incubation_elapsed = (time.time() - meta_state.get('experiment_start_time', time.time())) >= (INCUBATION_DAYS * 86400)
        sorted_by_cap = sorted(paper_portfolio.items(), key=lambda x: x[1]['capital'], reverse=True)
        top10_bots = [n for n, _ in sorted_by_cap[:10]]
        top5_bots = [n for n, _ in sorted_by_cap[:5]]
        top3_bots = [n for n, _ in sorted_by_cap[:3]]
        bottom5_bots = [n for n, _ in sorted_by_cap[-5:]]
        bottom10_bots = [n for n, _ in sorted_by_cap[-10:]]

        now_ts = time.time()
        def group_fresh_score(bot_list):
            vals = []
            for b_name in bot_list:
                pos_b = paper_portfolio[b_name]['positions'].get(name)
                # CORRECTIF #10 : Ne compte une position ouverte que si elle est récente (< 35 min) !
                if pos_b and (now_ts - pos_b.get('open_time', 0)) <= 2100:
                    vals.append(80.0 if pos_b['type'] == 'LONG' else -80.0)
                elif b_name in scores:
                    vals.append(scores[b_name])
            return sum(vals) / len(vals) if vals else 0.0

        fam_confirm_avg = group_fresh_score([n for n, m in BOT_META.items() if m['famille'] == 'Confirmation'])
        fam_retourn_avg = group_fresh_score([n for n, m in BOT_META.items() if m['famille'] == 'Retournement'])
        fam_ml_avg      = group_fresh_score([n for n, m in BOT_META.items() if m['famille'] == 'Machine Learning'])
        fam_rl_avg      = group_fresh_score([n for n, m in BOT_META.items() if m['famille'] == 'Auto-Adaptatif RL'])
        fam_cam_avg     = group_fresh_score([n for n, m in BOT_META.items() if m['famille'] == 'Caméléon'])

        # CORRECTIF #6 : Consensus directionnel cohérent (Confirmation + Caméléon + ML + RL, sans l'opposition mécanique Retournement)
        directional_cohorts_avg = (fam_confirm_avg + fam_cam_avg + fam_ml_avg + fam_rl_avg) / 4.0
        cohort_5m_avg = group_fresh_score([n for n in scores if bot_horizons.get(n) == '5M'])
        cohort_15m_avg = group_fresh_score([n for n in scores if bot_horizons.get(n) == '15M'])

        for n_bot, meta in BOT_META.items():
            if meta.get('mode') != 'META':
                continue
            if not incubation_elapsed:
                scores[n_bot] = 0.0
                bot_snapshots[n_bot] = {}
                bot_adx_blocked[n_bot] = False
                continue

            m_type = meta.get('meta_type')
            m_score = 0.0
            if m_type == "TOP10_FOLLOW":
                m_score = group_fresh_score(top10_bots) * 1.30
            elif m_type == "TOP5_FOLLOW":
                m_score = group_fresh_score(top5_bots) * 1.35
            elif m_type == "FADE_BOTTOM5":
                m_score = -group_fresh_score(bottom5_bots) * 1.38
            elif m_type == "FADE_BOTTOM10":
                m_score = -group_fresh_score(bottom10_bots) * 1.35
            elif m_type == "DARWIN_TOP3":
                m_score = group_fresh_score(top3_bots) * 1.35
            elif m_type == "CORREL_CONF_ML":
                if fam_confirm_avg * fam_ml_avg > 0:
                    m_score = (fam_confirm_avg + fam_ml_avg) / 2.0 * 1.45
            elif m_type == "CORREL_RET_ML":
                if fam_retourn_avg * fam_ml_avg > 0:
                    m_score = (fam_retourn_avg + fam_ml_avg) / 2.0 * 1.45
            elif m_type == "CORREL_RL_CAM":
                if fam_rl_avg * fam_cam_avg > 0:
                    m_score = (fam_rl_avg + fam_cam_avg) / 2.0 * 1.40
            elif m_type == "GLOBAL_FOLLOW":
                m_score = directional_cohorts_avg * 1.55
            elif m_type == "GLOBAL_FADE":
                m_score = -directional_cohorts_avg * 1.65 if abs(directional_cohorts_avg) >= 44.0 else 0.0
            elif m_type == "WINRATE_LEADERS":
                pf_leaders = sorted(
                    [n for n, d in paper_portfolio.items() if d['trades'] >= 5],
                    key=lambda x: paper_portfolio[x].get('sum_win_net', 0.0) / max(1.0, paper_portfolio[x].get('sum_loss_net', 1.0)),
                    reverse=True
                )[:5]
                m_score = group_fresh_score(pf_leaders or top5_bots) * 1.32
            elif m_type == "BEST_HORIZON":
                best_hz = choose_optimal_horizon(n_bot, name, pack_5m, pack_15m)
                bot_horizons[n_bot] = best_hz
                m_score = (cohort_5m_avg if best_hz == '5M' else cohort_15m_avg) * 1.50

            scores[n_bot] = max(-100.0, min(100.0, m_score))
            bot_snapshots[n_bot] = {}
            bot_adx_blocked[n_bot] = False

        return {
            'name': name,
            'ticker': ticker,
            'prix': pack_5m['prix'],
            'macro_trend': macro_trend,
            'ema50_1h': m_ema50,
            'ema200_1h': m_ema200,
            'rel_spy': rel_spy_score,
            'news_score': n_score_norm,
            'insider_score': s_insider,
            'insider_details': insider_details,
            'pack_5m': pack_5m,
            'pack_15m': pack_15m,
            'scores': scores,
            'bot_horizons': bot_horizons,
            'bot_snapshots': bot_snapshots,
            'bot_adx_blocked': bot_adx_blocked,
        }

    except Exception as e:
        print(f"❌ Erreur analyse {name}: {e}")
        return None


# =====================================================================
# GESTION UNIFIÉE DES POSITIONS : MFE/MAE, TP1 35%, TRAILING & SORTIES
# =====================================================================
def compute_trailing_stop(pos: dict, best_price: float, atr: float) -> tuple[float, bool]:
    """CORRECTIF #2 : N'active le Trailing Stop qu'à partir de +2.5 ATR, à 1.75 ATR du sommet."""
    entry = pos['price']
    if atr <= 0:
        return pos['sl'], pos.get('trail_active', False)
    if pos['type'] == 'LONG':
        profit_atr = (best_price - entry) / atr
        if profit_atr < TRAIL_ACTIVATE_ATR:
            return pos['sl'], pos.get('trail_active', False)
        new_sl = best_price - (atr * TRAIL_DIST_ATR)
        return max(pos['sl'], new_sl), True
    else:
        profit_atr = (entry - best_price) / atr
        if profit_atr < TRAIL_ACTIVATE_ATR:
            return pos['sl'], pos.get('trail_active', False)
        new_sl = best_price + (atr * TRAIL_DIST_ATR)
        return min(pos['sl'], new_sl), True


async def evaluate_open_position_bar(
    n_bot: str, asset_name: str, pos: dict,
    bar_high: float, bar_low: float, bar_close: float,
    current_atr: float, current_score: float, top_10_names: list, channel
) -> bool:
    """
    Évalue une position ouverte avec les vrais extrêmes High/Low (utilisé à la fois par le
    Gardien rapide 2m et par le Scanner complet 10m !).
    """
    p = paper_portfolio[n_bot]
    pos_atr = max(1e-9, float(pos.get('atr', current_atr)))
    levier = LEVERAGE_MAP.get(asset_name, 3)
    entry = pos['price']
    horizon = pos.get('horizon', '15M')

    # Mise à jour MFE / MAE en multiples d'ATR via High et Low réels !
    if pos['type'] == 'LONG':
        fav_excursion_atr = max(0.0, (bar_high - entry) / pos_atr)
        adv_excursion_atr = max(0.0, (entry - bar_low) / pos_atr)
        best_px = max(pos.get('best_price', entry), bar_high)
    else:
        fav_excursion_atr = max(0.0, (entry - bar_low) / pos_atr)
        adv_excursion_atr = max(0.0, (bar_high - entry) / pos_atr)
        best_px = min(pos.get('best_price', entry), bar_low)

    pos['best_price'] = best_px
    pos['mfe_atr'] = max(float(pos.get('mfe_atr', 0.0)), fav_excursion_atr)
    pos['mae_atr'] = max(float(pos.get('mae_atr', 0.0)), adv_excursion_atr)

    modified = False
    shield_active = is_pre_close_shield_window(asset_name, horizon)
    shield_exit = False

    if shield_active:
        cur_prof_atr = ((bar_close - entry) / pos_atr) if pos['type'] == 'LONG' else ((entry - bar_close) / pos_atr)
        if cur_prof_atr < 1.5:
            shield_exit = True
        else:
            be_off = entry * (COUT_PAR_LEG * 2.5)
            pos['sl'] = max(pos['sl'], entry + be_off) if pos['type'] == 'LONG' else min(pos['sl'], entry - be_off)
            modified = True

    # 1. Prise de profit partielle TP1 (35% à +2.10 ATR) + Break-Even respirable
    hit_tp1_now = (pos['type'] == 'LONG' and bar_high >= pos['tp1']) or \
                  (pos['type'] == 'SHORT' and bar_low <= pos['tp1'])

    if not shield_exit and not pos.get('tp1_hit', False) and hit_tp1_now:
        tp1_exec_px = pos['tp1']
        days_tp1 = (time.time() - pos['open_time']) / 86400.0
        diff_pct_tp1 = abs(tp1_exec_px - entry) / entry
        full_notional = pos.get('notional', pos['margin'] * levier)
        closed_notional = full_notional * TP1_CLOSE_FRAC
        rem_notional = full_notional * (1.0 - TP1_CLOSE_FRAC)

        gross_tp1 = closed_notional * diff_pct_tp1
        f_ex_1 = closed_notional * (FRAIS_EXCHANGE * 2)
        f_sl_1 = closed_notional * ((SPREAD + SLIPPAGE) * 2)
        f_fu_1 = closed_notional * (days_tp1 * FUNDING_RATE_DAY)
        fees_tp1 = f_ex_1 + f_sl_1 + f_fu_1
        net_tp1 = gross_tp1 - fees_tp1

        p['capital'] += net_tp1
        p['total_fees'] = p.get('total_fees', 0.0) + fees_tp1
        pos['margin'] *= (1.0 - TP1_CLOSE_FRAC)
        pos['notional'] = rem_notional
        pos['tp1_hit'] = True
        pos['realized_tp1'] = net_tp1
        pos['gross_tp1'] = gross_tp1
        pos['fee_ex_tp1'] = f_ex_1
        pos['fee_sl_tp1'] = f_sl_1
        pos['fee_fu_tp1'] = f_fu_1

        be_buffer = max(entry * (COUT_PAR_LEG * 2.4), pos_atr * 0.20)
        if pos['type'] == 'LONG':
            pos['sl'] = max(pos['sl'], entry + be_buffer)
        else:
            pos['sl'] = min(pos['sl'], entry - be_buffer)
        modified = True

    # 2. Trailing Stop progressif au-delà de +2.5 ATR
    new_sl, trail_on = compute_trailing_stop(pos, best_px, pos_atr)
    if new_sl != pos['sl'] or trail_on != pos.get('trail_active', False):
        pos['sl'] = new_sl
        pos['trail_active'] = trail_on
        modified = True

    # 3. Vérification TP2 / SL / Retournement extrême via High/Low
    hit_tp2 = (pos['type'] == 'LONG' and bar_high >= pos['tp']) or \
              (pos['type'] == 'SHORT' and bar_low <= pos['tp'])
    hit_sl = (pos['type'] == 'LONG' and bar_low <= pos['sl']) or \
             (pos['type'] == 'SHORT' and bar_high >= pos['sl'])
    extreme_reversal = (current_score <= -84.0 and pos['type'] == 'LONG') or \
                       (current_score >= 84.0 and pos['type'] == 'SHORT')

    if hit_tp2 or hit_sl or shield_exit or extreme_reversal:
        if hit_sl and hit_tp2:
            hit_tp2 = False  # Conservateur si une bougie traverse les deux

        if hit_tp2:
            exit_px = pos['tp']
        elif hit_sl:
            exit_px = pos['sl']
        else:
            exit_px = bar_close

        duration_min = (time.time() - pos['open_time']) / 60.0
        days = duration_min / 1440.0
        price_diff_pct = (exit_px - entry) / entry if pos['type'] == 'LONG' else (entry - exit_px) / entry

        rem_notional = pos.get('notional', pos['margin'] * levier)
        gross_pnl = rem_notional * price_diff_pct

        fee_ex = rem_notional * (FRAIS_EXCHANGE * 2)
        fee_sl = rem_notional * ((SPREAD + SLIPPAGE) * 2)
        fee_fu = rem_notional * (days * FUNDING_RATE_DAY)
        frais_rem = fee_ex + fee_sl + fee_fu
        profit_rem = gross_pnl - frais_rem

        p['capital'] += profit_rem
        p['trades'] += 1
        p['total_fees'] = p.get('total_fees', 0.0) + frais_rem

        total_trade_gross = gross_pnl + pos.get('gross_tp1', 0.0)
        tot_ex = fee_ex + pos.get('fee_ex_tp1', 0.0)
        tot_sl = fee_sl + pos.get('fee_sl_tp1', 0.0)
        tot_fu = fee_fu + pos.get('fee_fu_tp1', 0.0)
        total_trade_fees = tot_ex + tot_sl + tot_fu
        total_trade_profit = profit_rem + pos.get('realized_tp1', 0.0)
        initial_notional = pos.get('initial_notional', rem_notional)

        if total_trade_profit > 0:
            p['wins'] += 1

        if shield_exit:
            reason_key, reason_str = 'shield', "🛡️ Bouclier Anti-Gap (Clôture Séance/Week-end)"
        elif hit_tp2:
            reason_key, reason_str = 'tp2', f"🎯 TP2 Final atteint (+{TP2_ATR_MULT} ATR)"
        elif hit_sl and pos.get('trail_active'):
            reason_key, reason_str = 'trail', "📈 Trailing Stop bénéficiaire encaissé"
        elif hit_sl and pos.get('tp1_hit'):
            reason_key, reason_str = 'tp1_be', "🛡️ Break-Even après TP1 (35% acquis)"
        elif hit_sl:
            reason_key, reason_str = 'sl', f"🛑 Stop-Loss (-{SL_ATR_MULT} ATR)"
        else:
            reason_key, reason_str = 'reversal', "🔄 Retournement extrême"

        record_bot_experience(
            n_bot, asset_name, pos, total_trade_gross,
            tot_ex, tot_sl, tot_fu, total_trade_profit, reason_key, duration_min
        )

        if p['capital'] > p['peak_capital']:
            p['peak_capital'] = p['capital']
        if p['peak_capital'] > 0:
            dd = (p['peak_capital'] - p['capital']) / p['peak_capital'] * 100.0
            if dd > p.get('max_drawdown', 0.0):
                p['max_drawdown'] = dd

        del p['positions'][asset_name]
        modified = True

        if channel and n_bot in top_10_names:
            rank_b = top_10_names.index(n_bot) + 1
            emoji_pf = "🟢" if total_trade_profit > 0 else "🔴"
            await channel.send(
                content=(
                    f"@everyone {emoji_pf} 💰 **[#{rank_b} TOP 10] {n_bot}** ferme **{asset_name}** `[Mode {horizon}]` ({reason_str})\n"
                    f"> **P&L Net : {total_trade_profit:+.2f}$** *(Brut: {total_trade_gross:+.2f}$ | Frais: -{total_trade_fees:.2f}$)* | "
                    f"Capital : **{p['capital']:.2f}$** (WR: {p['wins']}/{p['trades']})\n"
                    f"> ⏱️ *Durée : {duration_min:.0f}m | MFE : +{pos.get('mfe_atr',0):.1f} ATR | MAE : -{pos.get('mae_atr',0):.1f} ATR | Notionnel : {initial_notional:,.0f}$*"
                )
            )

    return modified


# =====================================================================
# GARDIEN TP/SL RAPIDE (TOUTES LES 2 MIN SUR POSITIONS ACTIVES UNIQUEMENT)
# =====================================================================
@tasks.loop(seconds=120)
async def position_guardian():
    """CORRECTIF #8 : Vérifie les High/Low toutes les 2 minutes sur les actifs ayant des positions ouvertes."""
    await bot.wait_until_ready()
    now = datetime.now()
    # Évite la collision exacte avec le grand scan des 10 minutes
    if now.minute % 10 == 0:
        return

    active_assets = set()
    for d in paper_portfolio.values():
        active_assets.update(d.get('positions', {}).keys())
    active_assets.update(human_trader.get('positions', {}).keys())

    open_active_assets = [a for a in active_assets if is_market_open(a)]
    if not open_active_assets:
        return

    try:
        channel = bot.get_channel(int(CHANNEL_ID)) or await bot.fetch_channel(int(CHANNEL_ID))
    except Exception:
        channel = None

    top_10_names = [
        n for n, _ in sorted(paper_portfolio.items(), key=lambda x: x[1]['capital'], reverse=True)[:10]
    ]
    modified = False

    def fetch_quick_bar(asset_name: str):
        ticker = ASSETS[asset_name]
        if ticker.endswith('USDT'):
            bars = binance.fetch_ohlcv(ticker, timeframe='1m', limit=3)
            if not bars:
                return None
            hi = max(float(b[2]) for b in bars[-2:])
            lo = min(float(b[3]) for b in bars[-2:])
            cl = float(bars[-1][4])
            return hi, lo, cl
        else:
            hist = yf.Ticker(ticker).history(period='1d', interval='2m')
            if hist.empty:
                return None
            tail = hist.iloc[-2:]
            hi = float(tail['High'].max())
            lo = float(tail['Low'].min())
            cl = float(tail['Close'].iloc[-1])
            fh_sym = REALTIME_FINNHUB_QUOTE_MAP.get(asset_name)
            if finnhub_client and fh_sym:
                try:
                    q = finnhub_client.quote(fh_sym)
                    lc = float(q.get('c') or 0.0)
                    if lc > 0:
                        cl = lc
                        hi = max(hi, lc)
                        lo = min(lo, lc)
                except Exception:
                    pass
            return hi, lo, cl

    for asset_name in open_active_assets:
        try:
            bar = await asyncio.wait_for(asyncio.to_thread(fetch_quick_bar, asset_name), timeout=8)
        except Exception:
            bar = None
        if not bar:
            continue
        hi, lo, cl = bar
        if cl <= 0:
            continue

        for n_bot, p in paper_portfolio.items():
            pos = p['positions'].get(asset_name)
            if not pos:
                continue
            was_mod = await evaluate_open_position_bar(
                n_bot, asset_name, pos, hi, lo, cl, pos.get('atr', cl * 0.01), 0.0, top_10_names, channel
            )
            if was_mod:
                modified = True

        # Vérification Trader Humain
        hpos = human_trader['positions'].get(asset_name)
        if hpos:
            h_sl, _ = compute_trailing_stop(hpos, max(hpos.get('best_price', hpos['price']), hi) if hpos['type'] == 'LONG' else min(hpos.get('best_price', hpos['price']), lo), hpos.get('atr', cl * 0.015))
            hpos['sl'] = h_sl
            hpos['best_price'] = max(hpos.get('best_price', hpos['price']), hi) if hpos['type'] == 'LONG' else min(hpos.get('best_price', hpos['price']), lo)
            hit_tp = (hpos['type'] == 'LONG' and hi >= hpos['tp']) or (hpos['type'] == 'SHORT' and lo <= hpos['tp'])
            hit_sl = (hpos['type'] == 'LONG' and lo <= hpos['sl']) or (hpos['type'] == 'SHORT' and hi >= hpos['sl'])
            if hit_tp or hit_sl:
                exec_px = hpos['tp'] if hit_tp else hpos['sl']
                hlevier = LEVERAGE_MAP.get(asset_name, 3)
                days = (time.time() - hpos['open_time']) / 86400.0
                diff_pct = (exec_px - hpos['price']) / hpos['price'] if hpos['type'] == 'LONG' else (hpos['price'] - exec_px) / hpos['price']
                notional = hpos.get('notionnel', hpos['margin'] * hlevier)
                gross = notional * diff_pct
                frais = notional * (COUT_PAR_LEG * 2 + days * FUNDING_RATE_DAY)
                profit = gross - frais
                human_trader['capital'] += profit
                human_trader['trades'] += 1
                human_trader['total_fees'] = human_trader.get('total_fees', 0.0) + frais
                if profit > 0:
                    human_trader['wins'] += 1
                if human_trader['capital'] > human_trader['peak_capital']:
                    human_trader['peak_capital'] = human_trader['capital']
                dd = (human_trader['peak_capital'] - human_trader['capital']) / max(1.0, human_trader['peak_capital']) * 100.0
                if dd > human_trader['max_drawdown']:
                    human_trader['max_drawdown'] = dd
                del human_trader['positions'][asset_name]
                modified = True
                if channel:
                    reason = "🎯 TP atteint" if hit_tp else "🛑 SL déclenché"
                    icon = "🟢" if profit > 0 else "🔴"
                    await channel.send(
                        content=(
                            f"@everyone {icon} **[VOUS]** {reason} sur **{asset_name}** | "
                            f"P&L Net : **{profit:+.2f}$** (Frais : -{frais:.2f}$) | Capital : **{human_trader['capital']:.2f}$**"
                        )
                    )

    if modified:
        await save_portfolio()


# =====================================================================
# BOUCLE DE SCAN PRINCIPALE V10.0 (20 MARCHÉS PARALLÉLISÉS | HYBRIDE 5M/15M)
# =====================================================================
@tasks.loop(seconds=60)
async def market_scanner():
    await bot.wait_until_ready()
    now = datetime.now()
    if now.minute % 10 != 0:
        return
    print(f"\n[{now.strftime('%H:%M:%S')}] ⚙️ Scan Symbiosis V10.0 (20 Marchés | Hybride 5M/15M) en cours...", flush=True)
    try:
        await asyncio.wait_for(_scan_inner(), timeout=240)
    except asyncio.TimeoutError:
        print("⚠️ market_scanner : timeout global 4min dépassé.")
    except Exception as e:
        print(f"❌ market_scanner erreur : {type(e).__name__}: {e}")


async def _scan_inner():
    try:
        channel = bot.get_channel(int(CHANNEL_ID)) or await bot.fetch_channel(int(CHANNEL_ID))
    except Exception as e:
        print(f"❌ Salon Discord introuvable {CHANNEL_ID}: {e}")
        return

    runtime_cache['ml_trains_this_cycle'] = 0
    modified = False
    now_ts = time.time()

    # Décroissance douce des seuils dynamiques en cas d'inactivité prolongée (> 6h) pour éviter tout gel
    for n_bot, p in paper_portfolio.items():
        cur_t = p.get('dynamic_threshold', float(SIGNAL_THRESHOLD))
        if cur_t > SIGNAL_THRESHOLD and (now_ts - p.get('last_threshold_decay_ts', now_ts)) >= 21600:
            p['dynamic_threshold'] = max(float(SIGNAL_THRESHOLD), round(cur_t - 0.6, 1))
            p['last_threshold_decay_ts'] = now_ts

    elapsed_days = (now_ts - meta_state.get('experiment_start_time', now_ts)) / 86400.0
    if elapsed_days >= INCUBATION_DAYS and not meta_state.get('hunt_opened_alert_sent', False):
        meta_state['hunt_opened_alert_sent'] = True
        modified = True
        await channel.send(
            content=(
                f"@everyone 🎺🐺 **LA CHASSE V10.0 EST OFFICIELLEMENT OUVERTE !**\n"
                f"> Les **{INCUBATION_DAYS} jours d'incubation** sur les **20 marchés** sont terminés.\n"
                f"> Les **12 Méta-Bots** (`Fade_Bottom10`, `Horizon_Arbiter`, `Crowd_Top10`, `Darwin_Top3`) entrent en chasse !"
            )
        )

    # 1. Analyser d'abord S&P 500 (s'il est ouvert) pour alimenter la Force Relative US, puis le reste en parallèle (Semaphore 4)
    open_markets = [(n, t) for n, t in ASSETS.items() if is_market_open(n)]
    if not open_markets:
        return

    sem = asyncio.Semaphore(4)
    async def _bounded_analyze(a_name, a_ticker):
        async with sem:
            try:
                return await asyncio.wait_for(analyze_asset(a_name, a_ticker), timeout=45)
            except Exception as exc:
                print(f"⚠️ Timeout/erreur analyze_asset({a_name}): {exc}")
                return None

    results_by_asset = {}
    spy_pair = [(n, t) for n, t in open_markets if n == 'S&P 500']
    other_pairs = [(n, t) for n, t in open_markets if n != 'S&P 500']

    if spy_pair:
        spy_res = await _bounded_analyze(*spy_pair[0])
        if spy_res:
            results_by_asset['S&P 500'] = spy_res

    batch_results = await asyncio.gather(*[_bounded_analyze(n, t) for n, t in other_pairs])
    for res in batch_results:
        if res and res.get('prix', 0) > 0:
            results_by_asset[res['name']] = res

    top_10_names = [
        n for n, _ in sorted(paper_portfolio.items(), key=lambda x: x[1]['capital'], reverse=True)[:10]
    ]
    session_label = get_current_session_label()
    weekday_label = datetime.now(timezone.utc).strftime('%a')

    # 2. Traitement des sorties et entrées sur chaque actif ouvert analysé
    for name, res in results_by_asset.items():
        scores = res['scores']
        bot_horizons = res['bot_horizons']
        bot_snapshots = res['bot_snapshots']
        bot_adx_blocked = res['bot_adx_blocked']
        levier = LEVERAGE_MAP.get(name, 3)
        a_class = ASSET_CLASS.get(name, 'Autre')

        for n_bot, score in scores.items():
            p = paper_portfolio[n_bot]
            bneck = p.setdefault('bottlenecks', {'max_score_seen': 0.0, 'below_thresh': 0, 'adx_blocked': 0, 'atr_low': 0, 'cooldown': 0, 'max_pos': 0})
            if abs(score) > bneck.get('max_score_seen', 0.0):
                bneck['max_score_seen'] = round(abs(score), 1)

            pos = p['positions'].get(name)

            # ── A. GESTION DES POSITIONS OUVERTES ──
            if pos:
                pos_hz = pos.get('horizon', '15M')
                pk = res['pack_5m'] if pos_hz == '5M' else res['pack_15m']
                was_mod = await evaluate_open_position_bar(
                    n_bot, name, pos,
                    pk['high'], pk['low'], pk['prix'],
                    pk['atr'], score, top_10_names, channel
                )
                if was_mod:
                    modified = True

            # ── B. OUVERTURE DE POSITION (HYBRIDE 5M/15M + FILTRES PROPRES) ──
            else:
                chosen_hz = bot_horizons.get(n_bot, '15M')
                pk = res['pack_5m'] if chosen_hz == '5M' else res['pack_15m']

                if len(p['positions']) >= MAX_POSITIONS_PER_BOT:
                    bneck['max_pos'] = bneck.get('max_pos', 0) + 1
                    continue

                if not can_open_new_trade(name, n_bot):
                    continue

                if not pk['atr_ok']:
                    bneck['atr_low'] = bneck.get('atr_low', 0) + 1
                    continue

                cd_map = p.get('cooldowns', {})
                if now_ts < cd_map.get(name, 0) or now_ts < cd_map.get('__GLOBAL__', 0):
                    bneck['cooldown'] = bneck.get('cooldown', 0) + 1
                    continue

                if bot_adx_blocked.get(n_bot, False):
                    bneck['adx_blocked'] = bneck.get('adx_blocked', 0) + 1

                bot_threshold = min(77.5, max(67.0, float(p.get('dynamic_threshold', SIGNAL_THRESHOLD))))
                if abs(score) < bot_threshold:
                    bneck['below_thresh'] = bneck.get('below_thresh', 0) + 1
                    continue

                # Protection anti- faillite : un bot ruiné (< 25$) ne trade plus
                if p['capital'] < 25.0:
                    continue

                meta = BOT_META.get(n_bot, {})
                ast_stat = p.get('asset_stats', {}).get(name, {'wins': 0, 'trades': 0, 'pnl': 0.0})
                specialist_mult = 1.0
                if meta.get('special') == 'SPECIALIST' and ast_stat['trades'] >= 4:
                    ast_wr = ast_stat['wins'] / ast_stat['trades']
                    if ast_wr < 0.38 and ast_stat['pnl'] < 0:
                        if abs(score) < 82.0:
                            continue
                        specialist_mult = 0.55
                    elif ast_wr >= 0.55 and ast_stat['pnl'] > 0:
                        specialist_mult = 1.25

                type_p = 'LONG' if score >= bot_threshold else 'SHORT'

                # Filtre de corrélation : si le bot a déjà une position dans la même classe d'actifs et le même sens, réduit la mise de 40%
                correl_mult = 1.0
                for open_ast, open_pos in p['positions'].items():
                    if ASSET_CLASS.get(open_ast) == a_class and open_pos.get('type') == type_p:
                        correl_mult = 0.60
                        break

                # CORRECTIF #3 : Capital strictement proportionnel au capital réel (fini max(100, cap) !)
                base_capital = p['capital']
                famille = meta.get('famille', '')
                if "Kelly" in n_bot or famille in ('Auto-Adaptatif RL', 'Machine Learning'):
                    kelly_f = compute_empirical_kelly_fraction(p)
                    m_target = base_capital * kelly_f * specialist_mult * correl_mult
                else:
                    m_target = base_capital * MARGIN_PER_TRADE * specialist_mult * correl_mult

                m_target = max(5.0, min(base_capital * 0.35, m_target))
                prix = pk['prix']
                atr = pk['atr']
                notional_value = m_target * levier
                frais_aller_retour_est = notional_value * (COUT_PAR_LEG * 2)

                sl_distance = atr * SL_ATR_MULT
                tp1_distance = atr * TP1_ATR_MULT
                tp2_distance = atr * TP2_ATR_MULT
                initial_risk_usd = notional_value * (sl_distance / max(1e-9, prix)) + frais_aller_retour_est

                p['positions'][name] = {
                    'type': type_p,
                    'horizon': chosen_hz,
                    'price': prix,
                    'best_price': prix,
                    'margin': m_target,
                    'notional': notional_value,
                    'initial_notional': notional_value,
                    'initial_risk_usd': round(initial_risk_usd, 3),
                    'sl': prix - sl_distance if type_p == 'LONG' else prix + sl_distance,
                    'tp1': prix + tp1_distance if type_p == 'LONG' else prix - tp1_distance,
                    'tp': prix + tp2_distance if type_p == 'LONG' else prix - tp2_distance,
                    'tp1_hit': False,
                    'trail_active': False,
                    'realized_tp1': 0.0,
                    'gross_tp1': 0.0,
                    'fee_ex_tp1': 0.0,
                    'fee_sl_tp1': 0.0,
                    'fee_fu_tp1': 0.0,
                    'mfe_atr': 0.0,
                    'mae_atr': 0.0,
                    'open_time': now_ts,
                    'atr': atr,
                    'entry_atr_pct': round(pk['atr_pct'], 3),
                    'entry_regime': pk['market_regime'],
                    'entry_shock': pk['shock_anticipation'],
                    'entry_session': session_label,
                    'entry_weekday': weekday_label,
                    'score_entry': round(score, 2),
                    'signals_snapshot': bot_snapshots.get(n_bot, {})
                }
                modified = True

                if n_bot in top_10_names:
                    rank_b = top_10_names.index(n_bot) + 1
                    atr_str = f"{pk['atr_pct']:.2f}%"
                    regime_str = pk['market_regime']
                    shock_badge = "⚡ **[CHOC]** " if pk['shock_anticipation'] else ""
                    pos_created = p['positions'][name]
                    await channel.send(
                        content=(
                            f"@everyone 🏆🚀 {shock_badge}**[#{rank_b} TOP 10] {n_bot}** ouvre **{type_p}** sur **{name}** `[Mode {chosen_hz}]` à **{prix:,.2f}$**\n"
                            f"> 💵 **Notionnel : {notional_value:,.2f}$** (Marge : {m_target:.2f}$ × Levier {levier}x) | Frais A/R : ~{frais_aller_retour_est:.2f}$\n"
                            f"> 🎯 **TP1 (35%+BE) : {pos_created['tp1']:,.2f}$** | 🎯 **TP2 : {pos_created['tp']:,.2f}$** | 🛑 **SL : {pos_created['sl']:,.2f}$**\n"
                            f"> 📊 Confiance : **{abs(score):.0f}%** (Seuil: {bot_threshold:.0f}%) | Régime : `{regime_str}` (ATR {chosen_hz}: {atr_str})"
                        )
                    )

        # ── C. ALERTE MOUVEMENT DE FOULE DU TOP 10 ──
        top_10_names = [
            n for n, _ in sorted(paper_portfolio.items(), key=lambda x: x[1]['capital'], reverse=True)[:10]
        ]
        top10_long = sum(1 for n in top_10_names if paper_portfolio[n]['positions'].get(name, {}).get('type') == 'LONG')
        top10_short = sum(1 for n in top_10_names if paper_portfolio[n]['positions'].get(name, {}).get('type') == 'SHORT')
        prev_crowd_state = meta_state.setdefault('last_crowd_alert', {}).get(name, 'NONE')

        if top10_long >= 6 and prev_crowd_state != f"LONG_{top10_long}":
            meta_state['last_crowd_alert'][name] = f"LONG_{top10_long}"
            modified = True
            await channel.send(
                content=(
                    f"@everyone 📊🔥 **MOUVEMENT DE FOULE TOP 10** : **{top10_long}/10** bots de l'élite sont **LONG** sur **{name}** "
                    f"(Prix : **{res['prix']:,.2f}$** | Levier {levier}x) ! 🟢"
                )
            )
        elif top10_short >= 6 and prev_crowd_state != f"SHORT_{top10_short}":
            meta_state['last_crowd_alert'][name] = f"SHORT_{top10_short}"
            modified = True
            await channel.send(
                content=(
                    f"@everyone 📊🚨 **MOUVEMENT DE FOULE TOP 10** : **{top10_short}/10** bots de l'élite sont **SHORT** sur **{name}** "
                    f"(Prix : **{res['prix']:,.2f}$** | Levier {levier}x) ! 🔴"
                )
            )
        elif top10_long < 6 and top10_short < 6:
            meta_state['last_crowd_alert'][name] = 'NONE'

    # Snapshot périodique de l'AUM pour calcul Sharpe / Drawdown global du fonds
    eq_snaps = meta_state.setdefault('equity_snapshots', [])
    total_aum_now = round(sum(d['capital'] for d in paper_portfolio.values()), 2)
    if not eq_snaps or (now_ts - eq_snaps[-1].get('ts', 0)) >= 3600:
        eq_snaps.append({'ts': int(now_ts), 'aum': total_aum_now})
        if len(eq_snaps) > 500:
            meta_state['equity_snapshots'] = eq_snaps[-500:]
        modified = True

    if modified:
        await save_portfolio()
        print(f"💾 Portefeuille Symbiosis V10.0 sauvegardé ({len(results_by_asset)} marchés actifs scannés).", flush=True)


# =====================================================================
# COMMANDES DISCORD V10.0 (AUDIT 12 SECTIONS + MENU 20 MARCHÉS)
# =====================================================================
@bot.command()
async def help(ctx):
    e = discord.Embed(title="📚 Commandes Symbiosis V10.0 (20 Marchés | Hybride 5m/15m | Audit 12 Sections)", color=0x9b59b6)
    e.add_field(name="🎯 Trading, Radar 20 Marchés & Audit", inline=False, value=(
        "`!sniper` : Radar interactif par menu déroulant sur les **20 marchés** (Crypto, Indices, Actions US, Matières 1ères)\n"
        "`!audit` : **Génère le rapport institutionnel V10.0 en 12 sections (`symbiosis_audit_v10.txt`)**\n"
        "`!hybride` : Comparatif en direct **Scalp 5M vs Swing 15M** (global et par actif)\n"
        "`!insiders [catégorie]` : Radar SEC Form 4 direct (NVDA, TSLA, AAPL...) & Baleines\n"
        "`!portfolio` / `!lb` : Top 10 et Classement général paginé\n"
        "`!chasse` / `!allpos` : Méta-Bots et positions actives"
    ))
    e.add_field(name="🧠 IA, RL & Supervision", inline=False, value=(
        "`!ml` : Statut des modèles Triple-Barrier `5M` & `15M`\n"
        "`!rl` : Poids appris (R-Multiple) et seuils dynamiques\n"
        "`!metrics` : Performance par famille (Brut vs Frais vs Net)\n"
        "`!marches` / `!couts` / `!resume` : Horaires NYSE/CME/Crypto, leviers et bilan"
    ))
    e.add_field(name="👤 Trader Humain (20 Actifs)", inline=False, value=(
        "`!buy <actif>` / `!sell <actif>` / `!close <actif>` (ex: `!buy nvda`, `!buy sp500`, `!buy btc`)\n"
        "`!mypos` / `!mystats` / `!rank`"
    ))
    await ctx.send(embed=e)


def _calc_pf(bucket: dict) -> float:
    gw = bucket.get('gross_wins', 0.0)
    gl = bucket.get('gross_losses', 0.0)
    if gl <= 0:
        return 9.99 if gw > 0 else 0.0
    return min(9.99, gw / gl)


@bot.command()
async def hybride(ctx):
    """Affiche en direct le duel scientifique Scalp 5M vs Swing 15M."""
    tot_5m = _empty_bucket()
    tot_15m = _empty_bucket()
    g_audit = meta_state.get('global_asset_audit', {})
    lines_assets = []

    for ast in ASSETS.keys():
        st = g_audit.get(ast, {})
        b5 = st.get('5M', _empty_bucket())
        b15 = st.get('15M', _empty_bucket())
        for k in tot_5m:
            tot_5m[k] += b5.get(k, 0)
            tot_15m[k] += b15.get(k, 0)
        if b5.get('trades', 0) + b15.get('trades', 0) > 0:
            leader = "15M 🏆" if b15.get('net_pnl', 0) >= b5.get('net_pnl', 0) else "5M ⚡"
            lines_assets.append(
                f"**{ast}** : `5M` {b5.get('net_pnl',0):+.1f}$ ({b5.get('trades',0)}T) vs "
                f"`15M` {b15.get('net_pnl',0):+.1f}$ ({b15.get('trades',0)}T) ➔ **{leader}**"
            )

    e = discord.Embed(
        title="⚖️ Duel Scientifique V10.0 : Scalp 5M vs Swing 15M/1H",
        description="Comparaison en conditions réelles pour sélectionner le meilleur horizon par marché :",
        color=0x3498db
    )
    wr5 = (tot_5m['wins'] / tot_5m['trades'] * 100) if tot_5m['trades'] > 0 else 0.0
    wr15 = (tot_15m['wins'] / tot_15m['trades'] * 100) if tot_15m['trades'] > 0 else 0.0
    e.add_field(
        name="⚡ Cohorte & Trades SCALP 5M",
        value=(
            f"Net : **{tot_5m['net_pnl']:+.2f}$** (Brut: {tot_5m['gross_pnl']:+.2f}$ | Frais: -{tot_5m['fees']:.2f}$)\n"
            f"Trades : **{tot_5m['trades']}** | WR : **{wr5:.1f}%** | PF : **{_calc_pf(tot_5m):.2f}**"
        ),
        inline=True
    )
    e.add_field(
        name="🌊 Cohorte & Trades SWING 15M",
        value=(
            f"Net : **{tot_15m['net_pnl']:+.2f}$** (Brut: {tot_15m['gross_pnl']:+.2f}$ | Frais: -{tot_15m['fees']:.2f}$)\n"
            f"Trades : **{tot_15m['trades']}** | WR : **{wr15:.1f}%** | PF : **{_calc_pf(tot_15m):.2f}**"
        ),
        inline=True
    )
    e.add_field(
        name="📊 Verdict par Marché (Top Actifs Tradés)",
        value="\n".join(lines_assets[:15]) if lines_assets else "*En attente des premiers trades clôturés V10.0...*",
        inline=False
    )
    await ctx.send(embed=e)


@bot.command(aliases=['export', 'diag'])
async def audit(ctx):
    """Génère le rapport d'audit institutionnel V10.0 en 12 sections complètes."""
    msg = await ctx.send("📊 Compilation du rapport institutionnel 12 sections `symbiosis_audit_v10.txt`...")

    all_bots = list(paper_portfolio.items())
    tc = sum(d['capital'] for _, d in all_bots)
    ti = sum(d['initial_capital'] for _, d in all_bots)
    tt = sum(d['trades'] for _, d in all_bots)
    tw = sum(d['wins'] for _, d in all_bots)
    tl = max(0, tt - tw)
    tf = sum(d.get('total_fees', 0.0) for _, d in all_bots)
    net_total = tc - ti
    gross_total = net_total + tf
    wr_global = (tw / tt * 100.0) if tt > 0 else 0.0

    sum_wins_net = sum(d.get('sum_win_net', 0.0) for _, d in all_bots)
    sum_losses_net = sum(d.get('sum_loss_net', 0.0) for _, d in all_bots)
    avg_win_net = (sum_wins_net / tw) if tw > 0 else 0.0
    avg_loss_net = (sum_losses_net / tl) if tl > 0 else 0.0
    payoff_ratio = (avg_win_net / avg_loss_net) if avg_loss_net > 0 else 0.0
    profit_factor = (sum_wins_net / sum_losses_net) if sum_losses_net > 0 else 0.0
    expectancy_trade = (net_total / tt) if tt > 0 else 0.0

    # Sharpe & MaxDD du fonds via snapshots horaires d'AUM
    snaps = meta_state.get('equity_snapshots', [])
    fund_mdd = 0.0
    sharpe_est = 0.0
    sortino_est = 0.0
    if len(snaps) >= 3:
        aums = [s['aum'] for s in snaps if s.get('aum', 0) > 0]
        peak_a = aums[0]
        rets = []
        for idx in range(1, len(aums)):
            peak_a = max(peak_a, aums[idx])
            fund_mdd = max(fund_mdd, (peak_a - aums[idx]) / peak_a * 100.0)
            rets.append((aums[idx] - aums[idx - 1]) / aums[idx - 1])
        if len(rets) >= 3:
            mean_r = float(np.mean(rets))
            std_r = float(np.std(rets))
            down_rets = [r for r in rets if r < 0]
            down_std = float(np.std(down_rets)) if len(down_rets) >= 2 else std_r
            sharpe_est = (mean_r / std_r * np.sqrt(24 * 365)) if std_r > 1e-9 else 0.0
            sortino_est = (mean_r / down_std * np.sqrt(24 * 365)) if down_std > 1e-9 else 0.0

    tot_reasons = {'tp1_be': 0, 'tp2': 0, 'sl': 0, 'trail': 0, 'shield': 0, 'reversal': 0}
    all_win_dur, all_loss_dur = [], []
    long_t_tot = sum(d.get('long_trades', 0) for _, d in all_bots)
    long_w_tot = sum(d.get('long_wins', 0) for _, d in all_bots)
    short_t_tot = sum(d.get('short_trades', 0) for _, d in all_bots)
    short_w_tot = sum(d.get('short_wins', 0) for _, d in all_bots)

    for _, d in all_bots:
        for k, v in d.get('exit_reasons', {}).items():
            tot_reasons[k] = tot_reasons.get(k, 0) + v
        all_win_dur.extend(d.get('win_durations_min', []))
        all_loss_dur.extend(d.get('loss_durations_min', []))

    avg_win_m = sum(all_win_dur) / len(all_win_dur) if all_win_dur else 0.0
    avg_loss_m = sum(all_loss_dur) / len(all_loss_dur) if all_loss_dur else 0.0
    exp_days = (time.time() - meta_state.get('experiment_start_time', time.time())) / 86400.0

    lines = []
    lines.append("=" * 96)
    lines.append(f"🧬 SYMBIOSIS ALGORITHM TRADING {SCHEMA_VERSION} — RAPPORT D'AUDIT INSTITUTIONNEL (12 SECTIONS)")
    lines.append(
        f"Date UTC : {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} | Durée Expérience : {exp_days:.2f} jours | "
        f"Marchés : {len(ASSETS)} | Seuil Base : {SIGNAL_THRESHOLD}% | Max Pos/Bot : {MAX_POSITIONS_PER_BOT}"
    )
    lines.append("=" * 96 + "\n")

    # SECTION 1
    lines.append("1. BILAN EXÉCUTIF & MÉTRIQUES INSTITUTIONNELLES (100 BOTS)")
    lines.append("-" * 96)
    lines.append(f"Capital Initial Total   : {ti:,.2f} $ (100 bots x {INITIAL_BOT_CAPITAL:.0f}$)")
    lines.append(f"Capital Actuel (AUM)    : {tc:,.2f} $ ({net_total / ti * 100:+.2f}%) | Max Drawdown Fonds : -{fund_mdd:.2f}%")
    lines.append(f"P&L BRUT (Avant Frais)  : {gross_total:+,.2f} $")
    lines.append(f"FRAIS TOTAUX PAYÉS      : -{tf:,.2f} $")
    lines.append(f"P&L NET FINAL           : {net_total:+,.2f} $")
    lines.append(f"Total Trades            : {tt} | Victoires : {tw} | Défaites : {tl} | Winrate Global : {wr_global:.2f}%")
    lines.append(f"Gain Moyen Net          : +{avg_win_net:.2f} $ | Perte Moyenne Nette : -{avg_loss_net:.2f} $ | Payoff Ratio : {payoff_ratio:.2f}")
    lines.append(f"Profit Factor Net       : {profit_factor:.2f} | Expectancy / Trade : {expectancy_trade:+.2f} $ | Sharpe : {sharpe_est:+.2f} | Sortino : {sortino_est:+.2f}")
    lines.append(f"Bots > 300$ (Net +)     : {sum(1 for _, d in all_bots if d['capital'] > 300.0)} / 100 | Bots Gagnants en BRUT : {sum(1 for _, d in all_bots if (d['capital'] - 300.0 + d.get('total_fees', 0.0)) > 0)} / 100")
    lines.append(f"Bots Actifs (>=1 trade) : {sum(1 for _, d in all_bots if d['trades'] > 0)} / 100 | Durée Moy Gain : {avg_win_m:.1f}m | Durée Moy Perte : {avg_loss_m:.1f}m\n")

    # SECTION 2
    fb = meta_state.get('fee_breakdown', {})
    avg_atr_entry = (fb.get('atr_pct_sum', 0.0) / max(1, fb.get('trades_count', 1)))
    tot_r_sum = max(1, sum(tot_reasons.values()))
    lines.append("2. DÉCOMPOSITION DE LA FRICTION & MOTIFS DE CLÔTURE")
    lines.append("-" * 96)
    lines.append(
        f"Friction Décomposée     : Frais Exchange = -{fb.get('exchange',0):.2f}$ | "
        f"Spread+Slippage = -{fb.get('spread_slippage',0):.2f}$ | Funding Overnight = -{fb.get('funding',0):.2f}$"
    )
    lines.append(
        f"Coût Moyen / Trade      : -{(tf / max(1, tt)):.2f}$ | ATR Moyen à l'entrée : {avg_atr_entry:.2f}% "
        f"(Ratio Frais A/R {COUT_PAR_LEG*2*100:.2f}% / ATR = {(COUT_PAR_LEG*2*100 / max(0.01, avg_atr_entry) * 100):.1f}%)"
    )
    lines.append(f"- TP2 Final (+{TP2_ATR_MULT} ATR)         : {tot_reasons.get('tp2',0)} ({tot_reasons.get('tp2',0)/tot_r_sum*100:.1f}%)")
    lines.append(f"- Trailing Stop (+{TRAIL_ACTIVATE_ATR}+ ATR)    : {tot_reasons.get('trail',0)} ({tot_reasons.get('trail',0)/tot_r_sum*100:.1f}%)")
    lines.append(f"- TP1 (35%) + Sortie Break-Even : {tot_reasons.get('tp1_be',0)} ({tot_reasons.get('tp1_be',0)/tot_r_sum*100:.1f}%)")
    lines.append(f"- Stop-Loss (-{SL_ATR_MULT} ATR)         : {tot_reasons.get('sl',0)} ({tot_reasons.get('sl',0)/tot_r_sum*100:.1f}%)")
    lines.append(f"- Bouclier Anti-Gap Séance/WE   : {tot_reasons.get('shield',0)} ({tot_reasons.get('shield',0)/tot_r_sum*100:.1f}%)")
    lines.append(f"- Retournement extrême (>=84%)  : {tot_reasons.get('reversal',0)} ({tot_reasons.get('reversal',0)/tot_r_sum*100:.1f}%)\n")

    # SECTION 3 : DUEL SCIENTIFIQUE SCALP 5M vs SWING 15M (GLOBAL + PAR MARCHÉ)
    lines.append("3. LABORATOIRE HYBRIDE : COMPARATIF SCALP 5M vs SWING 15M (POUR CALIBRAGE V11)")
    lines.append("-" * 96)
    g_audit = meta_state.get('global_asset_audit', {})
    hz_totals = {'5M': _empty_bucket(), '15M': _empty_bucket()}
    for ast_n in ASSETS.keys():
        for hz_k in ('5M', '15M'):
            b = g_audit.get(ast_n, {}).get(hz_k, _empty_bucket())
            for kk in hz_totals[hz_k]:
                hz_totals[hz_k][kk] += b.get(kk, 0)
    for hz_k in ('5M', '15M'):
        b = hz_totals[hz_k]
        wr_h = (b['wins'] / b['trades'] * 100.0) if b['trades'] > 0 else 0.0
        exp_h = (b['net_pnl'] / b['trades']) if b['trades'] > 0 else 0.0
        lines.append(
            f"GLOBAL {hz_k:<4} | Trades: {b['trades']:>5} | WR: {wr_h:>5.1f}% | PF: {_calc_pf(b):>4.2f} | "
            f"Brut: {b['gross_pnl']:>+9.2f}$ | Frais: -{b['fees']:>8.2f}$ | Net: {b['net_pnl']:>+9.2f}$ | Exp/T: {exp_h:>+6.2f}$"
        )
    lines.append("-" * 96)
    lines.append(f"{'Marché':<14} | {'5M_Tr':>5} | {'5M_WR':>6} | {'5M_Net':>9} | {'15M_Tr':>6} | {'15M_WR':>6} | {'15M_Net':>9} | {'Meilleur Horizon V11'}")
    lines.append("-" * 96)
    for ast_n in ASSETS.keys():
        b5 = g_audit.get(ast_n, {}).get('5M', _empty_bucket())
        b15 = g_audit.get(ast_n, {}).get('15M', _empty_bucket())
        wr5 = (b5['wins'] / b5['trades'] * 100.0) if b5['trades'] > 0 else 0.0
        wr15 = (b15['wins'] / b15['trades'] * 100.0) if b15['trades'] > 0 else 0.0
        if b5['trades'] == 0 and b15['trades'] == 0:
            rec = "En attente"
        elif b15['net_pnl'] > b5['net_pnl']:
            rec = "SWING 15M/1H"
        elif b5['net_pnl'] > b15['net_pnl']:
            rec = "SCALP 5M"
        else:
            rec = "Égalité"
        lines.append(
            f"{ast_n:<14} | {b5['trades']:>5} | {wr5:>5.1f}% | {b5['net_pnl']:>+8.2f}$ | "
            f"{b15['trades']:>6} | {wr15:>5.1f}% | {b15['net_pnl']:>+8.2f}$ | {rec}"
        )
    lines.append("\n")

    # SECTION 4 : ASYMÉTRIE DIRECTIONNELLE LONG vs SHORT & PAR ACTIF
    lines.append("4. PERFORMANCE DÉTAILLÉE PAR ACTIF & ASYMÉTRIE LONG vs SHORT (20 MARCHÉS)")
    lines.append("-" * 96)
    l_wr_g = (long_w_tot / long_t_tot * 100.0) if long_t_tot > 0 else 0.0
    s_wr_g = (short_w_tot / short_t_tot * 100.0) if short_t_tot > 0 else 0.0
    lines.append(f"Total LONG  : {long_t_tot} trades (WR: {l_wr_g:.1f}%) | Total SHORT : {short_t_tot} trades (WR: {s_wr_g:.1f}%)")
    lines.append(f"{'Actif':<13} | {'Classe':<10} | {'Trades':>6} | {'WR%':>5} | {'Brut':>9} | {'Frais':>8} | {'Net':>9} | {'Long_Net(WR)':>16} | {'Short_Net(WR)':>16}")
    lines.append("-" * 112)
    for ast_name in ASSETS.keys():
        st = g_audit.get(ast_name, {})
        t_c = st.get('trades', 0)
        w_r = (st.get('wins', 0) / t_c * 100.0) if t_c > 0 else 0.0
        lt, lw, lnet = st.get('long_t', 0), st.get('long_w', 0), st.get('long_net', 0.0)
        st_t, sw, snet = st.get('short_t', 0), st.get('short_w', 0), st.get('short_net', 0.0)
        lwr = (lw / lt * 100.0) if lt > 0 else 0.0
        swr = (sw / st_t * 100.0) if st_t > 0 else 0.0
        cls_short = ASSET_CLASS.get(ast_name, '')[:10]
        lines.append(
            f"{ast_name:<13} | {cls_short:<10} | {t_c:>6} | {w_r:>4.1f}% | {st.get('gross_pnl',0):>+8.2f}$ | "
            f"-{st.get('fees',0):>6.2f}$ | {st.get('net_pnl',0):>+8.2f}$ | "
            f"{lnet:>+8.2f}$({lwr:>4.0f}%) | {snet:>+8.2f}$({swr:>4.0f}%)"
        )
    lines.append("\n")

    # SECTION 5 : ANALYSE MFE / MAE
    mm = meta_state.get('mfe_mae_global', {})
    wn, ln, sl_tot = max(1, mm.get('win_n', 0)), max(1, mm.get('loss_n', 0)), max(1, mm.get('sl_total', 0))
    lines.append("5. ANALYSE D'EXCURSION MFE / MAE (CALIBRATION SCIENTIFIQUE DES TP / SL)")
    lines.append("-" * 96)
    lines.append(f"Trades Gagnants ({mm.get('win_n',0)}) : Excursion Favorable Max (MFE) moy = +{mm.get('win_mfe_sum',0)/wn:.2f} ATR | Adverse (MAE) moy = -{mm.get('win_mae_sum',0)/wn:.2f} ATR")
    lines.append(f"Trades Perdants ({mm.get('loss_n',0)}) : Excursion Favorable Max (MFE) moy = +{mm.get('loss_mfe_sum',0)/ln:.2f} ATR | Adverse (MAE) moy = -{mm.get('loss_mae_sum',0)/ln:.2f} ATR")
    lines.append(
        f"Stop-Loss ayant d'abord été gagnants : >= +1.0 ATR avant SL = {mm.get('sl_reached_1atr',0)}/{mm.get('sl_total',0)} "
        f"({mm.get('sl_reached_1atr',0)/sl_tot*100:.1f}%) | >= +1.5 ATR avant SL = {mm.get('sl_reached_15atr',0)}/{mm.get('sl_total',0)} "
        f"({mm.get('sl_reached_15atr',0)/sl_tot*100:.1f}%)\n"
    )

    # SECTION 6 : MATRICE PAR RÉGIME DE MARCHÉ
    lines.append("6. PERFORMANCE PAR RÉGIME DE MARCHÉ ADX & CHOCS")
    lines.append("-" * 96)
    for r_name, b in sorted(meta_state.get('regime_audit', {}).items()):
        wr_b = (b['wins'] / b['trades'] * 100.0) if b['trades'] > 0 else 0.0
        lines.append(f"{r_name:<18} | Trades: {b['trades']:>5} | WR: {wr_b:>5.1f}% | PF: {_calc_pf(b):>4.2f} | Brut: {b['gross_pnl']:>+9.2f}$ | Net: {b['net_pnl']:>+9.2f}$")
    lines.append("\n")

    # SECTION 7 : MATRICE TEMPORELLE (SESSIONS & JOURS)
    lines.append("7. PERFORMANCE PAR SESSION HORAIRE & JOUR DE LA SEMAINE")
    lines.append("-" * 96)
    for s_name, b in sorted(meta_state.get('session_audit', {}).items()):
        wr_b = (b['wins'] / b['trades'] * 100.0) if b['trades'] > 0 else 0.0
        lines.append(f"Session {s_name:<18} | Trades: {b['trades']:>5} | WR: {wr_b:>5.1f}% | PF: {_calc_pf(b):>4.2f} | Net: {b['net_pnl']:>+9.2f}$")
    for w_name, b in sorted(meta_state.get('weekday_audit', {}).items()):
        wr_b = (b['wins'] / b['trades'] * 100.0) if b['trades'] > 0 else 0.0
        lines.append(f"Jour    {w_name:<18} | Trades: {b['trades']:>5} | WR: {wr_b:>5.1f}% | PF: {_calc_pf(b):>4.2f} | Net: {b['net_pnl']:>+9.2f}$")
    lines.append("\n")

    # SECTION 8 : COURBE DE CALIBRATION DES SCORES D'ENTRÉE
    lines.append("8. COURBE DE CALIBRATION DES SCORES DE CONVICTION (70% -> 100%)")
    lines.append("-" * 96)
    for band_k in ["70-74%", "75-79%", "80-84%", "85-89%", "90-100%"]:
        b = meta_state.get('score_band_audit', {}).get(band_k, _empty_bucket())
        wr_b = (b['wins'] / b['trades'] * 100.0) if b['trades'] > 0 else 0.0
        exp_b = (b['net_pnl'] / b['trades']) if b['trades'] > 0 else 0.0
        lines.append(f"Tranche {band_k:<10} | Trades: {b['trades']:>5} | WR: {wr_b:>5.1f}% | PF: {_calc_pf(b):>4.2f} | Net: {b['net_pnl']:>+9.2f}$ | Exp/Trade: {exp_b:>+6.2f}$")
    lines.append("\n")

    # SECTION 9 : ATTRIBUTION D'ALPHA PAR INDICATEUR (18 BRIQUES)
    lines.append("9. ATTRIBUTION D'ALPHA PAR INDICATEUR QUANTITATIF (18 SIGNAUX)")
    lines.append("-" * 96)
    lines.append(f"{'Indicateur':<14} | {'Align Moy Gains':>15} | {'Align Moy Pertes':>16} | {'Spread Edge':>12} | {'Contribution PnL Pondérée'}")
    lines.append("-" * 96)
    ind_alpha = meta_state.get('indicator_alpha', {})
    sorted_inds = sorted(ind_alpha.items(), key=lambda x: x[1].get('pnl_weighted', 0.0), reverse=True)
    for k_ind, ia in sorted_inds:
        wa = (ia['win_align_sum'] / ia['win_count']) if ia.get('win_count', 0) > 0 else 0.0
        la = (ia['loss_align_sum'] / ia['loss_count']) if ia.get('loss_count', 0) > 0 else 0.0
        edge_sp = wa - la
        lines.append(f"{k_ind:<14} | {wa:>+15.3f} | {la:>+16.3f} | {edge_sp:>+12.3f} | {ia.get('pnl_weighted',0.0):>+12.2f}$")
    lines.append("\n")

    # SECTION 10 : PERFORMANCE PAR FAMILLE & COHORTE D'HORIZON
    lines.append("10. PERFORMANCE PAR FAMILLE DE BOTS & PRÉFÉRENCE D'HORIZON")
    lines.append("-" * 96)
    fams = defaultdict(list)
    for n in paper_portfolio:
        fams[BOT_META.get(n, {}).get("famille", "Autre")].append(n)
    lines.append(f"{'Famille':<20} | {'Bots':>4} | {'Trades':>6} | {'WR %':>6} | {'PF':>5} | {'PnL Brut':>11} | {'Frais':>10} | {'PnL Net':>11}")
    lines.append("-" * 96)
    for fam, noms in fams.items():
        f_net = sum(paper_portfolio[n]['capital'] - INITIAL_BOT_CAPITAL for n in noms)
        f_fees = sum(paper_portfolio[n].get('total_fees', 0.0) for n in noms)
        f_gross = f_net + f_fees
        f_tr = sum(paper_portfolio[n]['trades'] for n in noms)
        f_wi = sum(paper_portfolio[n]['wins'] for n in noms)
        f_wr = (f_wi / f_tr * 100.0) if f_tr > 0 else 0.0
        f_sw = sum(paper_portfolio[n].get('sum_win_net', 0.0) for n in noms)
        f_sl = sum(paper_portfolio[n].get('sum_loss_net', 0.0) for n in noms)
        f_pf = (f_sw / f_sl) if f_sl > 0 else 0.0
        lines.append(f"{fam:<20} | {len(noms):>4} | {f_tr:>6} | {f_wr:>5.1f}% | {f_pf:>5.2f} | {f_gross:>+10.2f}$ | -{f_fees:>8.2f}$ | {f_net:>+10.2f}$")
    lines.append("\n")

    # SECTION 11 : SANTÉ ML MULTI-HORIZON, DÉRIVE RL & GOULETS D'ÉTRANGLEMENT (BOTTLENECKS)
    lines.append("11. SANTÉ DU MACHINE LEARNING (5M/15M), DÉRIVE RL & DIAGNOSTIC BOTS PEU ACTIFS")
    lines.append("-" * 96)
    ml_st = ml_engine.get_status(list(ASSETS.keys()))
    for ast_n, hz_map in ml_st.items():
        s5, s15 = hz_map.get('5M', {}), hz_map.get('15M', {})
        st5 = f"ACTIF(Val:{s5.get('accuracy',0):.0%},PF:{s5.get('oos_pf',0):.2f})" if s5.get('trained') else s5.get('reason', 'wait')
        st15 = f"ACTIF(Val:{s15.get('accuracy',0):.0%},PF:{s15.get('oos_pf',0):.2f})" if s15.get('trained') else s15.get('reason', 'wait')
        lines.append(f"ML {ast_n:<13} | 5M: {st5:<34} | 15M: {st15}")
    lines.append("-" * 96)
    inactive_bots = [(n, d) for n, d in all_bots if d['trades'] == 0]
    if inactive_bots:
        lines.append(f"Bots à 0 trade ({len(inactive_bots)}) — Analyse Bottlenecks :")
        for nb, db in inactive_bots[:15]:
            bn = db.get('bottlenecks', {})
            lines.append(
                f"  - {nb:<34} | MaxScoreVu: {bn.get('max_score_seen',0):>4.1f}% | "
                f"SousSeuil: {bn.get('below_thresh',0)} | ADXBlock: {bn.get('adx_blocked',0)} | ATRBas: {bn.get('atr_low',0)}"
            )
    else:
        lines.append("Aucun bot inactif : 100% des bots éligibles fonctionnent normalement !")
    lines.append("\n")

    # SECTION 12 : JOURNAL DES DERNIERS TRADES & CSV ENRICHI DES 100 BOTS
    lines.append("12A. JOURNAL DES 20 DERNIERS TRADES CLÔTURÉS")
    lines.append("-" * 96)
    for tr_item in meta_state.get('recent_trades_log', [])[-20:]:
        lines.append(
            f"[{tr_item['ts']}] {tr_item['bot']:<32} | {tr_item['asset']:<11} | {tr_item['dir']:<5} | {tr_item['hz']:<3} | "
            f"Net: {tr_item['net']:>+6.2f}$ (Frais:-{tr_item['fees']:.2f}$) | {tr_item['reason']:<6} | "
            f"MFE:+{tr_item['mfe']:.1f} MAE:-{tr_item['mae']:.1f} | {tr_item['dur']:.0f}m"
        )
    lines.append("\n12B. TABLEAU COMPLET DES 100 BOTS (CSV ENRICHI V10.0)")
    lines.append("-" * 96)
    lines.append(
        "Rang;Bot;Famille;Horizon_Pref;Capital;PnL_Net;PnL_Brut;Frais;Trades;Wins;WR_Pct;"
        "Long_T;Short_T;Profit_Factor;Payoff;Avg_MFE_ATR;Avg_MAE_ATR;MaxDD_Pct;Seuil;TP1_BE;TP2;Trail;SL;Best_Asset"
    )
    sorted_all = sorted(all_bots, key=lambda x: x[1]['capital'], reverse=True)
    for rk, (b_name, d) in enumerate(sorted_all, 1):
        meta_b = BOT_META.get(b_name, {})
        fam = meta_b.get("famille", "Bot")
        hz_p = meta_b.get("horizon_pref", "15M")
        cap = d['capital']
        net_p = cap - d['initial_capital']
        fees_p = d.get('total_fees', 0.0)
        gross_p = net_p + fees_p
        tr_c = d['trades']
        wi_c = d['wins']
        lo_c = max(1, tr_c - wi_c)
        wr_p = (wi_c / tr_c * 100.0) if tr_c > 0 else 0.0
        sw_b = d.get('sum_win_net', 0.0)
        sl_b = d.get('sum_loss_net', 0.0)
        pf_b = min(9.99, sw_b / sl_b) if sl_b > 0 else (9.99 if sw_b > 0 else 0.0)
        pay_b = ((sw_b / max(1, wi_c)) / (sl_b / lo_c)) if (wi_c > 0 and sl_b > 0) else 0.0
        avg_mfe = d.get('mfe_atr_sum', 0.0) / max(1, tr_c)
        avg_mae = d.get('mae_atr_sum', 0.0) / max(1, tr_c)
        mdd = d.get('max_drawdown', 0.0)
        thr = d.get('dynamic_threshold', SIGNAL_THRESHOLD)
        ex_r = d.get('exit_reasons', {})
        ast_s = d.get('asset_stats', {})
        best_ast = max(ast_s.items(), key=lambda x: x[1].get('pnl', 0.0))[0] if ast_s else "-"
        lines.append(
            f"{rk};{b_name};{fam};{hz_p};{cap:.2f};{net_p:+.2f};{gross_p:+.2f};-{fees_p:.2f};"
            f"{tr_c};{wi_c};{wr_p:.1f};{d.get('long_trades',0)};{d.get('short_trades',0)};"
            f"{pf_b:.2f};{pay_b:.2f};{avg_mfe:.2f};{avg_mae:.2f};{mdd:.1f};{thr:.1f};"
            f"{ex_r.get('tp1_be',0)};{ex_r.get('tp2',0)};{ex_r.get('trail',0)};{ex_r.get('sl',0)};{best_ast}"
        )

    report_text = "\n".join(lines)
    buffer = io.BytesIO(report_text.encode('utf-8'))
    file_discord = discord.File(fp=buffer, filename="symbiosis_audit_v10.txt")
    await msg.delete()
    await ctx.send(
        content="📁 **Voici le rapport d'audit institutionnel V10.0 (`symbiosis_audit_v10.txt` — 12 sections + comparatif 5M vs 15M sur les 20 marchés)** :",
        file=file_discord
    )


@bot.command()
async def insiders(ctx, *, categorie: str = "actions"):
    """Affiche le rapport SEC Form 4 + Orderbook par catégorie pour respecter la limite Discord."""
    cat = categorie.lower().strip()
    if cat in ("crypto", "cryptos"):
        target_assets = [a for a in ASSETS if a in CRYPTO_ASSETS]
        label = "Crypto & Carnet d'Ordres Baleines"
    elif cat in ("matieres", "mp", "commodities", "or"):
        target_assets = [a for a in ASSETS if a in (FUTURES_ASSETS | INDEX_ASSETS)]
        label = "Indices US & Matières Premières"
    else:
        target_assets = [a for a in ASSETS if a in US_STOCK_ASSETS]
        label = "Actions US Mega-Volume (SEC Form 4 Direct)"

    msg = await ctx.send(f"🕵️‍♂️ Scrutation SEC Form 4 ({label}) en cours...")
    e = discord.Embed(
        title=f"🕵️‍♂️ Radar Initiés — {label}",
        description="Utilise `!insiders actions`, `!insiders matieres` ou `!insiders crypto`.",
        color=0x1abc9c
    )
    for asset_name in target_assets:
        score, det = await asyncio.to_thread(insider_engine.analyze_insiders, asset_name, binance)
        sc_pct = score * 100.0
        icon = "🟢 Accumulation" if sc_pct >= 15 else ("🔴 Distribution" if sc_pct <= -15 else "⚪ Neutre")
        notables = "\n".join(f"• *{t}*" for t in det.get('notable_trades', [])[:2]) or "• *Pas d'opération majeure récente*"
        ob_str = f" | Carnet : `{det.get('ob_imbalance_pct', 0):+.1f}%`" if asset_name in CRYPTO_ASSETS else ""
        e.add_field(
            name=f"{asset_name} ({ASSETS[asset_name]}) — {icon} ({sc_pct:+.0f}%)",
            value=(
                f"💵 Achats `P`: **{det.get('buy_usd', 0):,.0f}$** ({det.get('buyers_count', 0)}) | "
                f"💸 Ventes `S`: **{det.get('sell_usd', 0):,.0f}$** ({det.get('sellers_count', 0)})\n"
                f"📊 MSPR : `{det.get('mspr_avg', 0):+.1f}`{ob_str}\n{notables}"
            ),
            inline=False
        )
    await msg.edit(content=None, embed=e)


@bot.command()
async def sniper(ctx):
    """Menu déroulant interactif supportant les 20 marchés sans dépasser les limites Discord."""
    class AssetSelect(discord.ui.Select):
        def __init__(self):
            options = [
                discord.SelectOption(
                    label=f"{a_name} ({ticker})",
                    value=a_name,
                    description=f"{ASSET_CLASS[a_name]} | Levier {LEVERAGE_MAP.get(a_name, 3)}x"
                )
                for a_name, ticker in ASSETS.items()
            ]
            super().__init__(placeholder="🎯 Choisis l'un des 20 marchés à inspecter (5m + 15m + 1h)...", min_values=1, max_values=1, options=options)

        async def callback(self, interaction: discord.Interaction):
            asset_name = self.values[0]
            await interaction.response.defer()
            res = await analyze_asset(asset_name, ASSETS[asset_name])
            if not res or res.get('prix', 0) == 0:
                return await interaction.followup.send(
                    f"⚠️ Données temporairement indisponibles pour **{asset_name}**.", ephemeral=True
                )

            scores = res['scores']
            p5 = res['pack_5m']
            p15 = res['pack_15m']
            avg_confirm = sum(scores.get(n, 0) for n, m in BOT_META.items() if m['famille'] == 'Confirmation') / 22.0
            avg_cam = sum(scores.get(n, 0) for n, m in BOT_META.items() if m['famille'] == 'Caméléon') / 15.0
            sc_ref = scores.get("Morph_Instit_Cameleon", avg_confirm)
            ins_sc = res.get('insider_score', 0) * 100.0
            rel_spy = res.get('rel_spy', 0) * 100.0

            color = 0x2ecc71 if sc_ref >= 35 else (0xe74c3c if sc_ref <= -35 else 0xf1c40f)
            market_status = "🟢 Ouvert" if is_market_open(asset_name) else "🔴 Fermé"
            rec_hz = choose_optimal_horizon("Morph_Instit_Cameleon", asset_name, p5, p15)

            embed = discord.Embed(
                title=f"🎯 Radar Sniper V10.0 : {asset_name} ({ASSETS[asset_name]})",
                description=(
                    f"Prix : **{res['prix']:,.2f} $** | Marché : {market_status} | Levier : **{LEVERAGE_MAP.get(asset_name,3)}x**\n"
                    f"Horizon Optimal Hybride actuel : **`{rec_hz}`** | Force Relative S&P 500 : **`{rel_spy:+.0f}%`**\n"
                    f"• **5M** : ATR `{p5['atr_pct']:.2f}%` ({'✅' if p5['atr_ok'] else '⚠️ bas'}) | ADX `{p5['adx']:.0f}` (`{p5['market_regime']}`) | ML `{p5['ml_score']*100:+.0f}%`\n"
                    f"• **15M** : ATR `{p15['atr_pct']:.2f}%` ({'✅' if p15['atr_ok'] else '⚠️ bas'}) | ADX `{p15['adx']:.0f}` (`{p15['market_regime']}`) | ML `{p15['ml_score']*100:+.0f}%`"
                ),
                color=color
            )
            embed.add_field(
                name=f"⚖️ Consensus V10.0 (Seuil : {SIGNAL_THRESHOLD}%)",
                value=(
                    f"Morph_Instit_Cameleon : **{sc_ref:+.0f}%** `{create_pb(sc_ref, -100, 100, 12)}`\n"
                    f"Confirmation : **{avg_confirm:+.0f}%** | Caméléons : **{avg_cam:+.0f}%** | Insiders SEC : **{ins_sc:+.0f}%**"
                ),
                inline=False
            )
            await interaction.followup.send(embed=embed)

    class SniperView(discord.ui.View):
        def __init__(self):
            super().__init__(timeout=180)
            self.add_item(AssetSelect())

    await ctx.send(
        embed=discord.Embed(
            title=f"🎛️ Terminal Sniper Symbiosis V10.0 — 20 Marchés Mondiaux",
            description="Sélectionne une Action US (`NVDA`, `TSLA`, `AAPL`...), un Indice (`S&P 500`, `Nasdaq`), une Matière Première ou une Crypto ci-dessous :",
            color=0x2c3e50
        ),
        view=SniperView()
    )


@bot.command()
async def marches(ctx):
    e = discord.Embed(title="🕐 État des 20 Marchés (NYSE/NASDAQ, CME & Crypto 24/7)", color=0x2c3e50)
    by_cls = defaultdict(list)
    for name in ASSETS:
        st_ico = "🟢" if is_market_open(name) else "🔴"
        ent_ico = "✅" if can_open_new_trade(name, "Standard") else "🛡️"
        by_cls[ASSET_CLASS[name]].append(f"{st_ico}{ent_ico} **{name}** (`{ASSETS[name]}` · {LEVERAGE_MAP[name]}x)")
    for cls_name, items in by_cls.items():
        e.add_field(name=f"📂 {cls_name} ({len(items)})", value="\n".join(items), inline=True)
    now_ny = datetime.now(timezone.utc).astimezone(NY_TZ)
    e.set_footer(text=f"New York : {now_ny.strftime('%H:%M %Z')} | Session : {get_current_session_label()} | 🟢=Ouvert ✅=Entrées OK")
    await ctx.send(embed=e)


@bot.command()
async def chasse(ctx):
    start_t = meta_state.get('experiment_start_time', time.time())
    elapsed_s = time.time() - start_t
    target_s = INCUBATION_DAYS * 86400
    remaining_s = max(0.0, target_s - elapsed_s)
    days_done = elapsed_s / 86400.0

    if remaining_s == 0:
        status_str = "🟢 **LA CHASSE EST OUVERTE !** Les 12 Méta-Bots tradent activement sur les 20 marchés."
        color = 0x2ecc71
    else:
        rem_d = int(remaining_s // 86400)
        rem_h = int((remaining_s % 86400) // 3600)
        status_str = f"⏳ **En incubation** : encore **{rem_d}j {rem_h}h** avant l'entrée en chasse."
        color = 0xf1c40f

    e = discord.Embed(title="🐺 Statut des Méta-Bots V10.0", description=status_str, color=color)
    e.add_field(name="Progression", value=f"`{create_pb(days_done, 0, INCUBATION_DAYS, 15)}` ({days_done:.1f} / {INCUBATION_DAYS} jours)", inline=False)
    sorted_b = sorted(paper_portfolio.items(), key=lambda x: x[1]['capital'], reverse=True)
    top5 = ", ".join(f"**{n}** ({d['capital']:.0f}$)" for n, d in sorted_b[:5])
    bot5 = ", ".join(f"**{n}** ({d['capital']:.0f}$)" for n, d in sorted_b[-5:])
    e.add_field(name="🏆 Élite suivie (`Top5` / `Top10`)", value=top5, inline=False)
    e.add_field(name="💀 Cibles inversées (`Fade_Bottom10`)", value=bot5, inline=False)
    await ctx.send(embed=e)


@bot.command()
async def rl(ctx):
    e = discord.Embed(
        title="🧬 Bots Auto-Adaptatifs V10.0 (Apprentissage R-Multiple & Seuil Borné)",
        description="Coefficients ajustés sur le R-Multiple brut (plafond seuil : 77.5% avec décroissance auto) :",
        color=0x9b59b6
    )
    rl_bots = [n for n, m in BOT_META.items() if m.get('famille') == 'Auto-Adaptatif RL']
    for n in sorted(rl_bots, key=lambda x: paper_portfolio[x]['capital'], reverse=True)[:10]:
        d = paper_portfolio[n]
        w = d.get('custom_weights') or TRADER_PROFILES[n]
        w_str = " • ".join(f"`{k}`:{v*100:.0f}%" for k, v in sorted(w.items(), key=lambda item: item[1], reverse=True))
        thresh = d.get('dynamic_threshold', SIGNAL_THRESHOLD)
        pnl = d['capital'] - d['initial_capital']
        hz = BOT_META[n].get('horizon_pref', 'HYBRID')
        e.add_field(
            name=f"{'🟢' if pnl>=0 else '🔴'} {n} [{hz}] ({d['capital']:.2f}$ | {d['wins']}W/{d['trades']}T | Seuil: {thresh:.1f}%)",
            value=w_str,
            inline=False
        )
    await ctx.send(embed=e)


@bot.command()
async def portfolio(ctx):
    e = discord.Embed(title="🏆 Top 10 Bots — Symbiosis V10.0", color=0xf1c40f)
    for idx, (n, d) in enumerate(sorted(paper_portfolio.items(), key=lambda x: x[1]['capital'], reverse=True)[:10], 1):
        pnl_pct = (d['capital'] - d['initial_capital']) / d['initial_capital'] * 100.0
        wr = (d['wins'] / d['trades'] * 100.0) if d['trades'] > 0 else 0.0
        fees = d.get('total_fees', 0.0)
        hz = BOT_META.get(n, {}).get('horizon_pref', '15M')
        e.add_field(
            name=f"#{idx} {n} [{hz}]",
            value=f"**{d['capital']:.2f}$** ({pnl_pct:+.1f}%) | WR: **{wr:.0f}%** ({d['wins']}/{d['trades']}) | Frais: -{fees:.2f}$",
            inline=False
        )
    await ctx.send(embed=e)


@bot.command(aliases=['mlstatus'])
async def ml(ctx):
    status_dict = ml_engine.get_status(list(ASSETS.keys()))
    e = discord.Embed(
        title="🧠 Moteur Machine Learning V10.0 (Triple-Barrier 5M & 15M)",
        description="**Purged Walk-Forward** | **Gate OOS Profit Factor >= 1.02** | **20 Marchés**",
        color=0x3498db
    )
    lines_out = []
    active_c = 0
    for asset, hz_map in status_dict.items():
        s5, s15 = hz_map.get('5M', {}), hz_map.get('15M', {})
        if s5.get('trained'):
            active_c += 1
        if s15.get('trained'):
            active_c += 1
        txt5 = f"🟢`{s5['accuracy']:.0%}`(PF `{s5['oos_pf']:.2f}`)" if s5.get('trained') else f"⚪`{s5.get('reason','attente')[:14]}`"
        txt15 = f"🟢`{s15['accuracy']:.0%}`(PF `{s15['oos_pf']:.2f}`)" if s15.get('trained') else f"⚪`{s15.get('reason','attente')[:14]}`"
        lines_out.append(f"**{asset}** : `5M` {txt5} | `15M` {txt15}")

    mid = len(lines_out) // 2
    e.add_field(name="📊 Marchés (1/2)", value="\n".join(lines_out[:mid]), inline=False)
    e.add_field(name="📊 Marchés (2/2)", value="\n".join(lines_out[mid:]), inline=False)
    e.set_footer(text=f"Modèles validés actifs : {active_c}/{len(ASSETS)*2} | Utilise !audit pour le détail complet des features")
    await ctx.send(embed=e)


@bot.command()
async def lb(ctx):
    all_entries = list(paper_portfolio.items()) + [(HUMAN_NAME, human_trader)]
    sorted_bots = sorted(all_entries, key=lambda x: x[1]['capital'], reverse=True)
    chunk_size = 15
    nb_pages = -(-len(sorted_bots) // chunk_size)

    def build_page(page):
        chunk = sorted_bots[page * chunk_size:(page + 1) * chunk_size]
        lines = []
        for rank, (name, d) in enumerate(chunk, start=page * chunk_size + 1):
            pnl = ((d['capital'] - d['initial_capital']) / d['initial_capital']) * 100.0
            wr = (d['wins'] / d['trades'] * 100.0) if d['trades'] > 0 else 0.0
            famille = "Humain" if name == HUMAN_NAME else f"{BOT_META.get(name, {}).get('famille', 'Bot')}·{BOT_META.get(name, {}).get('horizon_pref', '')}"
            medals = {1: "🥇", 2: "🥈", 3: "🥉"}
            medal = medals.get(rank, f"`#{rank:>3}`")
            pnl_icon = "🟢" if pnl >= 0 else "🔴"
            fees = d.get('total_fees', 0.0)
            lines.append(
                f"{medal} **{name}** ({famille})\n"
                f"   {pnl_icon} **{d['capital']:.2f}$** ({pnl:+.1f}%) | WR: {wr:.0f}% ({d['wins']}/{d['trades']}) | Frais: -{fees:.1f}$"
            )
        return "\n".join(lines)

    class LBView(discord.ui.View):
        def __init__(self, page=0):
            super().__init__(timeout=120)
            self.page = page

        def build_embed(self):
            tc = sum(d['capital'] for _, d in sorted_bots)
            ti = sum(d['initial_capital'] for _, d in sorted_bots)
            e = discord.Embed(
                title=f"🏆 Classement Général V10.0 — {len(sorted_bots)} Participants",
                description=build_page(self.page),
                color=0xf1c40f
            )
            e.set_footer(text=f"Page {self.page+1}/{nb_pages} | AUM Global: {tc:,.2f}$ ({((tc-ti)/ti*100):+.2f}%)")
            return e

        @discord.ui.button(label="◀", style=discord.ButtonStyle.secondary)
        async def prev(self, interaction, button):
            self.page = max(0, self.page - 1)
            await interaction.response.edit_message(embed=self.build_embed(), view=self)

        @discord.ui.button(label="▶", style=discord.ButtonStyle.secondary)
        async def next(self, interaction, button):
            self.page = min(nb_pages - 1, self.page + 1)
            await interaction.response.edit_message(embed=self.build_embed(), view=self)

    v = LBView()
    await ctx.send(embed=v.build_embed(), view=v)


@bot.command()
async def metrics(ctx):
    familles = defaultdict(list)
    for n in paper_portfolio:
        fam = BOT_META.get(n, {}).get("famille", "Autre")
        familles[fam].append(n)

    e = discord.Embed(title="📊 Performance par Famille V10.0 (Brut vs Frais vs Net)", color=0x2ecc71)
    fam_results = []
    for fam, noms in familles.items():
        tc = sum(paper_portfolio[n]['capital'] for n in noms)
        ti = sum(paper_portfolio[n]['initial_capital'] for n in noms)
        tf = sum(paper_portfolio[n].get('total_fees', 0.0) for n in noms)
        tt = sum(paper_portfolio[n]['trades'] for n in noms)
        tw = sum(paper_portfolio[n]['wins'] for n in noms)
        wr = (tw / tt * 100.0) if tt > 0 else 0.0
        pnl = ((tc - ti) / ti) * 100.0 if ti > 0 else 0.0
        gross_diff = (tc - ti) + tf
        fam_results.append((fam, tc, pnl, len(noms), tf, wr, gross_diff))
    fam_results.sort(key=lambda x: x[2], reverse=True)

    for fam, tc, pnl, count, tf, wr, gross_diff in fam_results:
        pnl_icon = "🟢" if pnl >= 0 else "🔴"
        e.add_field(
            name=f"🏷️ {fam} ({count} bots)",
            value=f"{pnl_icon} Net: **{tc:,.1f}$** ({pnl:+.2f}%) | Brut: **{gross_diff:+.1f}$** | Frais: **-{tf:.1f}$** | WR: **{wr:.1f}%**",
            inline=False
        )
    await ctx.send(embed=e)


@bot.command()
async def couts(ctx):
    e = discord.Embed(
        title="💸 Leviers Institutionnels & Coûts de Friction V10.0",
        description=f"Frais A/R : **{COUT_PAR_LEG*2*100:.2f}%** du notionnel | Mise de base : **{MARGIN_PER_TRADE*100:.0f}%** (~66$ sur 300$)",
        color=0x2ecc71
    )
    by_cls = defaultdict(list)
    for name in ASSETS:
        lev = LEVERAGE_MAP.get(name, 3)
        notional_ex = 66.0 * lev
        fee_ar = notional_ex * (COUT_PAR_LEG * 2)
        by_cls[ASSET_CLASS[name]].append(f"**{name}** : `{lev}x` ➔ Notionnel `{notional_ex:.0f}$` (Frais A/R : `{fee_ar:.2f}$`)")
    for cls_n, items in by_cls.items():
        e.add_field(name=cls_n, value="\n".join(items), inline=False)
    await ctx.send(embed=e)


@bot.command()
async def allpos(ctx):
    actives = {n: d for n, d in paper_portfolio.items() if d['positions']}
    if not actives:
        return await ctx.send("😴 Aucun bot n'a de position ouverte actuellement.")
    desc = ""
    for n, d in sorted(actives.items(), key=lambda x: x[1]['capital'], reverse=True)[:25]:
        pos_str = ", ".join([
            f"{p['type']} **{ast}** `[{p.get('horizon','15M')}]` ({p.get('notional', 0):.0f}${' ✅TP1' if p.get('tp1_hit') else ''})"
            for ast, p in d['positions'].items()
        ])
        desc += f"🤖 **{n}** ({d['capital']:.1f}$) : {pos_str}\n"
    await ctx.send(embed=discord.Embed(title=f"📜 Positions Actives ({len(actives)} bots)", description=desc, color=0x3498db))


@bot.command()
async def resume(ctx):
    all_bots = list(paper_portfolio.items())
    tc = sum(d['capital'] for _, d in all_bots)
    ti = sum(d['initial_capital'] for _, d in all_bots)
    tt = sum(d['trades'] for _, d in all_bots)
    tw = sum(d['wins'] for _, d in all_bots)
    tf = sum(d.get('total_fees', 0.0) for _, d in all_bots)
    gross_tot = (tc - ti) + tf
    wr = (tw / tt * 100.0) if tt > 0 else 0.0
    positives = sum(1 for _, d in all_bots if d['capital'] > d['initial_capital'])
    best = max(all_bots, key=lambda x: x[1]['capital'])
    worst = min(all_bots, key=lambda x: x[1]['capital'])

    e = discord.Embed(title="📋 Résumé Exécutif Symbiosis V10.0 (20 Marchés | Hybride 5m/15m)", color=0x2c3e50)
    e.add_field(name="💰 AUM Global", value=f"**{tc:,.2f}$** ({((tc-ti)/ti*100):+.2f}%)\nBrut : **{gross_tot:+,.2f}$** | Frais : **-{tf:,.2f}$**", inline=True)
    e.add_field(name="🎯 Activité & Rentabilité", value=f"Trades : **{tt}** (WR: **{wr:.1f}%**)\nBots > 300$ : **{positives}/100**", inline=True)
    e.add_field(name="🏆 Meilleur vs 💀 Pire", value=f"🥇 **{best[0]}** : {best[1]['capital']:.2f}$\n💀 **{worst[0]}** : {worst[1]['capital']:.2f}$", inline=False)
    await ctx.send(embed=e)


# =====================================================================
# COMMANDES TRADER HUMAIN (COMPATIBLES 20 MARCHÉS)
# =====================================================================
ASSET_ALIASES = {
    'btc': 'Bitcoin', 'bitcoin': 'Bitcoin',
    'eth': 'Ethereum', 'ethereum': 'Ethereum',
    'sol': 'Solana', 'solana': 'Solana',
    'sp500': 'S&P 500', 'spy': 'S&P 500', 's&p': 'S&P 500', 's&p 500': 'S&P 500',
    'nasdaq': 'Nasdaq 100', 'qqq': 'Nasdaq 100', 'ndx': 'Nasdaq 100',
    'or': 'Or', 'gold': 'Or',
    'argent': 'Argent', 'silver': 'Argent',
    'platine': 'Platine', 'platinum': 'Platine',
    'oil': 'Crude Oil', 'petrole': 'Crude Oil', 'crude': 'Crude Oil',
    'nvda': 'NVIDIA', 'nvidia': 'NVIDIA',
    'tsla': 'Tesla', 'tesla': 'Tesla',
    'aapl': 'Apple', 'apple': 'Apple',
    'msft': 'Microsoft', 'microsoft': 'Microsoft',
    'amzn': 'Amazon', 'amazon': 'Amazon',
    'meta': 'Meta', 'facebook': 'Meta',
    'googl': 'Alphabet', 'google': 'Alphabet', 'alphabet': 'Alphabet',
    'amd': 'AMD',
    'pltr': 'Palantir', 'palantir': 'Palantir',
    'coin': 'Coinbase', 'coinbase': 'Coinbase',
    'avgo': 'Broadcom', 'broadcom': 'Broadcom',
}

def resolve_asset(arg: str):
    key = arg.lower().strip()
    if key in ASSET_ALIASES:
        return ASSET_ALIASES[key]
    for a_name in ASSETS:
        if a_name.lower() == key:
            return a_name
    return None

async def open_human_position(ctx, asset_name: str, direction: str):
    if not is_market_open(asset_name):
        return await ctx.send(f"🔴 Le marché **{asset_name}** est actuellement fermé.")
    if asset_name in human_trader['positions']:
        return await ctx.send(f"⚠️ Position déjà ouverte sur **{asset_name}**.")
    if len(human_trader['positions']) >= 4:
        return await ctx.send("⚠️ Maximum 4 positions simultanées.")

    msg = await ctx.send(f"🔍 Analyse de **{asset_name}** en cours...")
    res = await analyze_asset(asset_name, ASSETS[asset_name])
    if not res or res.get('prix', 0) == 0:
        return await msg.edit(content="❌ Impossible de récupérer le prix.")

    pk = res['pack_15m']
    prix, atr = pk['prix'], pk['atr']
    base_cap = max(25.0, human_trader['capital'])
    marge = base_cap * MARGIN_PER_TRADE
    levier = LEVERAGE_MAP.get(asset_name, 3)
    notional = marge * levier
    sl = (prix - atr * SL_ATR_MULT) if direction == 'LONG' else (prix + atr * SL_ATR_MULT)
    tp = (prix + atr * TP2_ATR_MULT) if direction == 'LONG' else (prix - atr * TP2_ATR_MULT)

    human_trader['positions'][asset_name] = {
        'type': direction, 'price': prix, 'best_price': prix, 'margin': marge,
        'sl': sl, 'tp': tp, 'open_time': time.time(), 'atr': atr,
        'notionnel': notional,
    }
    await save_portfolio()
    e = discord.Embed(title=f"{'🟢' if direction=='LONG' else '🔴'} Position Humaine Ouverte — {asset_name}", color=0x2ecc71 if direction == 'LONG' else 0xe74c3c)
    e.add_field(name="Valeur du Trade", value=f"**{notional:,.2f}$** (Marge {marge:.1f}$ × {levier}x)", inline=False)
    e.add_field(name="Entrée / TP / SL", value=f"Entrée: **{prix:,.2f}$** | 🎯 TP: **{tp:,.2f}$** | 🛑 SL: **{sl:,.2f}$**", inline=False)
    await msg.edit(content=None, embed=e)

@bot.command()
async def buy(ctx, *, asset_arg: str = None):
    asset_name = resolve_asset(asset_arg or "")
    if not asset_name:
        return await ctx.send("Usage: `!buy btc|eth|sol|sp500|nasdaq|nvda|tsla|aapl|msft|amzn|meta|googl|amd|pltr|coin|avgo|or|argent|oil|platine`")
    await open_human_position(ctx, asset_name, 'LONG')

@bot.command()
async def sell(ctx, *, asset_arg: str = None):
    asset_name = resolve_asset(asset_arg or "")
    if not asset_name:
        return await ctx.send("Usage: `!sell btc|eth|sol|sp500|nasdaq|nvda|tsla|aapl|msft|amzn|meta|googl|amd|pltr|coin|avgo|or|argent|oil|platine`")
    await open_human_position(ctx, asset_name, 'SHORT')

@bot.command()
async def close(ctx, *, asset_arg: str = None):
    asset_name = resolve_asset(asset_arg or "")
    if not asset_name or asset_name not in human_trader['positions']:
        return await ctx.send("Aucune position active sur cet actif.")
    pos = human_trader['positions'][asset_name]
    ticker = ASSETS[asset_name]
    if ticker.endswith('USDT'):
        ohlcv = binance.fetch_ohlcv(ticker, '1m', limit=1)
        prix_exit = float(ohlcv[-1][4]) if ohlcv else pos['price']
    else:
        hist = yf.Ticker(ticker).history(period='5d', interval='5m')
        prix_exit = float(hist['Close'].iloc[-1]) if not hist.empty else pos['price']

    levier = LEVERAGE_MAP.get(asset_name, 3)
    days = (time.time() - pos['open_time']) / 86400.0
    diff_pct = (prix_exit - pos['price']) / pos['price'] if pos['type'] == 'LONG' else (pos['price'] - prix_exit) / pos['price']
    notional = pos.get('notionnel', pos['margin'] * levier)
    gross = notional * diff_pct
    frais = notional * (COUT_PAR_LEG * 2 + days * FUNDING_RATE_DAY)
    profit = gross - frais

    human_trader['capital'] += profit
    human_trader['trades'] += 1
    human_trader['total_fees'] = human_trader.get('total_fees', 0.0) + frais
    if profit > 0:
        human_trader['wins'] += 1
    del human_trader['positions'][asset_name]
    await save_portfolio()
    await ctx.send(f"{'🟢' if profit>0 else '🔴'} Position **{asset_name}** fermée : **{profit:+.2f}$** net (Brut: {gross:+.2f}$ | Frais: -{frais:.2f}$) | Capital: **{human_trader['capital']:.2f}$**")

@bot.command()
async def mypos(ctx):
    if not human_trader['positions']:
        e = discord.Embed(title="👤 Tes positions", description="Aucune position ouverte.\nUtilise `!buy <actif>` ou `!sell <actif>`.", color=0x95a5a6)
        e.add_field(name="Capital disponible", value=f"**{human_trader['capital']:.2f}$**", inline=True)
        return await ctx.send(embed=e)
    msg = await ctx.send("🔄 Récupération des prix en temps réel...")
    e = discord.Embed(title="👤 Tes positions ouvertes", color=0x3498db)
    total_pnl = 0.0
    for asset_name, pos in human_trader['positions'].items():
        ticker = ASSETS[asset_name]
        levier = LEVERAGE_MAP.get(asset_name, 3)
        try:
            if ticker.endswith('USDT'):
                ohlcv = binance.fetch_ohlcv(ticker, '1m', limit=1)
                prix_now = float(ohlcv[-1][4]) if ohlcv else pos['price']
            else:
                hist = yf.Ticker(ticker).history(period='5d', interval='5m')
                prix_now = float(hist['Close'].iloc[-1]) if not hist.empty else pos['price']
        except Exception:
            prix_now = pos['price']
        days = (time.time() - pos['open_time']) / 86400.0
        diff_pct = (prix_now - pos['price']) / pos['price'] if pos['type'] == 'LONG' else (pos['price'] - prix_now) / pos['price']
        notional = pos.get('notionnel', pos['margin'] * levier)
        gross = notional * diff_pct
        frais = notional * (COUT_PAR_LEG * 2 + days * FUNDING_RATE_DAY)
        pnl = gross - frais
        total_pnl += pnl
        pnl_icon = "🟢" if pnl >= 0 else "🔴"
        e.add_field(
            name=f"📍 {asset_name} ({pos['type']} ×{levier})",
            value=(
                f"Entrée : **{pos['price']:,.2f}$** | Actuel : **{prix_now:,.2f}$**\n"
                f"P&L Net latent : {pnl_icon} **{pnl:+.2f}$** (Taille : {notional:,.0f}$ | Frais : -{frais:.2f}$)\n"
                f"🛑 SL : {pos['sl']:,.2f}$ | 🎯 TP : {pos['tp']:,.2f}$"
            ),
            inline=False
        )
    e.add_field(name="Bilan latent", value=f"P&L latent : **{total_pnl:+.2f}$** | Equity : **{human_trader['capital']+total_pnl:.2f}$**", inline=False)
    await msg.edit(content=None, embed=e)

@bot.command()
async def mystats(ctx):
    h = human_trader
    pnl_total = ((h['capital'] - h['initial_capital']) / h['initial_capital']) * 100.0
    wr = (h['wins'] / h['trades'] * 100.0) if h['trades'] > 0 else 0.0
    e = discord.Embed(title="👤 Tes statistiques de trading", color=0x9b59b6)
    e.add_field(name="Capital", value=f"**{h['capital']:.2f}$** ({pnl_total:+.1f}%)\nFrais payés : -{h.get('total_fees', 0.0):.2f}$", inline=True)
    e.add_field(name="Performance", value=f"Trades : **{h['trades']}** (WR: **{wr:.1f}%**)\nMax DD : -{h['max_drawdown']:.1f}%", inline=True)
    await ctx.send(embed=e)

@bot.command()
async def rank(ctx):
    all_entries = list(paper_portfolio.items()) + [(HUMAN_NAME, human_trader)]
    sorted_all = sorted(all_entries, key=lambda x: x[1]['capital'], reverse=True)
    rank_num = next((i + 1 for i, (n, _) in enumerate(sorted_all) if n == HUMAN_NAME), 0)
    total = len(sorted_all)
    e = discord.Embed(title=f"🏆 Ton rang : #{rank_num} / {total}", color=0xf1c40f)
    for i in range(max(0, rank_num - 3), min(total, rank_num + 2)):
        name, d = sorted_all[i]
        pnl = ((d['capital'] - d['initial_capital']) / d['initial_capital']) * 100.0
        prefix = "👉 **[TOI]** " if name == HUMAN_NAME else ""
        e.add_field(name=f"#{i+1} {prefix}{name}", value=f"**{d['capital']:.2f}$** ({pnl:+.1f}%)", inline=False)
    await ctx.send(embed=e)


@tasks.loop(seconds=120)
async def watchdog():
    await bot.wait_until_ready()
    if not market_scanner.is_running():
        try:
            market_scanner.restart()
        except Exception:
            market_scanner.start()
    if not position_guardian.is_running():
        try:
            position_guardian.restart()
        except Exception:
            position_guardian.start()

@bot.event
async def on_ready():
    await load_portfolio()
    print(f"✅ Symbiosis Algorithm Trading {SCHEMA_VERSION} prêt ({len(paper_portfolio)} bots | {len(ASSETS)} marchés | Hybride 5M/15M).", flush=True)
    if not market_scanner.is_running():
        market_scanner.start()
    if not position_guardian.is_running():
        position_guardian.start()
    if not watchdog.is_running():
        watchdog.start()

if __name__ == '__main__':
    keep_alive()
    bot.run(TOKEN)
