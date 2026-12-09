"""Expansión de ATR y extensión parabólica."""
from ..indicators import atr, ema, ramp

NAME = "volatility"


def prepare(ex, cfg):
    return {}


def analyze(df, ctx, sym):
    if len(df) < 90:
        return None
    close = df.close
    a = atr(df, 14)
    a_slow = a.rolling(50).mean()
    a_now = float(a.iloc[-1])
    if a_now <= 0 or a_slow.iloc[-1] != a_slow.iloc[-1]:
        return None
    ratio = a_now / float(a_slow.iloc[-1])
    pre_ratio = float(a.iloc[-10]) / float(a_slow.iloc[-1])
    e20 = ema(close, 20)
    extension = (close - e20) / a
    ext_now = float(extension.iloc[-1])
    max_ext = float(extension.iloc[-20:].max())
    price = float(close.iloc[-1])
    gain36 = price / float(close.iloc[-37]) - 1

    peak = float(close.iloc[-30:].max())
    low60 = float(close.iloc[-60:].min())
    run = peak / low60 - 1
    pullback_atr = (peak - price) / a_now
    below_ema9 = price < float(ema(close, 9).iloc[-1])
    rolling_over = pullback_atr >= 1.5 and below_ema9 and price < float(close.iloc[-4])
    parabolic = gain36 >= 0.15 or (ext_now >= 5 and gain36 >= 0.10)
    prior_ext = run >= 0.10 or max_ext >= 3.5

    expansion = ramp(ratio, 1.0, 1.4) * (1 - ramp(ratio, 2.2, 3.5))
    long_score = 100 * (0.40 * expansion + 0.25 * (1 - ramp(ext_now, 2.0, 4.5))
                        + 0.20 * (1 - ramp(pre_ratio, 0.8, 1.1)) + 0.15 * (price > float(e20.iloc[-1])))
    if parabolic:
        long_score *= 0.4

    short_score = 100 * (0.35 * ramp(run, 0.06, 0.25) + 0.25 * ramp(max_ext, 2.5, 5.0)
                         + 0.25 * ramp(pullback_atr, 0.8, 3.0) + 0.15 * below_ema9)
    if not rolling_over:
        short_score *= 0.4

    notes = []
    if parabolic:
        notes.append("extensión parabólica")
    if prior_ext and rolling_over:
        notes.append("giro tras extensión")
    return {
        "long": round(long_score, 1), "short": round(short_score, 1),
        "diag": {"atr_ratio": round(ratio, 2), "extension": round(ext_now, 2), "run": round(run, 4),
                 "parabolic": bool(parabolic), "prior_extension": bool(prior_ext),
                 "rolling_over": bool(rolling_over)},
        "notes": notes,
    }
