# PROJECT_STATUS

Last update: 2026-11-11 | Branch: `phase2-restart-persistence` (not merged into `main`)

## Done (this branch)
- Restart: saved signals are followed again (`restore_tracking`); order-dependent cache test fixed.
- Score out of 100 (READY 86+, WATCH 75-85, REJECT); risk defaults 0.25% / 3 losses / 1.5% a day.
- Final states TP_HIT / SL_HIT / CANCELLED / EXPIRED (old names still accepted).
- Profiles: strict (86+), active (80+), loose (60+, body-share strong confirmation).
- Fix: an unset READY_SCORE no longer overrides the profile threshold in the live bot.
- Backtest runner (`backtest_runner.py`) + downloaders: Binance (`fetch_binance_history.py`),
  Dukascopy gold (`fetch_dukascopy_history.py`, unstable from the user's network).
- Startup line now prints profile, score gate and risk limits.
- Screen line `WATCH (score N/100 ...)` for a setup that passed every rule and only missed the score gate (print-only, no sound).

- AI review pack: every entry signal is copied to the clipboard (termux-clipboard-set) and saved to
  `last_signal_review.txt` with a review request; `REVIEW_COPY=0` disables. No external AI service is called.

## Tests
- Quick suite: 188 passed. Full suite incl. slow backtest tests: 201 passed on the previous commit
  (this commit changed only `ict_alerts.py` startup text + one test; slow tests not re-run).

## Measured so far
- BTCUSDT, 180 days, active profile, spread 20 assumed: 17 trades, 65% wins, PF 3.34, +15.1R.
  Far below the 200-trade minimum: NOT evidence. Gold / indices not measured.

## Open issues
- No MT5 connection: prices come from free feeds (gold = Binance PAXG, offset +8 unverified).
- Spreads unknown for BTCUSD / US30; bot runs with ALLOW_UNKNOWN_COST=1 (signals marked COST UNVERIFIED).
- Dukascopy download for gold unfinished (503 / connection resets).
- `markets.json` specs incomplete (tick size/value, commission).
- Stop-hook warns about unpushed commits although the remote branch is up to date (false alarm).

## Next step
- Get the MT5 gold Bid at the same moment as the bot's feed price to compute `OFFSET_XAUUSD`,
  then finish the gold history download and backtest it.


## Forex upgrade (request of 2026-11-15) - staged
Backup: git tag `backup-before-forex-upgrade` is local only (tag push gets HTTP 403); the branch `phase2-restart-persistence` on GitHub at 023a3ca is the restore point.
- Stage 1 (done): symbols EURUSD (already present), GBPJPY (new, in the default list), JPYGBP (new, opt-in); pip size helper `markets.pip_size`; markets.json entries (all unverified, nothing assumed); news currencies.
- Cannot be done on Android: reading symbols/Bid/Ask/specs/server time from MT5 (the MetaTrader5 Python package is Windows only; `MT5Provider` stays a stub). The broker symbol name, spread and contract spec must be copied by hand from MT5 into markets.json. Prices come from Yahoo feeds.
- Stage 2 (planned, new `forex` profile, existing profiles untouched): H4/H1 bias, M15 primary closed-candle confirmation, M5 precision that never triggers alone; score 0-100 with the requested weights (15/15/15/10/10/15/10/5/5), bands 70/80/90; TP1 + TP2, pip distance, ATR volatility gate, spread gate.
- Stage 3 (planned): backtests per pair with out-of-sample, session breakdown, costs; needs M5 history files from the phone (this sandbox has no market-data access).

- Stage 2 (done): `forex` profile in selective.py (M15-primary confirmation, forex_score with the requested weights, bands 70/80/90, TP1/TP2, pips, ATR/volatility/liquidity gates, one active signal per symbol). Stage 3 (backtests per pair) still needs M5 history files.

## Tightened filtering (latest)
Notify 82+, WATCH 75-81 console only, counter-trend 90+ & strong confirm, MSS+displacement+FVG required,
net R:R >= 1.5 with spread margin 1.25, UTC killzones London 07-11 / NY 12-16. 245 tests pass. Not measured on live results yet.

- Every entry alert now ends with a pre-entry checklist (bot-verified items + items you check yourself). SK system profile: waiting for the user's rules.

## SCALP / SWING modes
Strict modes implemented (see README). 253 tests pass. Zones for swing come from H1 only (H4 FVG/OB not used); M3 is built from M1. Not measured on live results.

## DAX40 added (opt-in)
Seven markets configured; DAX40 broker symbol and specification still unverified (null). Test each market with analyze_now.py on the phone before enabling alerts. 259 tests pass.

## KENAN layout + VWAP/ADX/TP3 (stage 1 of the master upgrade)
Done: indicators.py (VWAP, ADX), TP3, KENAN layout, counter-trend gate 70. Not done yet: SQLite journal, named OB states, news stale/missing status, MT5 price validation, M5 listing check, backtests. 265 tests pass.

## Audit follow-up done
Notify 80, M15 confirmation mandatory (switch), news status + NEWS_STRICT, zone memory persisted, legacy doc fixed. 291 tests pass. Still open: SQLite journal, named OB states, MT5 price validation, M5 listing check, backtests (need M5 CSVs from the phone).

## Phase 2: six alert classes (done, 299 tests pass)
`alert_classes.py` (state machine, persistence, delivery), `selective.watch_observations`, `ict_alerts.track_setups`. Untested on live data; distinct sounds are vibration patterns plus spoken labels (no custom audio files). Next phases wait for approval: reversal tracker states, performance journal (MFE/MAE), scoring weights (needs real trades).

## Phase 3-4: reversal states + journal (done)
`reversal_tracker.py` (six states), `journal.py` + MFE/MAE in `tracker.py`. Still open: M5 listing gate, MT5 price validation (limited on Android), new scoring weights (needs real trades).

## M5 listing gate (checked, tested)
A scan waits ("waiting for the latest M5 candle to be listed") while the newest closed M5 candle is older than the last 5-minute boundary; feeds that stay stale are blocked by the STALE status. MT5 price validation is not possible on Android.

## Score 70 and H1 frame (done)
`MIN_NOTIFY_SCORE` default 70, `HTF_MODE` default h1m15 (all profiles except swing). To be judged only on real results.

## NY session engine, phase 1 (done, display only)
`ny_session.py` + `test_ny_session.py` (7 tests) + wiring in `ict_alerts.ny_view`. Next: market-state engine, IFVG/mitigation/OTE, RSI/MACD confirmation, performance reports by session, real backtests (needs M5 CSVs), then scoring weights. Tag `backup-before-ny-session` marks the state before this phase.

## Market state + IFVG + mitigation blocks, phase 2 (done, display only)
`market_state.py`, `structure.ifvgs`, `structure.mitigation_blocks`, `test_market_state.py` (5 tests) + wiring in `ict_alerts.state_view`. IFVG and mitigation blocks are not used by the entry decision yet. Tag `backup-before-market-state` marks the state before this phase.

## RSI / MACD, phase 3 (done, display only)
`indicators.rsi/macd/momentum_view`, shown in the KENAN signal. Tag `backup-before-rsi-macd`. Next: performance reports by session/market, then real backtests (no M5 CSVs yet: fetch_binance_history.py / fetch_dukascopy_history.py can create them on the phone).

## Reports by session / market / strategy, phase 4 (done)
`journal.py` (session_of, by-key report, auto-upgrade of old files), `tracker.py` writes session/profile/mode. Still open: real backtests (needs M5 CSVs, which the user must create on the phone), scoring weights after real trades.

## Deployment notes (done)
`DEPLOY_AR.md` (Termux steps, switches, reports). Startup now warns when the timezone database is missing (`pip install tzdata`). Per-market isolation: each market is scanned inside its own try/except in the main loop.

## Reversal state machine + arbitration + rejection log (done)
`reversal_machine.py`, `rejections.py`, `why.py`, `test_reversal_machine.py` (13 tests); `alert_classes.py` (suppressed setups end silently), `ict_alerts.py` (track_setups with arbitration, FINAL trail, rejection logging, defaults MAX_ACTIVE=1 / ALLOW_OPPOSITE=0), `selective.py` (ANALYSIS STAGES and HTF NOTE lines). Confirmation candle stays the closed M5 (user decision). Not measured on real results. Tag `backup-before-reversal-machine`.

## State flip + IFVG watch (done, analysis only)
`flip_ifvg.py`, `test_flip_ifvg.py` (9 tests), `alert_classes.EXTRA_CLASSES` (3 new alerts) and a persisted `meta` (flip cooldown). IFVG is not part of the FINAL signal decision. Tag `backup-before-ifvg-flip`.

## IFVG signal + decisions (done)
`flip_ifvg.py` (score, cost gate, FINAL layout, pending plans), `decisions.py`, `decide.py`, buttons in `alert_classes.deliver` and `ict_alerts.notify`, one open signal per market enforced through the signal store. IFVG is now part of the final decision (default on, `IFVG_SIGNALS=0` off) and is measured separately in the journal (profile `ifvg`). Not tested on live data: the Termux notification buttons run on the phone only. Tag `backup-before-ifvg-signal`.

- Structural Stop Loss for IFVG plans (Hard SL behind sweep/swing extreme + 0.5 ATR, Early Exit separate, entry at 50-75% depth, limit/market flag). 354 tests pass. Not yet measured on real trades.
- US mode: US100/US30 only reviewed in the New York open window (US_NY_WINDOW, US_MODE). 355 tests pass. Pattern filtering for the other two retracements is not done yet.
- US100/US30 removed from the default SYMBOLS (opt-in) at the user's request.
- US100/US30 back in default SYMBOLS, any hour; NY window gate is opt-in (US_MODE=1).
- Gold Asia-range breakout strategy added (asia_breakout.py, on by default, signals only; ASIA_BREAKOUT=0 turns off). 364 tests pass. Unmeasured: no backtest yet.
- Optional Twelve Data fallback for US100/US30 (TWELVEDATA_API_KEY). Unverified: symbol names and free-plan coverage/limits.
- Alerts are Arabic by default (ALERT_LANG=ar): titles, explanations, trade plan, buttons, tap-to-open full text. Terminal stage/report lines not translated yet.
- Periodic Arabic trades report (open / closed / per day, R and optional RISK_USD money). 379 tests pass.
- Termux screen Arabic fix: termfix.py shaping (needs pip install arabic-reshaper python-bidi), stage lines English. 383 tests pass. Shaping untested on a real phone.
- Default alert language is English again (Arabic opt-in with ALERT_LANG=ar); trades report has an English version. 384 tests pass.

## Entry-zones report + quality grade
Added `zones_report.py` (hook in `track_setups`, periodic report in the main loop, `ZONES_REPORT_MINUTES`), tests in `test_zones_report.py`. Full suite 387 passed. Not yet seen on a real phone.

## GBPUSD + USDJPY added
Default symbols, forex profile, news currencies, FX day start, markets.json specs (unverified). Tests updated. Not yet observed live.

## Stop Loss Engine module
`stop_engine.py` + `test_stop_engine.py` (20 tests). Not wired into live alerts yet (flip_ifvg.py keeps its own 0.5 ATR rule).

## Fib golden zone mandatory (forex/golden) + structural wide stop in selective
Suite 411 passed. Not measured on live results; expect fewer signals. Verify with `python journal.py profile` after ~2 weeks.

## Displacement engine (standalone)
`displacement_engine.py` + `test_displacement_engine.py` (13 tests). Not wired into ict_alerts.py; no Pine version (Python chosen).

## Displacement engine wired into the alerts
`displacement_alerts.py`, classes DISP_*, hook in `track_setups`. Alert-only, English. Not measured; not seen on a real phone.

## Skills as bot commands
`doctor.py`, `review.py`, lot line in displacement signals; tests in `test_skills_in_bot.py`. Not run on the real phone yet.

## ICT Session Scalper, SMC Prime, Order Flow Pulse
`session_alerts.py` + `test_session_alerts.py` (12 tests), classes SCALP_* / SMC_SIGNAL / PULSE_*, hook in `track_setups`. Alert-only, English; not measured; not seen on a real phone.

## Session detectors: persistence + tracker + range proxy
`session_tracker.py`, `session_state.json`, range proxy for feeds without volume, `review.py` section. Tests in `test_session_alerts.py` (15). Still not measured on real data / not seen on a real phone.


## Kenan Trader AI v2 (branch `kenan-v2`) — signals only, never executes trades
- Six markets, each independent: XAUUSD, NAS100 (US100), US30, BTCUSD, USDJPY, GBPUSD. H4/H1 = context, **M15 = the only entry timeframe**.
- Mandatory chain: HTF context → liquidity → sweep → CHoCH/MSS → displacement → FVG/OB → retest → closed M15 confirmation → room + R:R ≥ 1:2 → spread/news/session filters. Quality Score ≥ 80/100 (a missing mandatory condition is never compensated; it is not a win probability).
- Levels: SL behind the structural invalidation + ATR/spread buffer; TP1 = 1R (move to break-even by hand), TP2 = 2R. `session_engine.py` holds the per-market session table (DST aware).
- One active signal per market (`signal_store` + `signal_manager.py`; claims survive restarts; `bot.lock` stops a second copy of the bot).
- Telegram: full "KENAN TRADER AI" message for signals (`telegram_alerts.py`); preparatory alerts are sent silently and labelled "NOT an entry signal". `TELEGRAM_FORMAT=classic` keeps the old text.
- Specs/spread are entered by hand (`markets.json`, `set_spec.py`, `SPREAD_<SYMBOL>=...`): MT5 data is not available on Android. Data: Yahoo/Binance/Twelve Data.
- `python review.py [symbol|session|side|score]`: win rate, TP1/TP2 hit, SL rate, avg R, expectancy, PF, max drawdown, losing streak. Fewer than 30 trades = too early; forward testing only; no profit is guaranteed.
- `KENAN_V2=0` restores the old behaviour.

- Conflict check (`conflict_check.py`): an SMC Prime / Scalper / Pulse signal against the H1 trend or with an opposing entry zone on the way to TP1 is still shown but carries a "CONFLICT" warning; Pulse always carries the "estimate" note. Information only.

## Unified Trade Confirmation Engine (`unified_engine.py`, signals only)
- The ONLY place that issues CONFIRMED BUY / CONFIRMED SELL. Hierarchy: Level 1 SMC Prime = structure & direction (35), Level 2 ICT Session Scalper = liquidity & entry timing (35), Level 3 Order Flow Pulse = momentum (30, built from candle volume/range, NOT real order flow).
- Order of decision: any direction conflict = NO TRADE whatever the score; the six mandatory conditions (liquidity sweep, CHoCH/MSS, displacement, FVG/OB, retest, closed M15 confirmation) come from the main SELECTIVE chain and are never replaced by points; then Level 1, 2, 3 must each confirm; then score >= 80 (weight x 3 objective checks per module; counts conditions, not a win probability). Each module may answer WAIT.
- Only closed candles (a vote on an unfinished candle is refused), fresh votes (SMC 3 h, Scalper 2 h, Pulse 1 h, main 6 h) and a non-lagging data feed count.
- ONE confirmation per main signal id, kept across restarts (`unified_state.json`). It is valid `UNIFIED_VALID_MIN` minutes (default 90), then EXPIRED; it is CANCELLED when a full M15 candle closes beyond its invalidation level or a module turns against it.
- The main SELECTIVE chain and the three modules no longer alert with a tone by themselves: the main chain shows as a CANDIDATE (screen only) and the modules as silent information. `UNIFIED=0` restores the old behaviour; `UNIFIED_QUIET_MODULES=0` gives the module tones back.
- Run: the bot does it by itself (`ICT-Alerts`). Board: `python unified_board.py`. Default risk text 0.5% (`RISK_PERCENT`).
- Seven markets: XAUUSD, US100, US30, BTCUSD, GBPUSD, USDJPY, EURUSD. No backtest or forward test has been done: no success rate is claimed.
- Fibonacci (50-79% golden zone of the latest M15 leg) is a condition of the unified confirmation: all three modules must have their entry inside it. It may be WAIVED only on a strong confirmation: every module check passed (score 100), H4 and H1 both agree, main chain score 90+ and R:R >= 1:2; the alert then says "Fibonacci: WAIVED ...". A conflict or a missing mandatory condition is never waived. FIB_GATE=0 switches the condition off, FIB_WAIVER=0 switches the waiver off, FIB_LO / FIB_HI change the zone.

- Order Flow Pulse, ICT Session Scalper and SMC Prime keep their own notification, tone and vibration (voice: SMC Prime only). The alert says the final CONFIRMED BUY / SELL comes only from the unified engine. UNIFIED_QUIET_MODULES=1 makes them silent information.

## GOLD STRICT profile (`gold_strict.py`, opt-in, XAUUSD only, signals only)
- Off by default. `GOLD_STRICT=1` adds, to the unified confirmation of XAUUSD: Jordan-time kill zones (London 10:00-13:00, New York 16:00-19:00), limit-entry levels at 50% and 61.8% of the setup's FVG, the structural stop (never tightened; wider than `GOLD_MAX_SL_PIPS`=15 pips = no signal), R:R to TP2 of at least 1:`GOLD_MIN_RR` (5), lot = balance x `GOLD_RISK_PCT` (1.0%) / (pips x 10), TP1 1:2 (close half by hand, stop to break-even), TP2 1:5 for the rest.
- It cannot remove drawdown and promises no win rate. The bot never closes, moves or places an order: partial close and break-even are suggestions you carry out in MT5.

- The main SELECTIVE signal keeps its own notification and tone again (`MAIN_ALERT=1`, default); the unified CONFIRMED BUY / SELL (three modules + analysis 80/100) comes on top of it. `MAIN_ALERT=0` makes the main signal a silent candidate again.

- Alerts no longer tell you to use a limit order: the entry level is shown as a level only (how you enter in MT5 is up to you). The trackers still simulate a fill when price reaches the level.

- Phase 1 of the MASTER DIRECTIVE (done, tested: 560 passed): shadow score with directive weights running beside the live score (no effect on alerts); `unified_board.py` now lists every market, "not computed" vs a real score, why WAIT, data freshness. Not done yet: gate of H1 trend for module alerts, volatility/spread engine, correlation engine, unified signal lifecycle, weekly/monthly reports, backtest costs and walk-forward. No live results measured yet.

- Phase 2 of the MASTER DIRECTIVE (done, tested): H1 gate in `unified_engine.decide` for module votes (`HTF_MODULE_GATE`, default on); explains cases like a GBPUSD SHORT against an upward H1. Not live-measured. Next: volatility/spread engine, correlation engine.

- Phases 3-7 of the MASTER DIRECTIVE (done, tests 596 passed): volatility engine, correlation engine (assumed pairs), unified lifecycle, journal day/week/month/compare + recommendations (suggest only), board results, backtest costs + out-of-sample + walk-forward. NOT done: real order flow and MT5 live data (impossible on Android), measured live performance, correlation measured from live data, weights switch (shadow only), historical/demo run on real data (needs phone data and time).

- Merged design (tests 607 passed): threshold 85 live, SETUP band (watch only), ACTIVE_BE state, 60-min cooldown, single scoring function + third (design) weight set in the shadow, IFVG Fibonacci evaluation. Not done: automatic break-even detection from TP1 (manual marker only), liquidity-room scoring data, live measurement, switching live scoring to the shadow weights.

- Fix (tests 611 passed): US100 / NAS100 were two keys in the unified state (main chain NAS100, modules US100), so the index could never be confirmed; every unified function now maps names to one canonical market, old state files are merged on load, the correlation engine treats NAS100 as US100. Found from the phone board output; not yet re-measured live.

- One-trade merge (tests pass): module alerts reworded as analysis (tones kept), SETUP alert kept (once per main signal, no entry, no tracking). Not live-measured.

- Late-scan fix (tests 619 passed): the "confirmation candle is too old" rule now has a guarded window (price checks), `CONFIRM_MAX_AGE_BARS`; rotating `bot_debug.log`. Pulse stays an alert + vote, Scalper stays level 2 (user decision). Not live-measured; the rate of lost signals before/after is unknown.

- Daily loss circuit breaker (signals only) + Pine Script visual backtest added (tests 628 passed). Pine file not compiled on TradingView by me. Next: three new strategies (SuperTrend/StochRSI trend continuation, volume breakout, VWAP mean reversion) as SHADOW modules first.

- Three extra strategies added as SHADOW modules (tests 639 passed): Smart Trend Continuation, Volume Breakout, VWAP Mean Reversion; logged only, no alerts. Not done: outcome tracking for them, promotion rules, live measurement, Pine Script for the other two, news filter additions beyond the existing ones.

- ICT concept features added as SHADOW (tests 648 passed): daily bias, FVG fill % / strength, OB freshness / strength, breaker, FVG+OB overlap, sweep quality, logged to concepts_shadow.jsonl. Correction to the earlier analysis: breaker zones already existed in structure.py (not traded). Not done: candle patterns and FVG "types" (source unreadable), before/after backtest of the concepts, any effect on the unified score. Backup tag backup-before-ict-concepts-2dec exists locally (push 403).

- Promotion step 1 (tests 655 passed; the user asked for "promote" without picking an option, the safest reading was taken): strategy analysis alerts (not entry), outcome tracking for shadow setups, concept line in the unified alert and board. Confirmation rules/score unchanged. No outcome data yet: nothing is proven.

## Unified Signal Confirmation (done)
H4/H1/M15 agreement, Fibonacci leg-direction hard block, pending-setup invalidation, new alert labels, decision trace log, 12 scenario tests (669 tests pass). Not measured live. Backup tag `backup-before-unified-confirm-2dec` is local only (push returns 403).

## Master Direction Engine (done)
Central direction state, one-active-signal-per-market block (incl. opposite signals), [STRATEGY CONFLICT] notice, central decision log, confirmed alert with H4/H1/M15 lines and signal time. 682 tests pass. Not measured live; Order Flow Pulse remains a candle estimate.

## Dry-run validation tooling (done, live run pending)
`validation_report.py` + counters (`duplicates_blocked`, `module_alerts_downgraded`) + `main_id` in the decision log. The live run itself needs the phone: the cloud sandbox has no market feed.

## Strict signal validation (done)
Sweep mandatory everywhere, strict 420 s freshness (late-scan window opt-in), unified threshold 80, net R:R >= 2 after spread, MAIN CHAIN SIGNAL downgraded to analysis. 695 tests pass. Local backup tag `backup-before-strict-validation-3dec` (tag push is blocked here). Effect on signal frequency not measured: expect fewer confirmations.

## Order Flow Pulse authority (done)
Pulse = activity analysis + supporting evidence. 704 tests pass. Local backup tag `backup-before-pulse-authority-4dec` (push blocked). Effect on live behaviour not measured.

## Adaptive learning engine (done, collecting data)
Recording, regimes, bounded factors, out-of-sample validation, versions, audit, rollback, quality bands, report. Mode OBSERVE. 724 tests pass. The journal has only a handful of closed trades: nothing can be learned or claimed until ~30 closed signals per key exist. Local backup tag `backup-before-adaptive-7dec` (push blocked).

## US30 SMC vs unified disagreement (explained, diagnostics added)
Root cause: no main-chain signal existed, so the trace printed the main chain's defaults. Intentional difference (SMC = setup zone being approached; unified = full chain). Added structured diagnostic report, stored main-chain WAIT status, honest SMC label. 735 tests pass. Local backup tag `backup-before-diagnostic-7dec`.

- CRT (Candle Range Theory) added as the 4th SHADOW strategy inside `trend_strategies.py` (no new engine): H4 range candle swept and closed back inside, first closed M15 confirmation, stop behind the sweep, TP1 1R, TP2 opposite end of the range. Logged/tracked/analysis-only like the other three. Tests 742 passed. Not measured on real results; promotion needs 30+ resolved outcomes (`python trend_strategies.py`).

- VP (Volume Profile value-area return to POC) added as the 5th SHADOW strategy in `trend_strategies.py`; candle volume only (approximate), no volume = no verdict. Not measured on real results.

- CRT and VP analysis alerts now have their own classes (`CRT_ANALYSIS`, `VP_ANALYSIS`): high-priority notification, own vibration pattern, notification sound, Telegram, Arabic text; no spoken voice (SMC Prime only). Still analysis only, tests 749 passed.

- CRT and VP merged into the unified view as INFORMATION ONLY: one line 'Extra strategies (analysis, not in the score): CRT SELL aligned | VP BUY AGAINST' in the UNIFIED CONFIRMED alert, the market watch and the diagnostics (`trend_strategies.latest_ideas` / `ideas_line`; CRT idea valid 2 h, VP 1 h, vetoed ideas never shown). They do not change the score, the confirmation or any veto; promotion needs 30+ resolved outcomes.

- CRT and VP own notifications/tones/Telegram MUTED by default (user request): they are still computed, logged, tracked and shown as the 'Extra strategies' info line in the unified alert/watch/diagnostics. `CRT_VP_ALERTS=1` brings the separate alerts back. All other alerts, tones and notifications unchanged. Tests 751 passed.

- CRT and VP own notifications, tones and Telegram are ON again (user request, 12 Dec). `CRT_VP_ALERTS=0` mutes them; the 'Extra strategies' info line stays either way. Analysis only, never an entry.

- Plain 'ICT SMC (manage)' notifications CANCELLED (user request, 12 Dec): market WATCH updates, STRATEGY CONFLICT / NO TRADE notice, daily-guard notice and plain unified cancel/warning lines are now screen-only (no phone notification, tone or Telegram). Kept: UNIFIED CONFIRMED, SETUP, REVERSAL WARNING / TRADE + / RESULT styled messages, SMC Prime / module / CRT / VP alerts and voice. `MANAGE_NOTIFY=1` restores them. Tests 752 passed.

- Android app, step 1 (free path: Chaquopy + GitHub Actions, no store): `alert_backend.py` lets an app register ONE callback that receives every notification / tone / vibration / spoken label / ENTER-WAIT-IGNORE buttons instead of the termux-* commands. Without an app nothing changes (Termux still used). A failing callback falls back to Termux. Not built yet: Kotlin project, foreground service, UI, APK build workflow. Cannot be compiled or tested here (no Android SDK, no network).

- Android app step 2 WRITTEN, NOT COMPILED (no Android SDK / network here): `android/` Kotlin project (AGP 8.5.2, Kotlin 1.9.24, Chaquopy 16.0.0 MIT, Python 3.12, minSdk 24): ON/OFF screen + settings (symbols, Telegram, Twelve Data key, language), foreground service in its own process running the unchanged bot (`ict_alerts.supervise()`), native notifications with the same tone/vibration/voice via `alert_backend`, ENTER/WAIT/IGNORE buttons (records only), feed of the latest alerts. `.github/workflows/android.yml` builds a debug APK free (artifact `KenanTraderAI-debug-apk`). Python side verified here by running the bot files from a copied folder with the callback backend. First CI build may need version fixes (Chaquopy/AGP compatibility was not verified).

- Android APK: GitHub Actions build succeeded on kenan-v2 (arm64-v8a only; Chaquopy 16.0.0 / Python 3.12 has no 32-bit build). First failed run was the armeabi-v7a ABI. App behaviour on a real phone NOT tested yet.

- Android notifications show the trade plan: `alert_backend.summary()` builds 'XAUUSD SELL | Entry a - b | SL x | TP1 y | TP2 z' from the real alert text (only fields that exist; module/watch alerts are prefixed 'ANALYSIS, not an entry'), shown as the collapsed notification line with the full text when expanded. Tests 759 passed.

- Android app UI redesigned (dark green cards, bottom navigation Home / Signals / Settings, market cards with last price and 24 h change, notifications feed with the Entry/SL/TP line, own launcher icon). Inspired by the style of a reference app the user showed, with our own name/logo; NO copied branding and NO invented statistics: the performance card shows only the bot's own journal numbers and says 'sample too small' below 30 trades (`app_snapshot.py`, written by the bot each scan). Tests 762 passed. Compiled by GitHub Actions only.

- Entry plan + observing-only quality checks (13 Dec, approved): the UNIFIED CONFIRMED alert now has an ENTRY PLAN block (`entry_plan.py`): entry window, chase limit (CHASE_ATR default 0.5 ATR AND net R:R still >= MIN_NET_RR), risk distance, net R:R at the reference and at the chase limit, management steps; market order by hand, no pending orders. Shadow checks (never block): entry in the wrong half of the leg, ABNORMAL regime, fewer than two level strategies agreeing; counted by `python validation_report.py` as 'Extra quality checks'. Already existing and unchanged: news block (NEWS_BLOCK default on with SELECTIVE), killzones/session gate, sweep, strict 420 s freshness. Chase as a separate shadow check was skipped: the 420 s freshness already covers it. Decide after ~2 weeks which shadow checks become mandatory; nothing is claimed about win rate. Tests 770 passed.

- Android UI v2 (13 Dec): header with avatar, four tabs (Home, Trades, Chart, Settings), chart page with the bot's real last 96 closed M15 closes per market (`app_snapshot` 'series'), artifact renamed to `KenanTrader`. No VIP / office / AI tabs and no invented statistics. Built by GitHub Actions only; not seen on a phone yet.

- Android UI v3 (13 Dec): five tabs (Home, Trades, Chart, Office, Settings). Home has the measured performance card and a real 'last 7 days' card from the journal; Office has a lot-size calculator (balance, risk %, entry, stop and the broker's value per 1.00 per lot: all typed by the user, nothing assumed), a pre-trade checklist and the fixed rules. NOT added on purpose: VIP (no paid service), an AI chat (needs a paid API key and a server) and any invented success numbers. Tests 771 passed.

- Android UI v4 (13 Dec): appearance settings (4 colour themes: dark green / night blue / gold / light; 3 corner styles: round / medium / sharp), saved on the phone; the Telegram fields were removed from the app settings (the app is the notification channel; Termux still supports Telegram). Kept: symbols, optional Twelve Data key, alert language, battery setting. Built by GitHub Actions only.

## Protocol grade layer (13 Dec)
- Added `protocol_grading.py` (Amman kill zones, Asian range / PDH / PDL sweeps, premium-discount with 45–55% block, grade A+/B/REJECT, risk by grade halved after a loss, 2-loss breaker, 1:2 / 1:4 / runner ladder) + `test_protocol_grading.py` (11 tests). Hooked into `unified_engine` (alert block + counters) and `ict_alerts` (context per scan); `validation_report.py` prints the counts.
- Default observing only; `PROTOCOL_ENFORCE=1` enforces. 782 tests pass. Not yet measured on real signals; needs ~2 weeks of observation. `gold_strict.py` (opt-in) is unchanged and independent.
- Agreement counter (13 Dec): `trend_strategies.agreement` + line in the confirmed alert; Smart Trend / Volume Breakout / VWAP ideas now also feed `latest_ideas` (information only). 783 tests pass.
- App (13 Dec): confirmed-trade chime + channel, grade / agreement in the notification and Trades card. 785 tests pass; Kotlin verified by GitHub Actions only.
- App trades tab (13 Dec): Open / Closed chips from the unified state + journal (app_snapshot.record_trades); confirmed signals store grade and agreement. 786 tests pass.
- App home card + trade details (13 Dec): app_snapshot.protocol_status / record_protocol, alert text stored per active signal. 787 tests pass.
- M15+M5 confirmation flags + analyst 4/4 view in the protocol block (13 Dec). 788 tests pass.
- Office tab (14 Dec): lot calculator removed from the app; support/contact card and improved checklist added (Kotlin; verified by GitHub Actions only). Python unchanged.
- Merged verdict card + chart entry/SL/TP lines in the app (14 Dec). Python tests pass; Kotlin verified by Actions.
- 14 Dec: protocol kill zone became a secondary item (Grade B outside), ladder 1:2/1:3.5/1:5, removed unreachable 1:4 item, trade card with copyable numbers and Arabic reasons. 789 tests pass.
- 14 Dec: ladder_tracker.py (live TP1/TP2/TP3/SL/BE per confirmed signal on closed M5, notifications, app states, validation counters). Journal unchanged. 796 tests pass.
- 14 Dec: H1/H4/D1 candle-close cache (ict_alerts), 0-100 weighted confluence score in the protocol block (observing). 799 tests pass.
- 14 Dec full audit: 799 tests, compile, end-to-end drill (alert -> stored plan -> ladder TP1/TP2 -> app payload) all pass; a protocol REJECT is now labelled 'would reject (observing)' in the notification and card instead of 'Grade REJECT'.
- 15 Dec: Chart tab draws M15 candlesticks (last 60) with Entry/SL/TP lines; 'open chart' button on open trade cards.
- 15 Dec: 'مهارات التداول' card in the Office tab (review, analyst 4/4, health). 802 tests.
- 15 Dec: decision matrix 0-100 replaces the vote-weighted score as the decision (SCORE_MODEL=legacy to revert; legacy_score recorded); Kalman / VWAP bands / RVOL / absorption added to indicators.py (observed). Fixed: protocol evaluate now reads the real stored main layout (leg, parts under 'setup'). 812 tests.

## 15 Dec - indicators_quant.py (stage 1)
New standalone module + 10 tests; full suite 822 passed. Not used by unified_engine.py yet: stage 2 (integration, third 0-100 matrix, alert text) waits for the owner's confirmation and decisions on the matrix/stop conflicts.

## 15 Dec - stage 2: quant matrix integrated (831 tests pass)
selective.py stores `qx` (indicators_quant.signal_view); unified_engine default score model `quant`; alert lines in unified / telegram_alerts / flip_ifvg. Unmeasured: compare `legacy_score` with real results. Stop multiplier not changed.

## 15 Dec - stop buffer 0.25 x ATR (833 tests pass)
stop_engine.atr_mult default 0.25; revert with STOP_ATR_MULT=legacy. Not measured on real trades yet.

## 15 Dec - app: MT5 / TradingView buttons in the Chart tab (CI build verifies it compiles)

## 16 Dec - matrix reachability fix (833 tests pass)
Cause of "no CONFIRMED": max realistic score fell near 80. Fix above. If still nothing after a day, send the alert reasons ("matrix parts: ...") from `python unified_engine.py` / the logs.

## 16 Dec - fetch retries + replay finding (836 tests pass)
fetch_json retries network drops. BTC 30-day replay: 0 selective signals (gates, not the matrix). Next: replay the IFVG / displacement engines on the same file; fix failing feeds (US100 / US30 / XAUUSD on Yahoo).

## 17 Dec - chart_structure.py (843 tests pass)
New module + 7 tests, wired into signal_view / matrix extra / alert line. The first directive items that already existed were not duplicated (spread 15%, lot size, Action Plan, Kalman, absorption).

## 17 Dec - trader skill integration (846 tests pass)
Only one real gap existed (IFVG stop 0.5 vs project 0.25 ATR): unified. Pulse / correlation guard tests added. Historical example check only possible on the BTC file (0 selective signals, nothing to compare for other markets).

## 18 Dec - feed lag allowance for Yahoo futures (851 tests pass)
Cause of "no US100 / US30 signals": 10-minute Yahoo futures delay vs strict freshness gates. Fixed with feed_lag_sec + a visible warning in the alert. Not measured live: wait for the first US session and check validation_report.

## 18 Dec - opportunity lifecycle (860 tests pass)
opportunities.py + hooks in ict_alerts (alert_classes loop, IFVG loop, unified confirm, check_active sync) + "الفرص" tab in MainActivity. Not tested on a phone.

## Counter-H1 path + lifecycle hardening
Added `strategy_skills.py`, counter-H1 CONFIRMED in `unified_engine._decide`, dead-cycle gate, broker-suffix normalisation, app tags (مع/عكس H1, score, ARMED).
Not tested on live data or a phone; no performance claim. Full suite 872 tests.

## 20 Dec 2026 - deterministic upgrade
- Audit log `opportunity_audit.jsonl` (env OPP_AUDIT_FILE): codes TTL_EXPIRED, NO_CONFIRM_CANDLE, LOW_SCORE, COUNTER_H1_GATED, INVALIDATION_MISMATCH, MARKET_CLOSED, DUPLICATE_SUPPRESSED (also LOW_RR, NEWS_BLOCK, ...). The app shows the same codes on the opportunity cards.
- Adaptive cadence (`opportunities.fast_markets` / `scan_due`): 300 s idle, 60 s for markets with WATCH/ARMED or a near-trigger score (FAST_MAX=4, FAST_HOLD_S=1800, FAST_NEAR_SCORE=60), closed markets never fast.
- `strategy_skills.py`: fvg_scan (CE, IFVG), session_label, structure_view (BOS/CHoCH/MSS), classical_view (S/R, trendline/channel, false breakout), rsi_state, practical_rr (floor 1.5), confluence_verdict (aligned 75, counter 85/90 + warning), ai_input_package.
- News: `extras.fetch_news_combined` = Investing.com (cache, 8 s timeout) + the old JSON calendar; either one failing leaves the other. NOT VERIFIED against the live Investing page (not reachable from the build sandbox); set INVESTING_TZ_OFFSET_H if the page clock is not UTC.
- Test: `test_correlator_replay.py`. Full suite: 915 passed.
- Not done / unverified: nothing measured on live data or a phone; the ai_input_package is built but the existing rule-based `ai_review` still produces the verdict (not yet fed by the package); the unified engine's own R:R floor stays 2.0 (the 1.5 floor is in confluence_verdict only).

## 20 Dec 2026 (evening) - follow-ups
- AI button: `ai_review.for_signal` now merges the skills package (RSI, structure, FVG, false breakout, session) from the closed confirmation candles (`unified_engine.CONFIRM_BARS`, set by ict_alerts). New card fields `ai_status` (local / limited / no_data) and `ai_pack`; the app shows them and says "AI: N/A" with a reason when a card has no data. No key, no network.
- One R:R floor: `strategy_skills.min_rr()` = `MIN_NET_RR` (default 2.0) = `unified_engine.min_net_rr()`. Set MIN_NET_RR=1.5 to lower both together.
- Investing layer: `python extras.py investing-diag saved_page.html` (honours INVESTING_TZ_OFFSET_H) reports rows / parsed / layout_changed; a changed layout falls back to the backup calendar. Still unverified against the live page.
- Smoke test on synthetic candles (XAUUSD M5, BTCUSD M15) and a tracked-files check for secrets / runtime files. No live feed exists in the build sandbox, so this is NOT a live-data test.

## 20 Dec 2026 (night) - backtest and export
- `backtest_runner.py`: steps with no fresh confirmation candle (M15 for BTCUSD / GBPJPY, by the candle's real close stamp vs cfg.max_signal_age) are counted as `waiting_confirmation`, not as rejections. Weekend policy `--weekend skip|mark|allow` (default skip) for non-crypto; `--allow-weekend-crypto` (default on) keeps BTCUSD 24/7. Spreads: `--spread` > `--spread-xau/-btc/-fx` > declared default assumptions (xau 0.26, btc 20, fx 0.00012, JPY 0.012); the report prints value and source. The report also states the engine ("selective only; the unified engine is NOT replayed", it needs live votes of the three strategies) and the share of each rejection reason.
- `export_candles.py`: `--days/--weeks/--tf` (Binance 1000-candle pages; Yahoo 30-day windows, clamped to 60 days for 5m/15m and 730 for 1h; local cache in candles_cache/, only closed candles) and `--from-mt5 FILE... --tz-offset N` (normalizes symbol, timeframe and broker clock). Network paths are tested with fake feeds only; not run against the real providers from the build sandbox.
- Tests: `test_backtest_upgrade.py` (10). Full suite 932 passed.

## 20 Dec 2026 (late) - "IFVG CONFIRMED but open is empty"
- Cause: the IFVG CONFIRMED notification is an ANALYSIS alert (class IFVG_CONFIRMED, shown as ARMED); only [UNIFIED CONFIRMED] creates an entry in Trades > open. Its tap opened an empty list.
- Fix: the notification payload now carries `tab` and `target`. A real UNIFIED CONFIRMED opens Trades > open on that trade (framed, blinks once); an analysis alert (IFVG / SETUP / WATCH / ANALYSIS) opens Trades > opportunities. The screen re-reads the snapshot at once (and on ENTER / WAIT / IGNORE via a local broadcast).
- `unified_engine._final_gate`: before a CONFIRMED is listed or notified it re-checks confluence (75 / counter-H1 85-90), the R:R floor, NEWS_NOW (set by ict_alerts from the calendar), fresh data and the stop / early exit / target sides; a refusal keeps it out of open and writes the code (LOW_SCORE, COUNTER_H1_GATED, LOW_RR, NEWS_BLOCK, FEED_LATE, INVALIDATION_MISMATCH) to opportunity_audit.jsonl.
- The support e-mail in the app is unchanged (omarabufodeh19@gmail.com); it is not the address given in the request.

## 20 Dec 2026 (night 2) - candle quality, spread guard, counter-trend, audit categories
- `selective.confirm_candle_quality`: rejects a doji / indecision confirmation candle (body < CONFIRM_MIN_BODY 0.25 of the range) and an extreme tail against the trade (> CONFIRM_MAX_COUNTER_WICK 0.5). `selective.spread_vs_invalidation`: spread may not exceed MAX_SPREAD_RISK_FRAC (0.15) of the stop distance (code SPREAD_TOO_WIDE). 0 switches each off. These change what the main chain accepts: NOT measured on a long sample yet; re-run the backtest on a larger file before trusting the effect.
- Counter-H1 CONFIRMED now also needs a NAMED liquidity target (room < 99, >= 2.0x the stop) and R:R to TP2 >= 2.0 (`COUNTER_MIN_RR`), plus the existing warning.
- Final gate also checks the reported strategy votes (SMC / Scalper must be CONFIRMED; a conflicting Pulse stops a counter-H1 entry).
- `opportunity_audit.jsonl` rows carry `category`: TIME_MARKET (MARKET_CLOSED, WAITING_CONFIRMATION_CANDLE, TTL_EXPIRED, FEED_LATE, NEWS_BLOCK), TECHNICAL (LOW_RR, INVALIDATION_MISMATCH, LOW_SCORE, COUNTER_H1_GATED, NO_CONFIRM_CANDLE, SPREAD_TOO_WIDE, MODULES ...), HOUSEKEEPING (DUPLICATE_SUPPRESSED). "Too old confirmation candle" is now WAITING_CONFIRMATION_CANDLE; NO_CONFIRM_CANDLE means a bad candle.

## 20 Dec 2026 (night 3) - backtest warm-up
- The 20.5% "not enough closed H4 candles" in the BTCUSD 30-day backtest was the TEST's warm-up (H4 needs 40 candles = 6.7 days), not the strategy. `backtest_runner.replay` now skips that warm-up automatically (`auto_warmup`, reported as "Warm-up: the first N M5 bars are skipped").
- First run with the candle-quality rules (BTCUSD, 30 days): 1 signal (was 2). The doji rule (body < 25% of the range) is now the top first-reason (21.6% of rejections) and the extreme tail 5.9%: it is a parameter (CONFIRM_MIN_BODY) that has NOT been tuned or validated; 1-2 trades prove nothing.

## 21 Dec 2026 - data stamp and price sanity
- Finding: the price on the home market cards was the last CLOSED M15 close (up to 15-30 min old) stamped with the scan time, so it looked live. Feeds: BTCUSD = Binance klines; XAUUSD = Yahoo GC=F with a Binance PAXGUSDT stand-in (tokenized gold, 24/7, NOT spot); downloads are cached in memory (45 s for M5/M15, once per closed candle for H1+). `selective.data_status` only called data STALE after about 20 minutes.
- New `data_integrity.py`: per market and scan, a stamp {status live | cache | stale | closed | missing, source, newest candle time, age} and the checks STALE_DATA (newest candle older than 2 x M5 + the provider's known lag; DATA_MAX_AGE_S), PRICE_JUMP (vs the previous live price; per-class limit; DATA_MAX_JUMP_PCT), PRICE_OUT_OF_RANGE. A stand-in symbol adds a warning. A closed market is "closed", not stale.
- Used by: the snapshot (`prices[market].feed`; the price is now the newest M5 close), the app (home cards and trade / opportunity cards show live / cache / stale with source and time), every alert text ("Data: LIVE | source | candle HH:MM UTC"), the unified final gate (FEED_LATE) and `notify` (an entry alert on stale / implausible data is sent as information, without ENTER buttons).
- Not verified: the real feeds (no network from the build sandbox); the jump limits against live data (conservative guesses); no cross-source comparison of PAXG vs spot gold (only the previous live price is compared).

## 21 Dec 2026 (afternoon) - one vote evaluator inside UNIFIED CONFIRMED
- New `vote_evaluator.py`: SMC Prime, ICT Session Scalper (levels) and Order Flow Pulse (ESTIMATE, support only) are inputs of ONE evaluator that returns `votes_for`, `votes_against`, `conflicts`, plus the independent evidence families that stand. ANALYSIS / ESTIMATE cards (IFVG / SETUP / WATCH, Pulse alone) are never promoted: the result says so in `promotion`.
- One wave counts once: FVG / CE / OB / IFVG / displacement are ONE `imbalance` family; two modules whose zones come from the same wave (same Fibonacci leg or entries within 30% of the stop distance) count their zone once (legacy score skips the duplicate zone points; `VOTE_DEDUPE_SCORE=0` restores the old arithmetic; the default quant score model is untouched).
- Stricter on conflict: counter-H1 or an H1/H4 opposition needs 7 of 8 families (`VOTE_MIN_FAMILIES_COUNTER`) and is ENFORCED (reason "independent evidence ...", audit code LOW_CONFLUENCE). Aligned entries need 6 (`VOTE_MIN_FAMILIES`) but this is only OBSERVED and shown as "[observing]" unless `VOTE_FAMILIES_ENFORCE=1`. The five mandatory facts still apply first.
- Wiring: `unified_engine._decide` (summary, `d["decision"][m]["votes"]`, open trade record), `opportunities.note_decision` (audit line with the votes, `votes` on WATCH / ARMED cards), `app_snapshot` rows, Android cards (votes for / against / families, `LOW_CONFLUENCE` label). M5/M15 confirmation and the FSM are unchanged.
- Not measured: the effect on live signal counts, and whether 6 / 7 families are the right numbers (guesses; tune from `opportunity_audit.jsonl`). Kotlin not compiled locally: CI checks it.

## 21 Dec 2026 (evening) - tracking directive: review interface, session stats, gate matrix
- Audit result: continuous tracking, the opportunity lifecycle (one id per idea, intermediate events never become trades), the unified gate (SMC Prime = Level 1 veto, stale/news/spread/counter-trend/duplicate rules, audit log) and the adaptive learning (out-of-sample check, versions, auto rollback) already existed. Added only the gaps:
- `market_review.py`: structured Claude review request (`build`, closed candles only, 7 required sections, important events only via `worth_reviewing`), `parse` checks the JSON answer, `apply` can only add warnings / a CAUTION note. The gate never imports it (tested). No network call, no key: the user pastes the prompt into Claude.
- `adaptive_learning_engine`: sessions stored on each signal, `per_session()` stats in `report()`, `rollback_to(version)` (manual, audited, versions never edited). Small samples still change no weight (ADAPTIVE_MIN_N).
- `test_gate_matrix.py` (14 tests): SMC veto, direction conflict, stale data, news block, counter-trend, spread, confirmation candle, session filter, duplicate, no promotion of ANALYSIS / ESTIMATE, review validator, review cannot change a decision.
- Decision kept as is: ICT Session Scalper stays a required Level 2 vote (earlier user decision); the new text called it a weighting factor only. Pulse is weighting only. Tell me if the Scalper should become weighting only.
- Not done: no automatic call to Claude (free plan, key removed); adaptive learning has no closed live signals yet, so no factor is active.

## 22 Dec 2026 - ICT Session Scalper becomes a context weight (not a level)
- `unified_engine.py`: SMC Prime is the only level with a veto. The Scalper (`SCALPER_ROLE=context`, default; `required` restores the old Level 2 veto) is removed from the module score and from the direction-conflict test, and adds POINTS to the score of EVERY model, including the default quant one (the quant matrix itself ignores votes, so the points are added on top of its total):
  - ABSENT: 0 points, no refusal. IGNORED (its own H1 stamp against it): 0 points.
  - SUPPORT (same side): +`SCALPER_BONUS` (8) x session factor x (its own checks passed / 3).
  - CONTRARY (opposite side): -`SCALPER_PENALTY` (15) x session factor x (0.5 + 0.5 x checks passed / 3). It costs points, it does not veto: a strong idea still confirms.
  - Session factor (ESTIMATES, not statistically tuned): London / New York 1.0, Asia 0.6, off-session or no clock 0.5, London/NY overlap x1.2, BTCUSD always 1.0.
- Guards: a bonus can never lift a score over the confirmation bar (75, or 85/90 counter-H1) it did not reach alone, and never over a quant veto cap (VWAP sigma, range). The mandatory conditions, SMC Prime, NEWS_BLOCK, stale data, spread / net R:R, counter-H1 thresholds and the final gate are untouched. The Scalper's Fibonacci check no longer counts either.
- Audit / UI: `opportunity_audit.jsonl` writes `SCALPER_ABSENT / SCALPER_CONTRARY / SCALPER_IGNORED` (category CONTEXT, once per change); cards and open trades carry `votes.scalper` {state, points, factor}; the app shows "Scalper (ترجيح فقط)". `vote_evaluator` lists an opposing Scalper under votes_against with role "context" and no conflict.
- Effect on the quant model: with Scalper absent the score is exactly the quant matrix. Not measured: the effect on real signal counts, and whether 8 / 15 / 0.6 / 0.5 / 1.2 are right (guesses; tune from the audit and the adaptive per-session report).
- Kotlin not compiled locally: CI checks it.
- Final checks (22 Dec 2026): `test_scalper_final.py` (46 tests: points applied once per decision and not accumulated by repeats / card refreshes, bar boundaries 75 / 85 / 90 over 7 quant variants including the VWAP veto, every session factor and the BTCUSD exception, old records without `votes.scalper`). py_compile OK, full suite 1036 passed. Android APK build of commit `0ce1177` on GitHub Actions: SUCCESS (run 51024114353). No local APK build is possible in the sandbox (no SDK, hosts blocked), so CI is the only build check. Not verified: the app on the phone, live behaviour, and the estimated session factors / 8 / 15 points.

## 23 Dec 2026 - XAUUSD trial system (nothing in the trading rules changed)
- **Test isolation:** `conftest.py` now points EVERY runtime file (opportunity audit, app snapshot, signal store, results, caches, trial journal ...) to a temporary folder, and a session guard compares the project's runtime files before / after the whole run and fails the session if one changed ("RUNTIME FILES TOUCHED BY THE TESTS"). The old tests had been appending to the real `opportunity_audit.jsonl`. Existing logs were not deleted or reset; a copy is in `runtime_backup_*/` (git-ignored).
- **`trial_journal.py` -> `xauusd_trial.jsonl`:** one append-only record stream per opportunity id (the card key): OPEN, STAGE (WATCH / ARMED / CONFIRMED / INVALIDATED / EXPIRED), NOTE (refusal reason), CONFIRMED (entry, stop, target, score vs threshold, SMC Prime / Scalper points / Pulse states, news, spread, data status, H4 / H1, session, price basis), CLOSE, RESULT (R). Hooks: `ict_alerts.py` calls `set_source` + `follow` after the data check and `sync` after the opportunity bookkeeping; only XAUUSD is journaled (`TRIAL_SYMBOL`, `TRIAL_JOURNAL=0` turns it off).
- **Restart safety:** the file is replayed on start; sync and results are idempotent (one RESULT per opportunity, ever). The virtual trade is followed from the journal itself on CLOSED M5 candles opened after the confirmation, stop first; neither stop nor target within `TRIAL_MAX_HOURS` (72) = `timeout`, no R (not a loss). The existing signal store + `restore_tracking` keep following the live signal as before.
- **Price basis:** every event stores which source really served the candles (Yahoo `XAUUSD=X` spot, PAXG stand-in, GC=F futures) and `mt5_price: false`. The report keeps the bases separate and warns when a stand-in was used. No result is built on MT5 prices.
- **`python trial_report.py [--day YYYY-MM-DD | --all] [--json]`:** observed / WATCH / ARMED / CONFIRMED / INVALIDATED / EXPIRED, rejection reasons, blocked duplicates (from the audit), per session, per module state (SMC Prime, Scalper, Pulse), R stats, open trades listed (never losses). Win rate, profit factor, expectancy and drawdown are NOT computed below `TRIAL_MIN_TRADES` (30): the report says "insufficient sample".
- Run only gold: `SYMBOLS=XAUUSD python ict_alerts.py` (in the app: the symbols setting). Weights, the 75 threshold, counter-trend bars, SMC veto, news / stale / spread gates and the unified conditions are untouched. Alerts only: there is no order code anywhere.

## Institutional decision gate (Dec 23, 2026) - alerts only, branch kenan-v2
- **IFVG HOLD**: a closed confirmation candle inside an IFVG is no longer shown as CONFIRMED / SIGNAL when the prior liquidity sweep is missing (`NO_SWEEP`) or H1 and the M15 structure both run against the trade (`HARD_CONFLICT`). The card is `IFVG_HOLD` (stage WATCH, not an entry) and the code is written to `opportunity_audit.jsonl` (category TECHNICAL). Existing IFVG_SIGNAL / gate rules are unchanged otherwise.
- **Vote tally (display only)**: `votes.tally` such as `2/3 - SMC+ICT` shows how many of SMC / ICT Scalper / Pulse agree. It never blocks or allows an entry: SMC Prime stays the absolute veto, Scalper stays a points-only context vote, Pulse weighting only.
- **Counter-H1 tag**: IFVG alerts against H1 start with `⚠ عكس H1 - مخاطرة مخفّفة | غير مؤكد (n/4)` (n = confluence items done).
- **App**: the opportunities tab shows two groups - "UNIFIED CONFIRMED (ready for manual review)" then the preparatory cards; the tally line and labels for NO_SWEEP / HARD_CONFLICT were added. Kotlin is compiled only by GitHub Actions (not verified locally).
- Tests: `test_institutional_gate.py` (SMC veto, no sweep, hard conflict, stale data, counter-trend, doji / wide spread, tally); older IFVG fixtures without a sweep switch the hold rule off.
- Unverified: live behaviour on the phone, effect on the number of signals.

## Selective Strategy Expansion (branch feature/selective-strategy-expansion, NOT merged, NOT pushed) - alerts only
Goal: fewer, better UNIFIED CONFIRMED. **`ADDONS_MODE=off` is the default: nothing runs and every result is identical to kenan-v2 (52ee449).** `observe` computes the regime and the add-on engines, writes `evidence_ledger.jsonl` and an audit line when enforce would have blocked; `enforce` holds a CONFIRMED back (WAIT) after all existing gates.
- `regime_classifier.py`: TRENDING / RANGING / BREAKOUT / HIGH_VOLATILITY / TRANSITIONAL / UNCLEAR from ADX + efficiency ratio + structure + ATR (class parameters for forex / gold / index / crypto); refuses (UNCLEAR) with too few candles, bad data quality or stale candles; logs reasons and data quality; never a signal.
- `strategy_engines.py`: Wyckoff (spring / upthrust / SOS / SOW / LPS / LPSY, COMPLETE vs PROBABLE vs FAILED), Volume Profile (POC / VAH / VAL / HVN / LVN; forex tick volume = unavailable unless `VP_ALLOW_TICK_VOLUME=1`), VWAP (session VWAP and deviation reuse `indicators.py`; anchored VWAP from the last confirmed swing), Breakout & Retest (a breakout alone is only BREAKOUT_UNCONFIRMED), Momentum (RSI divergence reuses `indicators_quant`, MACD histogram, shift, exhaustion = caution), Ichimoku (cloud shifted 26 bars with no future data), Volatility (non-directional). An unavailable engine is neutral.
- `strategy_selector.py`: regime -> engines consulted and extra independent evidence groups needed (TRENDING 1, RANGING 1, BREAKOUT 1, HIGH_VOLATILITY 2, TRANSITIONAL 2, UNCLEAR blocks). Correlated engines (Wyckoff SOS/SOW + breakout) are one group. Two opposing groups block (ADDON_OPPOSED). Codes: REGIME_UNCLEAR, ADDON_OPPOSED, ADDON_EVIDENCE_LOW, ADDON_NO_DATA (neutral).
- `evidence_ledger.py`: one record per (market, side, bar, regime) with source, timeframe, formation time and independent groups (FVG / IFVG / OB = one group); restart-safe, no repeats.
- `addons.py`: entry point; hook `unified_engine._addons_block` after every existing guard; SMC Prime veto, NEWS_BLOCK, STALE_DATA, Spread Guard, counter-H1 thresholds and all weights are untouched.
- `addon_evaluation.py`: expectancy, profit factor, drawdown, costs, walk-forward (out-of-sample only), per engine / market / session / regime grouping, promotion verdict needing an adequate sample (`ADDON_MIN_TRADES`, default 30). It changes no weight.
- `addons_market_report.py`: per-market availability of every engine (`--synthetic` = plumbing check on invented candles only).
- Tests: `test_addons.py` (38). Estimates in the thresholds are NOT tuned on results. **No backtest or walk-forward on real data was run (the build environment has no market feed): the new layer is NOT proven better than the baseline.**

## Smart Market Availability Engine (branch feature/market-availability, NOT merged / NOT pushed) - alerts only
- `market_availability.py`: one calendar PER class (forex, gold, US index, DAX, crypto) computed from public rules for any year (Easter, "third Monday", observed-day rules), own daylight-saving rules for New York and Frankfurt (no tzdata, the phone clock is irrelevant). States: OPEN, CLOSED, HOLIDAY, EARLY_CLOSE (the last hour before an early close: no new entries), PRE_MARKET, POST_MARKET, DATA_UNAVAILABLE, STALE_DATA, UNKNOWN (never guessed open). Crypto = 24/7 by calendar, data health still applies.
- US indices follow the feed in use: `^` cash feed = 09:30-16:00 New York + NYSE holidays; `=F` futures feed (US100 / US30 now: NQ=F, YM=F) = Globex hours (Sunday 18:00 - Friday 17:00 New York, 17:00-18:00 break, early halts). DAX = Xetra 09:00-17:30 Frankfurt + Xetra holidays. Gold = weekly close Friday 17:00 New York, daily break 17:00-18:00. Override per symbol: `CALENDAR_PROFILE_<MARKET>=cash|futures`.
- The calendars are CONSERVATIVE estimates of usual hours, not a broker feed. Broker-specific days go in `market_calendar.json` (`MARKET_CALENDAR_FILE`; entries: date, markets (symbol / FOREX / GOLD / US_INDEX / DAX / CRYPTO / *), state HOLIDAY / CLOSED / EARLY_CLOSE (+ close_local HH:MM) / OPEN, reason). `python market_availability.py --verify [--year Y]` lists every holiday and checks the rules and the overrides (invalid entries are ignored and reported).
- Guard in front of the final decision (`unified_engine._market_block`): a market that is not OPEN never reaches CONFIRMED whatever the votes / score; a fresh PAXG stand-in does not open gold. Audit code `MARKET_CLOSED` (`MARKET_UNKNOWN`). The old weekend gate stays. `MARKET_HOURS_GATE=0` switches the new gate off.
- Scan loop (`ict_alerts.availability_cycle`): closed markets are not scanned and give no analysis alert; open ones are ordered by their latest opportunity score (no forced signal). One message per state change (`market_status.json`, restart-safe). The MARKET STATUS block is in the app snapshot and the app's status card.
- FSM: new `MARKET_CLOSED` (calendar) and `MARKET_SUSPENDED` (stale / no data, CONFIRMED entries only), both separate from INVALIDATED; a confirmed entry loses its validity (`expires`) and the reason is logged. A reopened market starts a NEW row.
- Tests: `test_market_availability.py` (29). Not verified: broker-specific days (Christmas Eve / New Year's Eve early closes are an estimate: 13:00 New York), the effect on the phone, the Kotlin status card (compiled only by GitHub Actions).

## Trial branch `feature/btc-intensive-monitoring` (phases A-H + pre-trial hardening) - NOT committed / NOT pushed / NOT merged - alerts only
- Base `3ebb8c7`; `main` and `kenan-v2` untouched. Alerts Only: no `order_send` / `OrderSend` in any Python file; SMC Prime veto, mandatory conditions, weights and thresholds unchanged.
- Defaults, all enforce modes CLOSED: `FEED_GUARD_MODE=observe`, `PERF_GATE=observe`, `TARGET_ENGINE=observe`, `MTF_CONFLICT=observe`, `ADAPTIVE_MODE=observe` (proposals only, no auto-activation), `ADDONS_MODE=off`, `BTC_INTENSIVE=on` (cadence + log only, no signals).
- News protection is LIVE: `NEWS_STRICT=auto` (strict for forex / gold / US indices / DAX, BTC `warn`). A calendar that cannot be fetched blocks CONFIRMED on strict markets (`NEWS_DATA_UNRELIABLE`).
- BTCUSDT (Binance) is not MT5 BTCUSD: no automatic conversion (manual `offsets.json` only).
- Hardening done: TP_DYNAMIC below `MIN_NET_RR` rejected (original TP kept); `candle_quality` de-duplicated + safe feed log rotation (rename, no deletion); damaged-log tolerant readers (`safe_io.py`). Tests: `test_hardening.py`.
- LEGACY WARNING: `ICT_SMC_AutoTrader.mq5` is an old MT5 Expert Advisor that places Limit orders (`CTrade.BuyLimit/SellLimit`). It is unmodified, NOT part of the Python / APK run, and must not be run on a live account.
- Not verified: behaviour on real feeds / the phone (7-day Termux trial pending), Kotlin side (compiled only by GitHub Actions). Estimated R is approximate; no improvement is proven.

## Phase 1 clean-up (branch `feature/confirm-cleanup`, from kenan-v2, NOT committed) - no behaviour change
- Done: `unified_engine` docstring said "min 80"; it now says 75 (the code was already 75). README states the current thresholds in one place.
- Measured duplicates (`test_indicator_consistency.py`, 7 tests): RSI x3 identical; simple ATR x3 identical; four ATR definitions overall (Wilder / simple / structure / displacement) are different on purpose-or-history; VWAP value is shared but the session anchor differs between the main chain (`indicators.session_start`) and the quant matrix (`indicators_quant.session_start`) for forex, gold and US indices.
- NOT done, needs a decision: unify the VWAP anchor and the ATR definition (changes scores and the +-2 sigma veto, so it must be measured on history first). Intermarket (DXY / VIX / US10Y) waits for you to verify the free sources on the phone.

- Added `vwap_anchor_compare.py` (+ `test_vwap_anchor_compare.py`, 5 tests on INVENTED candles): measurement of the two VWAP anchors on real CSV candles. **It has NOT been run on real data** (no market data in the build environment): the decision to unify the anchors waits for your run of it on the phone.

## Confirmation diagnostics (branch `feature/confirmation-diagnostics`, from `feature/confirm-cleanup`) - read only
- Root cause of "ARMED stuck, no live signal, 0/0": the ARMED card comes from a zone alert; CONFIRMED needs a live main-chain signal. 0/0 was a default (counts are computed only when a main signal exists). The diagnostics could not tell FAIL from DATA UNAVAILABLE (`checks={}` on early exits) and the WAIT status was not recorded for single-profile scans / was overwritten by the last profile.
- New `confirmation_diagnostics.py` (PASS / FAIL / PENDING / DATA UNAVAILABLE per condition), `record_main_status` keeps the closest profile + per-profile map, `ict_alerts` records the single-profile WAIT, `vote_evaluator.compact` gives `None` instead of 0/0 when not evaluated, `opportunities.note_decision` stores `diag` on WATCH / ARMED cards, `unified_board.py` lists markets that only have a status, Kotlin card shows the list. Tests: `test_confirmation_diagnostics.py` (15).
- Not changed: `selective.py`, any condition / threshold / weight / veto. Displacement stays DATA UNAVAILABLE while the chain waits (it is only reported with a live signal). Not verified: the Kotlin edit (GitHub Actions only), real BTC state on the phone.

## Kenan Fusion programme (branch `feature/kenan-fusion`, from kenan-v2) - phases A-B done
**A. Architecture audit (verified in code, nothing rebuilt):**
| Requested engine | What already exists (reuse) | Gap |
|---|---|---|
| Trend | `structure.structure_events/current_trend`, `indicators.ema/adx`, `selective` trends dict, `regime_classifier`, `market_state` | the 10-state taxonomy and the 4-vote rule -> **B `trend_intelligence.py` (done)** |
| Support / resistance | `chart_structure.liquidity_levels` (clusters, EQH/EQL), `structure` PDH/PDL/PWH/PWL, `protocol_grading.asian_range`, `strategy_engines.volume_profile_view` | a 0-100 strength score with touches / rejections / freshness / consumption |
| Liquidity sweep | `structure.find_sweeps`, `protocol_grading.detect_liquidity_sweep`, `displacement_engine` (sweep + reclaim) | the 5-state machine (APPROACH / TAKEN / RECLAIM_PENDING / CONFIRMED / FAILED) |
| Volume | `strategy_engines.volume_source/volume_profile_view`, RVOL in `indicators`/`indicators_quant`, `chart_structure.absorption_view` | a reliability label per source (real / tick / none) shown as UNVERIFIED |
| Buy/sell pressure | RSI, MACD, ADX in `indicators`, `strategy_engines.momentum_view`, stochastic in `trend_strategies` | the 0-100 pressure scores with correlation grouping |
| Evidence fusion | `evidence_ledger` (groups correlated evidence), `addons.py` (observe), `unified_engine` | extend the ledger schema (do not add a second one) |
| Alert manager / lifecycle | `opportunities.py` (FSM, duplicate protection, restart restore), `unified_engine.format_alert` | the requested state names and the single merged message |
| Android | `MainActivity.kt` tabs (alerts / open / closed / opps), `app_snapshot.json` | dashboards fed from the engines (needs APK build to verify) |
- Already duplicated and left alone (measured earlier): VWAP session anchor, four ATR definitions.
- **B. `trend_intelligence.py` + `test_trend_intelligence.py` (12 tests, invented candles):** H4 main / H1 medium / M15 entry confirmation / M5 early watch only. Four price-derived votes per time frame (structure, swing sequence, EMA stack, +DI/-DI; 3 of 4 needed, counted as one family), ADX for strength only. UNVERIFIED on too few or stale candles. EMA200 only with 200 candles. M5 can never change the state. On 20 invented mean-reverting ranges it gave RANGING 16 times and never a STRONG state. **Not wired into the decision yet** (wiring happens in the fusion phase G) and not measured on real candles.
- Remaining: C S/R strength, D liquidity states, E volume reliability, F pressure, G fusion, H alert manager, I Android dashboard, J-M testing / deploy / APK / Termux trial.
- **C. `sr_strength.py`** (8 tests): merges swing clusters, PDH/PDL/PWH/PWL/Asia, FVG/OB and reliable-volume POC/VAH/VAL into ONE zone per price area; 0-100 score (rejections, quality, independent source groups, time-frame weight, freshness, room in ATR); VERY_STRONG / STRONG / MEDIUM / WEAK / BROKEN / CONSUMED / UNVERIFIED. Bug found and fixed while testing: a support was being called BROKEN when price simply moved up from it.
- **D. `liquidity_state.py`** (12 tests): APPROACH / RECLAIM_PENDING / TAKEN / SWEEP_CONFIRMED / SWEEP_FAILED; confirmation needs real overrun + reclaim close + rejection + displacement + CHoCH/MSS against the sweep (no switch to relax it); levels built from candles before the candidate candle.
- **E. `volume_intelligence.py`** (9 tests): VERIFIED_SOURCE / PROXY / UNVERIFIED; Binance volume is labelled "not the MT5 broker volume"; forex tick volume is UNVERIFIED; delta is a candle-direction proxy and `delta_real` is always UNVERIFIED; volume never confirms alone.
- **F. `pressure_engine.py`** (10 tests): buy / sell pressure 0-100 from five independent families (oscillators, EMA+MACD, DMI/ADX, volume, VWAP) so correlated indicators are not added up; bias labels incl. CONFLICT; RSI divergence; UNVERIFIED with fewer than 3 families. A MACD histogram was first used for the trend side and was noise in a steady trend: the MACD line is used instead.
- All of B-F are analysis-only, tested on INVENTED candles, **not wired into the decision and not measured on real candles**. Next: G fusion (extend `evidence_ledger`), H alert manager, I Android dashboard.
