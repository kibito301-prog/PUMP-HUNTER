"""Heurística tipo Wyckoff: base/acumulación, spring, breakout; y upthrust/distribución para shorts."""
import numpy as np

from ..indicators import ema, ramp

NAME = "wyckoff"


def prepare(ex, cfg):
    return {}


def analyze(df, ctx, sym):
    if len(df) < 70:
        return None
    price = float(df.close.iloc[-1])
    base = df.iloc[-66:-6]
    hi, lo = float(base.high.max()), float(base.low.min())
    if lo <= 0:
        return None
    width = hi / lo - 1
    mid = (hi + lo) / 2
    recent = df.iloc[-6:]
    vol_rel = df.volume.iloc[-3:].mean() / max(df.volume.iloc[-30:-3].mean(), 1e-12)

    tight = 1 - ramp(width, 0.03, 0.15)
    third = len(base) // 3
    lows = [float(base.low.iloc[i * third:(i + 1) * third].min()) for i in range(3)]
    higher_lows = ((lows[1] >= lows[0]) + (lows[2] >= lows[1])) / 2
    early, late = base.volume.iloc[:third].mean(), base.volume.iloc[-third:].mean()
    dry = ramp(1 - late / early, 0.0, 0.4) if early > 0 else 0.0

    spring = float(recent.low.min()) < lo and price > lo
    breakout = price > hi and vol_rel >= 1.5
    if spring:
        trig = 1.0
    elif breakout:
        trig = 0.9 if price <= hi * 1.05 else 0.3
    elif price > hi:
        trig = 0.4
    elif price > lo + 0.66 * (hi - lo):
        trig = 0.5
    else:
        trig = 0.0
    long_score = 100 * (0.30 * tight + 0.20 * higher_lows + 0.10 * dry + 0.40 * trig)

    # --- SHORT: pico reciente rechazado tras una subida fuerte
    w = df.iloc[-60:]
    i_hi = int(np.argmax(w.high.values))
    peak = float(w.high.iloc[i_hi])
    run = peak / float(w.low.iloc[: i_hi + 1].min()) - 1 if i_hi > 0 else 0.0
    peak_age = len(w) - 1 - i_hi
    rejected = ramp((peak - price) / peak, 0.005, 0.04) if peak_age <= 15 else 0.0
    upthrust = float(recent.high.max()) > hi and price < hi
    if upthrust:
        rejected = max(rejected, 0.8)
    h = [float(c.max()) for c in (df.high.iloc[-12:-8], df.high.iloc[-8:-4], df.high.iloc[-4:])]
    lower_highs = ((h[1] < h[0]) + (h[2] < h[1])) / 2
    below_ema9 = price < float(ema(df.close, 9).iloc[-1])
    short_score = 100 * (0.30 * ramp(run, 0.06, 0.25) + 0.30 * rejected + 0.20 * lower_highs + 0.20 * below_ema9)

    notes = []
    if spring:
        notes.append("spring")
    if breakout:
        notes.append("breakout con volumen")
    if upthrust:
        notes.append("upthrust")
    return {
        "long": round(long_score, 1), "short": round(short_score, 1),
        "diag": {"width": round(width, 4), "spring": bool(spring), "breakout": bool(breakout),
                 "run": round(run, 4), "upthrust": bool(upthrust)},
        "notes": notes,
    }
