"""Estructura: base/acumulación Wyckoff + barrido de liquidez con absorción (LSA) + zona premium/descuento + FVG."""
import numpy as np

from ..indicators import atr, ema, pivot_idx, ramp

NAME = "wyckoff"
PIV = 8   # pivote para pools de liquidez


def prepare(ex, cfg):
    return {}


def _sweeps(df, vol_avg_s):
    """Barrido de liquidez (BSL/SSL) en las últimas 3 velas con cierre de vuelta dentro. Devuelve (long_sweep, short_sweep) 0..1."""
    n = len(df)
    h, l, c, o, v = df.high.values, df.low.values, df.close.values, df.open.values, df.volume.values
    best_long = best_short = 0.0
    for p in pivot_idx(l, PIV, PIV, False)[-6:]:
        lvl = l[p]
        mid = l[p + 1:n - 3]
        if len(mid) and mid.min() < lvl:
            continue  # ya barrido antes
        for i in range(n - 3, n):
            if l[i] < lvl and c[i] > lvl:
                rng = h[i] - l[i]
                body_r = abs(c[i] - o[i]) / rng if rng > 0 else 1.0
                absorbed = vol_avg_s[i] > 0 and v[i] >= 1.6 * vol_avg_s[i] and body_r <= 0.45
                best_long = max(best_long, 1.0 if absorbed else 0.5)
    for p in pivot_idx(h, PIV, PIV, True)[-6:]:
        lvl = h[p]
        mid = h[p + 1:n - 3]
        if len(mid) and mid.max() > lvl:
            continue
        for i in range(n - 3, n):
            if h[i] > lvl and c[i] < lvl:
                rng = h[i] - l[i]
                body_r = abs(c[i] - o[i]) / rng if rng > 0 else 1.0
                absorbed = vol_avg_s[i] > 0 and v[i] >= 1.6 * vol_avg_s[i] and body_r <= 0.45
                best_short = max(best_short, 1.0 if absorbed else 0.5)
    return best_long, best_short


def _fvg(df, a):
    """FVG alcista/bajista sin mitigar en las últimas 12 velas (tamaño mínimo 0.18 x ATR)."""
    n = len(df)
    h, l = df.high.values, df.low.values
    bull = bear = False
    for i in range(max(2, n - 12), n):
        if l[i] - h[i - 2] >= 0.18 * a and l[i] > h[i - 2]:
            mid = (l[i] + h[i - 2]) / 2
            if i == n - 1 or l[i + 1:].min() > mid:
                bull = True
        if l[i - 2] - h[i] >= 0.18 * a and h[i] < l[i - 2]:
            mid = (l[i - 2] + h[i]) / 2
            if i == n - 1 or h[i + 1:].max() < mid:
                bear = True
    return bull, bear


def analyze(df, ctx, sym):
    n = len(df)
    if n < 70:
        return None
    price = float(df.close.iloc[-1])
    a14 = float(atr(df).iloc[-1])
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

    # --- barrido de liquidez + absorción (LSA)
    vol_avg_s = (df.volume.rolling(20).mean().shift(1)).fillna(0).values
    sweep_long, sweep_short = _sweeps(df, vol_avg_s)

    # --- zona premium / descuento (rango de 40 velas)
    z = df.iloc[-40:]
    zh, zl = float(z.high.max()), float(z.low.min())
    zr = max(zh - zl, 1e-12)
    eq = (zh + zl) / 2
    discount = ramp((eq - price) / zr, 0.0, 0.25)
    premium = ramp((price - eq) / zr, 0.0, 0.25)
    if spring or breakout:
        discount = max(discount, 0.7)

    fvg_bull, fvg_bear = _fvg(df, a14)

    long_score = 100 * (0.22 * tight + 0.13 * higher_lows + 0.07 * dry + 0.25 * trig
                        + 0.18 * sweep_long + 0.10 * discount + 0.05 * fvg_bull)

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
    hh = [float(x.max()) for x in (df.high.iloc[-12:-8], df.high.iloc[-8:-4], df.high.iloc[-4:])]
    lower_highs = ((hh[1] < hh[0]) + (hh[2] < hh[1])) / 2
    below_ema9 = price < float(ema(df.close, 9).iloc[-1])
    short_score = 100 * (0.25 * ramp(run, 0.06, 0.25) + 0.25 * rejected + 0.15 * lower_highs
                         + 0.10 * below_ema9 + 0.15 * sweep_short + 0.10 * premium)

    notes = []
    if spring:
        notes.append("spring")
    if breakout:
        notes.append("breakout con volumen")
    if upthrust:
        notes.append("upthrust")
    if sweep_long:
        notes.append("barrido SSL" + (" + absorción" if sweep_long >= 1 else ""))
    if sweep_short:
        notes.append("barrido BSL" + (" + absorción" if sweep_short >= 1 else ""))
    return {
        "long": round(long_score, 1), "short": round(short_score, 1),
        "diag": {"width": round(width, 4), "spring": bool(spring), "breakout": bool(breakout), "run": round(run, 4),
                 "upthrust": bool(upthrust), "sweep_long": sweep_long, "sweep_short": sweep_short,
                 "zone": "premium" if price > eq else "descuento", "fvg_bull": bool(fvg_bull), "fvg_bear": bool(fvg_bear)},
        "notes": notes,
    }
