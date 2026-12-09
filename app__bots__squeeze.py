"""Squeeze + ruptura (de Altcoin Explosion v6 y Volume Spike + Breakout). Solo opina sobre LONG."""
import numpy as np

from ..indicators import adx, atr, bollinger, ema, keltner, linreg_last, ramp, rsi, vwap_day

NAME = "squeeze"
MIN_SQZ = 8      # velas mínimas de compresión (8 x 5m = 40 min)
WINDOW = 3       # ventana tras liberar el squeeze (velas)
DON = 20         # máximo previo (Donchian)


def prepare(ex, cfg):
    return {"min_atr_pct": cfg.min_atr_pct}


def analyze(df, ctx, sym):
    n = len(df)
    if n < 90:
        return None
    o, h, l, c, v = df.open, df.high, df.low, df.close, df.volume
    basis, u_bb, l_bb = bollinger(c, 20, 2.0)
    u_kc, l_kc = keltner(df, 20, 1.5)
    sqz = ((u_bb < u_kc) & (l_bb > l_kc)).fillna(False).values
    cnt = np.zeros(n, dtype=int)
    for i in range(n):
        cnt[i] = (cnt[i - 1] + 1 if i > 0 else 1) if sqz[i] else 0
    fired = [i for i in range(1, n) if (not sqz[i]) and sqz[i - 1] and cnt[i - 1] >= MIN_SQZ]
    last_fire = fired[-1] if fired else None
    recent = last_fire is not None and (n - 1 - last_fire) <= WINDOW
    armed = bool(sqz[-1] and cnt[-1] >= MIN_SQZ)

    # calidad del squeeze: volumen DURANTE la compresión vs volumen base previo (acumulación silenciosa)
    quality = None
    if last_fire is not None:
        length = int(cnt[last_fire - 1])
        start = last_fire - length
        b0 = max(0, start - 50)
        if start - b0 >= 10 and v.iloc[b0:start].mean() > 0:
            quality = float(v.iloc[start:last_fire].mean() / v.iloc[b0:start].mean())
    quiet = quality is not None and quality < 0.85
    quiet_strong = quality is not None and quality < 0.6

    # ruptura en la última vela cerrada
    price = float(c.iloc[-1])
    prev_high = float(h.iloc[-DON - 1:-1].max())
    breakout = bool(price > float(u_bb.iloc[-1]) and price > prev_high)
    rng = float(h.iloc[-1] - l.iloc[-1])
    body_pct = abs(price - float(o.iloc[-1])) / rng if rng > 0 else 0.0
    close_pos = (price - float(l.iloc[-1])) / rng if rng > 0 else 0.0
    green_strong = price > float(o.iloc[-1]) and body_pct >= 0.5 and close_pos >= 0.7
    vol_avg = float(v.iloc[-21:-1].mean())
    rvol = float(v.iloc[-1]) / vol_avg if vol_avg > 0 else 0.0
    vol_spike = rvol >= 2.0

    a = atr(df, 14)
    a_now = float(a.iloc[-1])
    atr_pct = a_now / price * 100 if price > 0 else 0.0
    vol_ok = atr_pct >= ctx.get("min_atr_pct", 0.3)
    e20, e50 = ema(c, 20), ema(c, 50)
    ext = (price - float(e20.iloc[-1])) / a_now if a_now > 0 else 0.0
    not_ext = ext <= 2.0
    trend_up = price > float(e50.iloc[-1]) and float(e50.iloc[-1]) > float(e50.iloc[-2])
    adx_v, pdi, mdi = adx(df)
    adx_ok = bool(adx_v.iloc[-1] > adx_v.iloc[-2] and pdi.iloc[-1] > mdi.iloc[-1])
    mom_raw = c - ((h.rolling(20).max() + l.rolling(20).min()) / 2 + c.rolling(20).mean()) / 2
    mom = linreg_last(mom_raw, 20)
    slope = mom.diff()
    mom_acc = bool(mom.iloc[-1] > 0 and slope.iloc[-1] > 0 and slope.iloc[-1] > slope.iloc[-2])
    above_vwap = price > float(vwap_day(df).iloc[-1])
    r = rsi(c)
    rsi_ok = 55 <= float(r.iloc[-1]) <= 78 and r.iloc[-1] > r.iloc[-2]

    pts = sum([vol_spike, green_strong, not_ext, trend_up, adx_ok, mom_acc, above_vwap, rsi_ok])
    base = 0.45 * recent + 0.35 * breakout + 0.20 * quiet
    long_score = 100 * (0.55 * base + 0.45 * pts / 8)
    if not breakout:
        long_score = min(long_score, 55)
    if not recent:
        long_score = min(long_score, 60)
    if not vol_ok:
        long_score *= 0.5

    notes = []
    if recent:
        notes.append("squeeze liberado")
    if quiet_strong:
        notes.append("squeeze muy silencioso")
    if breakout and vol_spike:
        notes.append(f"ruptura RVOL x{rvol:.1f}")
    return {
        "long": round(long_score, 1), "short": None,
        "diag": {"sqz_recent": bool(recent), "sqz_armed": armed, "sqz_quality": None if quality is None else round(quality, 2),
                 "quiet": bool(quiet), "quiet_strong": bool(quiet_strong), "breakout": breakout,
                 "rvol": round(rvol, 2), "ext_atr": round(ext, 2), "points": int(pts), "atr_pct": round(atr_pct, 3)},
        "notes": notes,
    }
