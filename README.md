# Crypto Pump Hunter v2 — 7 bots + Master (solo señales)

Escáner de perpetuos USDT de BingX (datos públicos vía CCXT, sin claves API). **No coloca órdenes.**
Cada señal incluye un plan (entrada, stop por ATR, TP1, TP2) y se sigue en papel para medir resultados reales en R.

## Bots especialistas (cada uno puntúa LONG y SHORT de 0 a 100)

| Bot | Qué mide | Origen de las ideas |
|---|---|---|
| `wyckoff` | base/acumulación, spring, barrido de liquidez + absorción, zona premium/descuento, FVG | LSA Reversal, VOB |
| `orderflow` | delta por vela (proxy CLV), CVD y su pendiente, ignición con RVOL≥1, absorción VSA, divergencias CVD | SCVDE, VOB |
| `momentum` | ADX/DI, RSI, ROC, pendiente EMA20 en ATR, UT Bot | UT Bot, Altcoin Explosion |
| `volume` | RVOL, aceleración de volumen, presión compradora/vendedora | Volume Spike |
| `squeeze` | BB dentro de KC, squeeze silencioso, ruptura Donchian con volumen (solo LONG) | Altcoin Explosion v6 |
| `volatility` | ATR, pendiente del ATR, percentil de régimen, extensión parabólica, swings para el stop | Altcoin Explosion |
| `intelligence` | funding, open interest, BTC 1h, fuerza relativa vs BTC | Altcoin Explosion |

## Master
- Pondera los 7 bots, cuenta votos (puntuación ≥ `VOTE_MIN_SCORE`) y aplica vetos duros:
  liquidez, ATR mínimo, "ya parabólico", funding extremo, riesgo fuera de rango; para SHORT además extensión previa + giro confirmado + momentum no acelerando.
- **Umbral adaptativo:** ±`ADAPT_POINTS` según régimen de volatilidad baja (+), horas premium UTC (−) y squeeze muy silencioso (−).
- **Plan por ATR:** stop = el más cercano entre swing y `STOP_ATR_MULT`×ATR; TP1 a `TP1_R` (cierra `TP1_PCT`%), break-even, trailing por ATR, TP2 y salida por tiempo.
- **Seguimiento en papel:** cada señal se simula vela a vela (si stop y objetivo caben en la misma vela, asume stop primero). Telegram envía el resultado en R y las estadísticas acumuladas.
- **Disyuntores:** pausa tras `MAX_LOSS_STREAK` pérdidas seguidas, pérdida diaria máxima (`MAX_DAY_LOSS_R`) y tope de alertas por día.

## Despliegue en Railway (versión plana)
1. Sube **todos los archivos de la raíz** del ZIP a GitHub (sin carpetas). El `Dockerfile` reconstruye `app/` con `setup_layout.py`.
2. En Railway: un servicio desde el repo + servicio Redis.
3. Variables del servicio: `SERVICE=all`, `REDIS_URL=${{Redis.REDIS_URL}}`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` y el resto de `env.example`.
4. En los logs: `SERVICE=all: arrancando 7 bots + master`, un `started` por bot y `master started`.

`SERVICE` también acepta un bot suelto (`wyckoff`, `orderflow`, `momentum`, `volume`, `squeeze`, `volatility`, `intelligence`) o `master`.

## Variables principales
| Variable | Defecto | Notas |
|---|---|---|
| `SERVICE` | — | `all` o un bot / `master` |
| `REDIS_URL` | — | Obligatoria |
| `EXCHANGE_ID` / `QUOTE` | `bingx` / `USDT` | |
| `TOP_SYMBOLS` / `MIN_QUOTE_VOLUME` | `35` / `3000000` | Universo por volumen 24h |
| `ONLY_CRYPTO` | `true` | Excluye divisas/materias primas/acciones de BingX (`NC…USD`) |
| `SCAN_INTERVAL_SEC` / `TIMEFRAME` / `CANDLE_LIMIT` | `90` / `5m` / `120` | |
| `LONG_THRESHOLD` / `SHORT_THRESHOLD` | `70` / `65` | Los vetos del SHORT ya exigen giro confirmado |
| `MIN_BOT_AGREEMENT` / `VOTE_MIN_SCORE` | `3` / `60` | |
| `MIN_ATR_PCT` | `0.3` | ATR mínimo en % del precio |
| `STOP_ATR_MULT` / `MIN_RISK_ATR` / `MAX_RISK_ATR` | `1.5` / `0.5` / `3.0` | |
| `TP1_R` / `TP1_PCT` / `TP2_R` / `BREAKEVEN_R` / `TRAIL_ATR` | `1.5` / `50` / `4.0` / `1.0` / `2.0` | |
| `MAX_HOLD_BARS` | `48` | Salida por tiempo (48 velas de 5m = 4 h) |
| `ADAPT_POINTS` | `4` | 0 = umbral fijo |
| `MAX_ALERTS_DAY` / `MAX_DAY_LOSS_R` / `MAX_LOSS_STREAK` / `PAUSE_BARS` | `8` / `3.0` / `3` / `48` | Disyuntores |
| `TRACK_SIGNALS` | `true` | Seguimiento en papel |
| `CACHE_TTL_SEC` | `45` | Caché de velas compartida entre bots (modo `all`) |
| `ALERT_COOLDOWN_MIN` | `45` | Por símbolo y dirección |
| `DRY_RUN` | `true` | No existe ejecución de órdenes |

## Limitaciones (importante)
- El order flow es un **proxy con velas OHLCV**, no el tape real (L2/footprint).
- Order blocks volumétricos y divisas/índices de los scripts originales **no** se portaron.
- No es un backtest: el seguimiento en papel es una prueba **hacia adelante** con velas de 5m; úsalo varias semanas antes de fiarte de los umbrales. Las puntuaciones no son probabilidades.
- Ningún resultado pasado garantiza resultados futuros. No es asesoramiento financiero.
