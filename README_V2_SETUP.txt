APEX SCANNER V2 — SETUP GUIDE

SCOPE
- Universe is S&P 500 + Nasdaq-100, with duplicates removed.
- Nasdaq-100 is not the entire Nasdaq Composite.
- Scans completed five-minute bars during regular US market hours.
- Nine indicator families: EMA trend, SMA trend, RSI, MACD, VWAP, relative volume,
  ATR, Bollinger Bands, and ADX.
- The system sends research alerts only. It does not place trades or know what you own.

FILES TO UPLOAD
Upload these files into your existing GitHub repository root:
  apex_scanner.py
  apex_universe.py
  apex_data.py
  apex_indicators.py
  apex_history.py
  apex_alerts.py
  apex_config.py
  requirements.txt
  README_V2_SETUP.txt

Upload workflow files into .github/workflows/:
  apex_scanner_v2.yml
  apex_universe_v2.yml

KEEP V1
Do not delete or overwrite your V1 files or workflow. V2 has distinct filenames,
workflow names, state, and history files.

GITHUB SECRETS
Reuse the existing repository secrets:
  ALPACA_API_KEY
  ALPACA_SECRET_KEY
  TELEGRAM_BOT_TOKEN
  TELEGRAM_CHAT_ID

INSTALL / TEST
1. Upload the files to the correct folders.
2. Open GitHub Actions.
3. Run "Refresh Apex V2 Universe" manually once.
4. Confirm apex_v2_symbols.txt appears in the repository.
5. Run "Apex Scanner V2" manually during regular US market hours.
6. Inspect the run log and confirm a successful run.
7. Confirm Telegram alerts arrive when a setup qualifies.
8. Leave V1 unchanged while testing V2.

WHAT EACH FEATURE DOES
- Early setup: score threshold plus price within 1.5% of recent 20-bar resistance.
- Nine indicators: weighted score with a maximum of 100 points.
- Time estimate: median and interquartile range from historical completed breakout analogs
  with similar score, distance to resistance, and ATR. It remains unavailable until
  enough comparable examples have accumulated.
- Duplicate protection: per-symbol/status cooldown.
- Breakout confirmation: latest completed five-minute close above prior 20-bar resistance
  and score threshold.
- Failed breakout: a tracked pre-breakout signal that breaks above its stored resistance
  and then closes below it for consecutive completed bars.
- Potential exit: optional reference risk/target levels or weak setup score. These are
  review alerts only, not instructions or orders.
- Performance history: stores completed signal lifecycle outcomes, breakout timing,
  and maximum favourable/adverse movement after the signal.

OPTIONAL REFERENCE POSITION MONITOR
After the first successful run creates apex_v2_state.json, you may add a "positions"
object to that file, alongside "sent", "active_signals", and "last_run":

"positions": {
  "AAPL": {
    "risk": 190.00,
    "target": 215.00
  }
}

Those prices are only an example of the file format, not suggested levels. Use levels
from your own research. Remove a ticker from "positions" to stop monitoring it.
No orders are ever placed.

IMPORTANT LIMITATIONS
- No scanner can know that a breakout is going to happen or reliably predict its timing.
- Historical time estimates are descriptive analogs, not forecasts; they need a sufficiently
  large sample and can change as market conditions change.
- Historical outcomes begin accumulating after V2 is installed; there is no fabricated
  backtest or preloaded performance claim.
- Current relative volume compares the bar with the same five-minute time slot in prior
  sessions when enough data exists; it falls back to a rolling-volume comparison early on.
- Alpaca data access depends on your account and feed permissions. IEX may not represent
  all market volume. Verify bar timestamps and subscription entitlements.
- GitHub Actions cron can start late. Five-minute scheduling is best-effort, not guaranteed
  exact execution at each minute.
- The scan workflow needs permission to push commits to the repository. If branch protection
  blocks pushes, state/history persistence will fail and duplicate protection will be weaker.
- The first scanner run may not have enough historical bars for every indicator. Symbols
  without sufficient data are skipped.
