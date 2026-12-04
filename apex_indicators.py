"""Nine technical indicators/features calculated from five-minute OHLCV bars."""
import numpy as np
import pandas as pd

INDICATOR_NAMES = [
    "EMA trend", "SMA trend", "RSI", "MACD", "VWAP",
    "Relative volume", "ATR", "Bollinger Bands", "ADX",
]

def calculate_indicators(frame: pd.DataFrame) -> pd.DataFrame:
    d = frame.copy().sort_values("t").reset_index(drop=True)
    c, h, low, vol = d["c"], d["h"], d["l"], d["v"]

    # 1. EMA trend
    d["ema9"] = c.ewm(span=9, adjust=False).mean()
    d["ema21"] = c.ewm(span=21, adjust=False).mean()

    # 2. SMA trend
    d["sma50"] = c.rolling(50, min_periods=30).mean()
    d["sma200"] = c.rolling(200, min_periods=100).mean()

    # 3. RSI
    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    d["rsi"] = 100 - 100 / (1 + rs)

    # 4. MACD
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    d["macd"] = macd
    d["macd_signal"] = macd.ewm(span=9, adjust=False).mean()
    d["macd_hist"] = d["macd"] - d["macd_signal"]

    # 5. Intraday VWAP, reset each regular-session calendar date
    typical = (h + low + c) / 3
    session_day = d["t"].dt.tz_convert("America/New_York").dt.date
    pv = typical * vol
    d["vwap"] = pv.groupby(session_day).cumsum() / vol.groupby(session_day).cumsum().replace(0, np.nan)

    # 6. Relative volume versus the same five-minute slot over prior sessions
    local = d["t"].dt.tz_convert("America/New_York")
    d["session_slot"] = local.dt.hour * 12 + local.dt.minute // 5
    d["session_day"] = session_day.astype(str)
    prior_volumes = []
    for idx, row in d.iterrows():
        prior = d.loc[
            (d.index < idx) &
            (d["session_slot"] == row["session_slot"]) &
            (d["session_day"] != row["session_day"]),
            "v",
        ].tail(20)
        prior_volumes.append(prior.mean() if len(prior) >= 3 else np.nan)
    d["slot_avg_volume"] = prior_volumes
    d["rvol"] = d["v"] / d["slot_avg_volume"].replace(0, np.nan)
    # Fallback until enough same-slot history exists
    fallback = d["v"].rolling(20, min_periods=10).mean()
    d["rvol"] = d["rvol"].fillna(d["v"] / fallback.replace(0, np.nan))

    # 7. ATR
    previous_close = c.shift(1)
    tr = pd.concat(
        [(h - low), (h - previous_close).abs(), (low - previous_close).abs()],
        axis=1,
    ).max(axis=1)
    d["atr"] = tr.rolling(14).mean()
    d["atr_pct"] = d["atr"] / c * 100

    # 8. Bollinger Bands and bandwidth
    mid = c.rolling(20).mean()
    std = c.rolling(20).std()
    d["bb_mid"] = mid
    d["bb_upper"] = mid + 2 * std
    d["bb_lower"] = mid - 2 * std
    d["bb_width_pct"] = (d["bb_upper"] - d["bb_lower"]) / mid * 100

    # 9. ADX
    up_move = h.diff()
    down_move = -low.diff()
    plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)
    atr_smooth = tr.ewm(alpha=1/14, adjust=False).mean()
    plus_di = 100 * plus_dm.ewm(alpha=1/14, adjust=False).mean() / atr_smooth.replace(0, np.nan)
    minus_di = 100 * minus_dm.ewm(alpha=1/14, adjust=False).mean() / atr_smooth.replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    d["plus_di"] = plus_di
    d["minus_di"] = minus_di
    d["adx"] = dx.ewm(alpha=1/14, adjust=False).mean()

    # Recent resistance/support exclude current bar to avoid look-ahead.
    d["resistance20"] = h.rolling(20).max().shift(1)
    d["support20"] = low.rolling(20).min().shift(1)
    d["resistance12"] = h.rolling(12).max().shift(1)
    return d
