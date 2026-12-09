"""Order flow (de SCVDE + VOB): delta por vela (proxy CLV), CVD con pendiente, ignición con RVOL,
absorción VSA y divergencias CVD/precio. Nota: es un proxy con velas OHLCV, no el tape real (L2)."""
import numpy as np

from ..indicators import atr, pivot_idx, ramp

NAME = "orderflow"


def prepare(ex, cfg):
    return {}


def analyze(df, ctx, sym):
    n = len(df)
    if n < 60:
        return None
    o, h, l, c, v = df.open, df.high, df.low, df.close, df.volume
    rng = (h - l).replace(0, np.nan)
    clv = ((c - l) - (h - c)) / rng
    clv = clv.fillna(np.sign(c - o))
    delta = v * clv
    cvd = delta.cumsum()
    cvd_s = cvd.ewm(span=5, adjust=False).mean()
    cvd_sma = cvd.rolling(15).mean()

    avg_v = max(float(v.iloc[-21:-1].mean()), 1e-12)
    rvol = float(v.iloc[-1]) / avg_v
    cvd_slope = float((cvd_s.iloc[-1] - cvd_s.iloc[-4]) / (3 * avg_v))     # ~ fracción de volumen medio por vela
    above_sma = bool(cvd.iloc[-1] > cvd_sma.iloc[-1])
    delta_pct = float(delta.iloc[-1] / v.iloc[-1] * 100) if v.iloc[-1] > 0 else 0.0
    v3 = float(v.iloc[-3:].sum())
    delta3 = float(delta.iloc[-3:].sum() / v3 * 100) if v3 > 0 else 0.0
    gate = 1.0 if rvol >= 1.0 else 0.5                                      # filtro "volumen verdadero" (RVOL>=1)

    # --- absorción (VSA squat / mechas de rechazo) en las últimas 3 velas
    a14 = atr(df)
    spread = h - l
    close_pos = ((c - l) / rng).fillna(0.5)
    lower_w = ((np.minimum(o, c) - l) / rng).fillna(0)
    upper_w = ((h - np.maximum(o, c)) / rng).fillna(0)
    rv_s = v / v.rolling(20).mean().shift(1)
    squat = (spread <= 0.55 * a14) & (rv_s >= 1.2)
    bull_abs_s = (rv_s >= 1.2) & (((delta < 0) & (c > o) & (close_pos >= 0.55)) | ((lower_w >= 0.45) & (close_pos >= 0.5)) | (squat & (close_pos >= 0.5)))
    bear_abs_s = (rv_s >= 1.2) & (((delta > 0) & (c < o) & (close_pos <= 0.45)) | ((upper_w >= 0.45) & (close_pos <= 0.5)) | (squat & (close_pos < 0.5)))
    bull_abs = bool(bull_abs_s.iloc[-3:].any())
    bear_abs = bool(bear_abs_s.iloc[-3:].any())

    # --- divergencias regulares CVD vs precio (misma lógica de pivotes que SCVDE, ventana más corta para 5m)
    L, R = 6, 2
    bull_div = bear_div = False
    ph = pivot_idx(h.values, L, R, True)
    pl = pivot_idx(l.values, L, R, False)
    cv = cvd.values
    if len(ph) >= 2 and n - 1 - ph[-1] <= 12 and 4 <= ph[-1] - ph[-2] <= 80:
        bear_div = h.values[ph[-1]] > h.values[ph[-2]] and cv[ph[-1]] < cv[ph[-2]]
    if len(pl) >= 2 and n - 1 - pl[-1] <= 12 and 4 <= pl[-1] - pl[-2] <= 80:
        bull_div = l.values[pl[-1]] < l.values[pl[-2]] and cv[pl[-1]] > cv[pl[-2]]

    gain36 = float(c.iloc[-1] / c.iloc[-37] - 1)
    ext = ramp(gain36, 0.04, 0.15)

    long_score = 100 * (0.28 * ramp(cvd_slope, 0.0, 0.5) + 0.12 * above_sma
                        + 0.22 * ramp(delta3, 0, 25) * gate + 0.15 * ramp(rvol, 1.0, 3.0)
                        + 0.13 * bull_div + 0.10 * bull_abs)
    short_score = 100 * (0.30 * ramp(-cvd_slope, 0.0, 0.5) + 0.12 * (not above_sma)
                         + 0.18 * ramp(-delta3, 0, 25) * gate + 0.10 * ramp(rvol, 1.0, 3.0)
                         + 0.18 * bear_div + 0.12 * bear_abs)
    short_score *= 0.5 + 0.5 * ext

    notes = []
    if delta_pct >= 15 and rvol >= 1.0:
        notes.append("ignición compradora")
    if delta_pct <= -15 and rvol >= 1.0:
        notes.append("ignición vendedora")
    if bull_div:
        notes.append("div CVD alcista")
    if bear_div:
        notes.append("div CVD bajista")
    if bull_abs:
        notes.append("absorción alcista")
    if bear_abs:
        notes.append("absorción bajista")
    return {
        "long": round(long_score, 1), "short": round(short_score, 1),
        "diag": {"cvd_slope": round(cvd_slope, 3), "delta_pct": round(delta_pct, 1), "delta3": round(delta3, 1),
                 "rvol": round(rvol, 2), "cvd_above_sma": above_sma, "bull_div": bool(bull_div),
                 "bear_div": bool(bear_div), "bull_abs": bull_abs, "bear_abs": bear_abs},
        "notes": notes,
    }
