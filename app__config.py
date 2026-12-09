import os
from dataclasses import dataclass


def _f(name, default):
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return float(default)


def _i(name, default):
    return int(_f(name, default))


def _b(name, default):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


# Lista única de especialistas (main.py y master.py la importan de aquí)
BOT_NAMES = ["wyckoff", "volume", "momentum", "volatility", "intelligence", "vob", "utbot"]

# Helpers públicos para que cada bot lea sus propios parámetros del entorno
env_f, env_i, env_b = _f, _i, _b


@dataclass(frozen=True)
class Config:
    service: str
    redis_url: str
    exchange_id: str
    quote: str
    scan_interval: int
    top_symbols: int
    timeframe: str
    candle_limit: int
    min_quote_volume: float
    tg_token: str
    tg_chat: str
    long_threshold: float
    short_threshold: float
    min_agreement: int
    cooldown_min: int
    dry_run: bool
    master_interval: int
    vote_min: float
    startup_message: bool


def load() -> Config:
    return Config(
        service=os.getenv("SERVICE", "").strip().lower(),
        redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        exchange_id=os.getenv("EXCHANGE_ID", "bingx").strip().lower(),
        quote=os.getenv("QUOTE", "USDT").strip().upper(),
        scan_interval=_i("SCAN_INTERVAL_SEC", 90),
        top_symbols=_i("TOP_SYMBOLS", 35),
        timeframe=os.getenv("TIMEFRAME", "5m"),
        candle_limit=max(_i("CANDLE_LIMIT", 120), 100),
        min_quote_volume=_f("MIN_QUOTE_VOLUME", 3_000_000),
        tg_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        tg_chat=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        long_threshold=_f("LONG_THRESHOLD", 70),
        short_threshold=_f("SHORT_THRESHOLD", 75),
        min_agreement=_i("MIN_BOT_AGREEMENT", 3),
        cooldown_min=_i("ALERT_COOLDOWN_MIN", 45),
        dry_run=_b("DRY_RUN", True),
        master_interval=_i("MASTER_INTERVAL_SEC", 30),
        vote_min=_f("VOTE_MIN_SCORE", 60),
        startup_message=_b("STARTUP_MESSAGE", True),
    )
