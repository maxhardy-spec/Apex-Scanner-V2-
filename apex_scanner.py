"""Apex Scanner V2 main loop. Generates alerts only; it does not trade."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import pandas as pd

from apex_config import (
    MIN_PRICE, MIN_BAR_DOLLAR_VOLUME, PREBREAKOUT_SCORE, CONFIRMED_SCORE,
    ALERT_COOLDOWN_MINUTES,
)
from apex_data import fetch_bars
from apex_indicators import calculate_indicators
from apex_alerts import send_telegram
from apex_history import (
    load_state, save_state, load_history, estimate_time_to_breakout,
    register_signal, update_active_signals, performance_summary,
)

NY = ZoneInfo("America/New_York")

def score_latest(symbol, frame, market_context):
    if len(frame) < 210:
        return None
    d = calculate_indicators(frame)
    row = d.iloc[-1]
    prev = d.iloc[-2]
    needed = ["ema9", "ema21", "sma50", "rsi", "macd", "macd_signal",
              "vwap", "rvol", "atr", "bb_width_pct", "adx", "resistance20"]
    if any(pd.isna(row[k]) for k in needed):
        return None
    price = float(row["c"])
    if price < MIN_PRICE or price * float(row["v"]) < MIN_BAR_DOLLAR_VOLUME:
        return None

    resistance = float(row["resistance20"])
    distance_pct = max(0.0, (resistance - price) / price * 100)
    score, reasons = 0, []

    # Nine indicator families, weighted to 100 points.
    # 1 EMA trend (15)
    if price > row["ema9"] > row["ema21"]:
        score += 15; reasons.append("EMA trend aligned")
    elif price > row["ema21"]:
        score += 8; reasons.append("price above EMA21")

    # 2 SMA trend (10)
    if price > row["sma50"]:
        score += 7; reasons.append("above SMA50")
    if pd.notna(row["sma200"]) and price > row["sma200"]:
        score += 3; reasons.append("above SMA200")

    # 3 RSI (10)
    rsi = float(row["rsi"])
    if 55 <= rsi <= 68:
        score += 10; reasons.append(f"RSI constructive ({rsi:.1f})")
    elif 50 <= rsi < 55:
        score += 5; reasons.append(f"RSI improving ({rsi:.1f})")
    elif 68 < rsi <= 74:
        score += 4; reasons.append(f"RSI strong but extended ({rsi:.1f})")

    # 4 MACD (10)
    if row["macd"] > row["macd_signal"] and row["macd_hist"] > prev["macd_hist"]:
        score += 10; reasons.append("MACD bullish and improving")
    elif row["macd"] > row["macd_signal"]:
        score += 6; reasons.append("MACD above signal")

    # 5 VWAP (10)
    if price > row["vwap"]:
        score += 10; reasons.append("above session VWAP")

    # 6 Relative volume (15)
    rvol = float(row["rvol"])
    if rvol >= 2:
        score += 15; reasons.append(f"relative volume {rvol:.2f}x")
    elif rvol >= 1.5:
        score += 11; reasons.append(f"relative volume {rvol:.2f}x")
    elif rvol >= 1.2:
        score += 7; reasons.append(f"relative volume {rvol:.2f}x")

    # 7 ATR / volatility quality (8)
    atr_pct = float(row["atr"]) / price * 100
    if 0.4 <= atr_pct <= 3.5:
        score += 8; reasons.append(f"ATR volatility in preferred band ({atr_pct:.2f}%)")
    elif atr_pct <= 5:
        score += 4; reasons.append(f"elevated ATR ({atr_pct:.2f}%)")

    # 8 Bollinger bandwidth / squeeze (10)
    width = float(row["bb_width_pct"])
    recent_width = d["bb_width_pct"].tail(30).dropna()
    if len(recent_width) >= 10 and width <= recent_width.quantile(0.30):
        score += 10; reasons.append("Bollinger bandwidth squeeze")
    elif len(recent_width) >= 10 and width <= recent_width.median():
        score += 5; reasons.append("Bollinger bandwidth contracting")

    # 9 ADX directional strength (7)
    adx = float(row["adx"])
    if adx >= 20 and row["plus_di"] > row["minus_di"]:
        score += 7; reasons.append(f"ADX confirms positive directional strength ({adx:.1f})")
    elif row["plus_di"] > row["minus_di"]:
        score += 3; reasons.append("positive directional movement")

    # Market regime adjustment, capped within 0..100.
    if market_context.get("SPY_above_vwap"):
        score += 2
    if market_context.get("QQQ_above_vwap"):
        score += 2
    score = min(100, score)

    confirmed = price > resistance and score >= CONFIRMED_SCORE
    prebreakout = 0 <= distance_pct <= 1.5 and score >= PREBREAKOUT_SCORE and not confirmed
    status = "CONFIRMED BREAKOUT" if confirmed else ("PRE-BREAKOUT WATCH" if prebreakout else None)

    return {
        "symbol": symbol, "price": price, "score": int(score), "status": status,
        "rsi": rsi, "rvol": rvol, "atr_pct": atr_pct, "distance_pct": distance_pct,
        "resistance": resistance, "vwap": float(row["vwap"]),
        "bar_time": row["t"].isoformat(), "reasons": reasons,
        "adx": adx, "bb_width_pct": width,
    }

def in_regular_session():
    now = datetime.now(timezone.utc).astimezone(NY)
    if now.weekday() >= 5:
        return False
    start = now.replace(hour=9, minute=30, second=0, microsecond=0)
    end = now.replace(hour=16, minute=0, second=0, microsecond=0)
    return start <= now <= end

def should_send(state, key):
    sent = state.setdefault("sent", {})
    prior = sent.get(key)
    if not prior:
        return True
    try:
        then = datetime.fromisoformat(prior)
        now = datetime.now(timezone.utc)
        return (now - then).total_seconds() >= ALERT_COOLDOWN_MINUTES * 60
    except ValueError:
        return True

def send_setup_alert(state, result, history):
    key = f'{result["symbol"]}:{result["status"]}'
    if not should_send(state, key):
        return
    estimate = estimate_time_to_breakout(
        history, result["score"], result["distance_pct"], result["atr_pct"]
    )
    if estimate and estimate["median_minutes"] is not None:
        timing = (
            f'Historical analog estimate: median {estimate["median_minutes"]} min '
            f'(middle 50%: {estimate["range_minutes"][0]}–{estimate["range_minutes"][1]} min; '
            f'{estimate["matches"]} matches)'
        )
    elif estimate:
        timing = f'Historical timing: only {estimate["matches"]} comparable completed cases; insufficient sample'
    else:
        timing = "Historical timing: not available yet; insufficient completed history"

    why = "\n".join(f"• {item}" for item in result["reasons"][:9])
    msg = (
        f'{"🚨" if "CONFIRMED" in result["status"] else "👀"} APEX V2 — {result["status"]}\n'
        f'{result["symbol"]} | ${result["price"]:.2f} | Score {result["score"]}/100\n'
        f'RSI {result["rsi"]:.1f} | RVOL {result["rvol"]:.2f}x | '
        f'ADX {result["adx"]:.1f} | ATR {result["atr_pct"]:.2f}%\n'
        f'Resistance: ${result["resistance"]:.2f} | Distance: {result["distance_pct"]:.2f}%\n'
        f'{timing}\n\nSignals:\n{why}\n\n'
        "Research alert only. Not a prediction, personalized recommendation, or trade instruction."
    )
    send_telegram(msg)
    state["sent"][key] = datetime.now(timezone.utc).isoformat()

def send_failed_alert(state, symbol, result, resistance):
    key = f"FAILED:{symbol}:{result['bar_time'][:16]}"
    if not should_send(state, key):
        return
    send_telegram(
        f"⚠️ APEX V2 — FAILED-BREAKOUT WARNING\n{symbol}\n"
        f"Price: ${result['price']:.2f} | Prior resistance: ${resistance:.2f}\n"
        "Price has fallen back below the breakout level for consecutive completed bars. "
        "Review the setup; this is not an automatic sell signal."
    )
    state["sent"][key] = datetime.now(timezone.utc).isoformat()

def monitor_reference_positions(state, results):
    """Optional user-entered reference levels; no order execution."""
    for symbol, position in state.get("positions", {}).items():
        result = results.get(symbol)
        if not result:
            continue
        risk = position.get("risk")
        target = position.get("target")
        note = None
        if risk is not None and result["price"] <= float(risk):
            note = f"Price reached the reference risk level ${float(risk):.2f}"
        elif target is not None and result["price"] >= float(target):
            note = f"Price reached the reference target level ${float(target):.2f}"
        elif result["score"] < 38:
            note = f"Setup momentum weakened (score {result['score']}/100)"
        if note:
            key = f"EXIT_REVIEW:{symbol}:{note}"
            if should_send(state, key):
                send_telegram(
                    f"⚠️ APEX V2 — POTENTIAL EXIT REVIEW\n{symbol} at ${result['price']:.2f}\n"
                    f"{note}\nReview your own plan. No order has been placed."
                )
                state["sent"][key] = datetime.now(timezone.utc).isoformat()

def main():
    if not in_regular_session():
        print("Outside regular US market hours; scan skipped.")
        return

    symbols_path = "apex_v2_symbols.txt"
    try:
        symbols = sorted(set(
            line.strip().upper()
            for line in open(symbols_path, encoding="utf-8")
            if line.strip()
        ))
    except FileNotFoundError:
        raise RuntimeError("Missing apex_v2_symbols.txt. Run Refresh Apex V2 Universe first.")

    symbols = sorted(set(symbols) | {"SPY", "QQQ"})
    print(f"Fetching five-minute bars for {len(symbols)} symbols.")
    bars = fetch_bars(symbols)

    market_context = {}
    for etf in ("SPY", "QQQ"):
        if etf in bars and len(bars[etf]) >= 210:
            m = calculate_indicators(bars[etf]).iloc[-1]
            market_context[f"{etf}_above_vwap"] = bool(m["c"] > m["vwap"])

    state = load_state()
    history = load_history()
    results = {}
    for symbol, frame in bars.items():
        try:
            result = score_latest(symbol, frame, market_context)
            if result:
                results[symbol] = result
        except Exception as exc:
            print(f"{symbol}: indicator/score error: {exc}")

    # Update tracked signal lifecycles first, then register new setups.
    prior_active = dict(state.get("active_signals", {}))
    updated_history = update_active_signals(state, results)
    for signal_id, old in prior_active.items():
        if signal_id not in state.get("active_signals", {}) and old.get("status") == "FAILED":
            symbol = old["symbol"]
            if symbol in results:
                send_failed_alert(state, symbol, results[symbol], old.get("resistance", 0))

    for result in results.values():
        if result["status"]:
            send_setup_alert(state, result, updated_history)
            if result["status"] == "PRE-BREAKOUT WATCH":
                sid = register_signal(state, result)
                state["active_signals"][sid]["resistance"] = result["resistance"]

    monitor_reference_positions(state, results)
    state["last_run"] = datetime.now(timezone.utc).isoformat()
    save_state(state)
    print(f"Finished. Bars: {len(bars)}; scored symbols: {len(results)}; active signals: {len(state.get('active_signals', {}))}")
    print(performance_summary(updated_history))

if __name__ == "__main__":
    main()
