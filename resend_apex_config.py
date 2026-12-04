"""Central configuration for Apex Scanner V2."""
import os

ALPACA_DATA_URL = os.getenv("ALPACA_DATA_URL", "https://data.alpaca.markets").rstrip("/")
ALPACA_FEED = os.getenv("ALPACA_FEED", "iex")
TIMEFRAME = "5Min"
LOOKBACK_DAYS = int(os.getenv("LOOKBACK_DAYS", "30"))
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "100"))

# Universe and signal thresholds
MIN_PRICE = float(os.getenv("MIN_PRICE", "5"))
MIN_BAR_DOLLAR_VOLUME = float(os.getenv("MIN_BAR_DOLLAR_VOLUME", "250000"))
PREBREAKOUT_SCORE = int(os.getenv("PREBREAKOUT_SCORE", "68"))
CONFIRMED_SCORE = int(os.getenv("CONFIRMED_SCORE", "76"))
FAILED_BREAKOUT_BARS = int(os.getenv("FAILED_BREAKOUT_BARS", "3"))
ALERT_COOLDOWN_MINUTES = int(os.getenv("ALERT_COOLDOWN_MINUTES", "60"))

# Research / historical outcome settings
OUTCOME_HORIZON_BARS = int(os.getenv("OUTCOME_HORIZON_BARS", "78"))  # 6.5 market hours
HISTORICAL_MIN_MATCHES = int(os.getenv("HISTORICAL_MIN_MATCHES", "8"))
HISTORY_FILE = "apex_v2_history.csv"
STATE_FILE = "apex_v2_state.json"
UNIVERSE_FILE = "apex_v2_symbols.txt"

# Telegram and Alpaca credentials are supplied as GitHub Actions secrets.
ALPACA_API_KEY = os.getenv("ALPACA_API_KEY", "")
ALPACA_SECRET_KEY = os.getenv("ALPACA_SECRET_KEY", "")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
