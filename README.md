# Crypto Pump Hunter — multi-bot signal system

A deployable starter repository for eight independent Railway services:
seven market-analysis bots plus a Master Brain that combines their scores and sends Telegram alerts.

**Safety default:** signal-only. This project does not place, amend, or cancel exchange orders.

## Architecture

- `wyckoff`: accumulation / spring / breakout structure
- `volume`: relative volume and volume acceleration
- `momentum`: ADX, RSI, ROC and directional momentum
- `volatility`: ATR expansion and parabolic extension
- `intelligence`: funding, open interest (when supported), market-wide context
- `vob`: volumetric order blocks, fair value gaps, premium/discount zone, delta + CVD and CVD divergences (port of the Pine indicator *VOB 5m Pro + CVD & Delta*)
- `utbot`: UT Bot trailing-stop flips filtered by the Bollinger mean, with 2SD / opposite-flip exits (port of the Pine indicator *UT Bot + Bollinger Combo*)
- `master`: reads the seven bot reports, applies vetoes, classifies LONG / SHORT / WAIT and alerts Telegram
- Redis: shared short-lived state between services
- Exchange market data: CCXT, default `bingx` with `swap` + `linear` selected (public endpoints only)

All services use the same image and code. Set `SERVICE` differently for each Railway service.

## Deploy on Railway

1. Push this folder to a GitHub repository.
2. Create a Railway project from that GitHub repository.
3. Add a Redis service. Copy its `REDIS_URL` into the variables of all eight app services.
4. Create **eight** services from the same repo:
   - `pump-wyckoff`: `SERVICE=wyckoff`
   - `pump-volume`: `SERVICE=volume`
   - `pump-momentum`: `SERVICE=momentum`
   - `pump-volatility`: `SERVICE=volatility`
   - `pump-intelligence`: `SERVICE=intelligence`
   - `pump-vob`: `SERVICE=vob`
   - `pump-utbot`: `SERVICE=utbot`
   - `pump-master`: `SERVICE=master`
5. Add the environment variables below to all services (use Railway shared variables where possible).
6. Deploy. Check each service's logs for `started`.

### BingX market-data configuration

Set `EXCHANGE_ID=bingx` in all eight app services. The adapter selects linear USDT-margined perpetual swaps (`defaultType=swap`, `defaultSubType=linear`) and filters the universe to active contracts settled and quoted in USDT. No BingX API keys are needed for this public-data scanner.

Railway start command for all eight services:

```bash
python -m app.main
```

The included `Dockerfile` is used automatically by Railway.

## Modo económico: un solo servicio (`SERVICE=all`)

Si quieres gastar menos en Railway, crea **un único servicio** con `SERVICE=all`. Ejecuta los 7 bots y el Master como hilos
dentro del mismo proceso (más Redis). Necesita todas las variables de abajo, incluidas `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`.

## Telegram setup

1. Create a bot with Telegram's `@BotFather`.
2. Copy the bot token to `TELEGRAM_BOT_TOKEN`.
3. Obtain your numeric chat ID (for example, message your bot and use Telegram's `getUpdates` endpoint).
4. Set `TELEGRAM_CHAT_ID`.
5. Add both variables to the `pump-master` service.

## Required variables

| Variable | Example | Notes |
|---|---|---|
| `SERVICE` | `master` | One of `all`, `wyckoff`, `volume`, `momentum`, `volatility`, `intelligence`, `vob`, `utbot`, `master` |
| `REDIS_URL` | Railway Redis URL | Required by all services |
| `EXCHANGE_ID` | `bingx` | CCXT exchange ID; BingX USDT-M perpetuals use `bingx` with `defaultType=swap` and `defaultSubType=linear` |
| `QUOTE` | `USDT` | Quote currency |
| `SCAN_INTERVAL_SEC` | `90` | Bot scan interval |
| `TOP_SYMBOLS` | `35` | Number of liquid symbols scanned per cycle |
| `TIMEFRAME` | `5m` | Analysis timeframe |
| `CANDLE_LIMIT` | `120` | OHLCV history |
| `MIN_QUOTE_VOLUME` | `3000000` | Minimum 24h quote volume, approximate USDT |
| `TELEGRAM_BOT_TOKEN` | secret | Master service only |
| `TELEGRAM_CHAT_ID` | numeric ID | Master service only |
| `LONG_THRESHOLD` | `70` | Minimum combined score |
| `SHORT_THRESHOLD` | `75` | Higher threshold for parabolic shorts |
| `MIN_BOT_AGREEMENT` | `4` | Minimum specialist votes (a vote = bot score >= `VOTE_MIN_SCORE`, default 60). Recommended `4` with 7 bots; the code default is `3` |
| `ALERT_COOLDOWN_MIN` | `45` | Avoid repeated alerts per symbol/direction |
| `DRY_RUN` | `true` | Retained as an explicit safety flag; no order execution exists |

For an initial deployment, use the defaults and keep `DRY_RUN=true`.

### Optional variables for the `vob` and `utbot` bots

All optional; defaults match the Pine indicators' default inputs. Only the service that runs the bot (or `all`) needs them.

| Variable | Default | Meaning |
|---|---|---|
| `UT_KEY` | `2.0` | UT Bot sensitivity (x ATR) |
| `UT_ATR` | `10` | UT Bot ATR period |
| `BB_LEN` | `20` | Bollinger length |
| `BB_SD1` / `BB_SD2` | `2.0` / `3.0` | Bollinger bands (exit / reversal) |
| `UT_REVERSAL` | `false` | Enable 3SD reversal entries (more signals, more false ones) |
| `VOB_OB_LEN` | `5` | Structure lookback (pivots) for order blocks |
| `VOB_PD_LEN` | `40` | Premium/discount range length |
| `VOB_VOL_MULT` | `1.35` | Minimum volume (x 20-bar SMA) |
| `VOB_FVG_MIN_ATR` | `0.18` | Minimum FVG size (x ATR) |
| `VOB_CVD_SMOOTH` | `5` | CVD EMA smoothing |
| `VOB_ZONE_FILTER` / `VOB_VOL_FILTER` / `VOB_DELTA_FILTER` / `VOB_CVD_FILTER` | `true` | Same filters as the indicator's inputs |

## Signal model

Each specialist publishes a score from 0 to 100 for LONG and SHORT, plus diagnostics.
The Master Brain uses weighted scores, agreement, liquidity checks, and hard vetoes.

- LONG candidates favor a base / accumulation, relative-volume expansion, improving momentum, and a controlled ATR expansion.
- SHORT candidates require a strong prior extension and a confirmed loss of momentum / structure. It deliberately avoids shorting a pump while it is still accelerating.
- `vob` and `utbot` are **event bots**: they score high only while their indicator signal is recent (full score for 0-1 candles, fading to 0 after ~5 candles) and still alive (the UT signal is considered consumed once price reaches the 2SD band or the UT flips back). Outside a signal they contribute little, so the Master's combined score will often need one of them to fire.
- The Master adds the UT Bot trailing stop to the Telegram alert as a reference stop (only when it sits on the correct side of price).
- A score is not a probability and is not a guarantee of performance.

Weights (sum 1.0): wyckoff 0.18, volume 0.15, momentum 0.14, volatility 0.12, intelligence 0.11, vob 0.17, utbot 0.13. The Master needs at least 5 fresh reports to evaluate a symbol.

The Wyckoff and parabolic-short detectors are heuristic approximations, not a full discretionary Wyckoff or Qullamaggie implementation.

## Important limitations

- BingX public market data can be delayed, incomplete, rate-limited, or unavailable for some symbols. The scanner explicitly filters active linear USDT perpetual contracts and does not mix spot or inverse contracts.
- The scanner ranks contracts using 24-hour quote volume; if the exchange does not provide quote volume, it estimates it as base volume multiplied by last price.
- BingX exposes CCXT methods for funding rates and open interest, but individual symbols, API availability, or CCXT versions may still return errors; the intelligence bot records missing data rather than fabricating it. Keep CCXT updated if BingX endpoints change.
- `vob` is a Python port of the Pine logic with the indicator's default inputs: only the `FVG` gap type on the chart timeframe is implemented (no `VI`/`OG`/multi-timeframe), and delta/CVD are approximated from OHLCV (body + wicks), exactly as in the indicator, not from real order flow. Drawing/mitigation of boxes is omitted because it does not affect the signals. It requests 300 candles per symbol (`utbot` 200) instead of `CANDLE_LIMIT`.
- Values can differ slightly from TradingView (ATR seeding, pivot tie-breaking, and the exchange's candle history window).
- This starter does not yet include historical backtesting, exchange-specific order execution, position sizing, or portfolio-level exposure controls.
- Test on a small universe and paper-trade alerts before making decisions. No strategy is guaranteed profitable.
