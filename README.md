# Crypto Pump Hunter — multi-bot signal system

A deployable starter repository for six independent Railway services:
five market-analysis bots plus a Master Brain that combines their scores and sends Telegram alerts.

**Safety default:** signal-only. This project does not place, amend, or cancel exchange orders.

## Architecture

- `wyckoff`: accumulation / spring / breakout structure
- `volume`: relative volume and volume acceleration
- `momentum`: ADX, RSI, ROC and directional momentum
- `volatility`: ATR expansion and parabolic extension
- `intelligence`: funding, open interest (when supported), market-wide context
- `master`: reads the five bot reports, applies vetoes, classifies LONG / SHORT / WAIT and alerts Telegram
- Redis: shared short-lived state between services
- Exchange market data: CCXT, default `bingx` with `swap` + `linear` selected (public endpoints only)

All six services use the same image and code. Set `SERVICE` differently for each Railway service.

## Deploy on Railway

1. Push this folder to a GitHub repository.
2. Create a Railway project from that GitHub repository.
3. Add a Redis service. Copy its `REDIS_URL` into the variables of all six app services.
4. Create **six** services from the same repo:
   - `pump-wyckoff`: `SERVICE=wyckoff`
   - `pump-volume`: `SERVICE=volume`
   - `pump-momentum`: `SERVICE=momentum`
   - `pump-volatility`: `SERVICE=volatility`
   - `pump-intelligence`: `SERVICE=intelligence`
   - `pump-master`: `SERVICE=master`
5. Add the environment variables below to all services (use Railway shared variables where possible).
6. Deploy. Check each service's logs for `started`.

### BingX market-data configuration

Set `EXCHANGE_ID=bingx` in all six app services. The adapter selects linear USDT-margined perpetual swaps (`defaultType=swap`, `defaultSubType=linear`) and filters the universe to active contracts settled and quoted in USDT. No BingX API keys are needed for this public-data scanner.

Railway start command for all six services:

```bash
python -m app.main
```

The included `Dockerfile` is used automatically by Railway.

## Modo económico: un solo servicio (`SERVICE=all`)

Si quieres gastar menos en Railway, crea **un único servicio** con `SERVICE=all`. Ejecuta los 5 bots y el Master como hilos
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
| `SERVICE` | `master` | One of `all`, `wyckoff`, `volume`, `momentum`, `volatility`, `intelligence`, `master` |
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
| `MIN_BOT_AGREEMENT` | `3` | Minimum specialist votes |
| `ALERT_COOLDOWN_MIN` | `45` | Avoid repeated alerts per symbol/direction |
| `DRY_RUN` | `true` | Retained as an explicit safety flag; no order execution exists |

For an initial deployment, use the defaults and keep `DRY_RUN=true`.

## Signal model

Each specialist publishes a score from 0 to 100 for LONG and SHORT, plus diagnostics.
The Master Brain uses weighted scores, agreement, liquidity checks, and hard vetoes.

- LONG candidates favor a base / accumulation, relative-volume expansion, improving momentum, and a controlled ATR expansion.
- SHORT candidates require a strong prior extension and a confirmed loss of momentum / structure. It deliberately avoids shorting a pump while it is still accelerating.
- A score is not a probability and is not a guarantee of performance.

The Wyckoff and parabolic-short detectors are heuristic approximations, not a full discretionary Wyckoff or Qullamaggie implementation.

## Important limitations

- BingX public market data can be delayed, incomplete, rate-limited, or unavailable for some symbols. The scanner explicitly filters active linear USDT perpetual contracts and does not mix spot or inverse contracts.
- The scanner ranks contracts using 24-hour quote volume; if the exchange does not provide quote volume, it estimates it as base volume multiplied by last price.
- BingX exposes CCXT methods for funding rates and open interest, but individual symbols, API availability, or CCXT versions may still return errors; the intelligence bot records missing data rather than fabricating it. Keep CCXT updated if BingX endpoints change.
- This starter does not yet include historical backtesting, exchange-specific order execution, position sizing, or portfolio-level exposure controls.
- Test on a small universe and paper-trade alerts before making decisions. No strategy is guaranteed profitable.
