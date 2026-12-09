"""VOB: Order Blocks volumétricos + FVG + Premium/Descuento + Delta/CVD.
Port del indicador Pine 'VOB 5m Pro + CVD & Delta' (parámetros por defecto del indicador).

Es un bot de EVENTOS: las señales del indicador (OB nuevo con filtros, FVG nuevo, divergencia CVD)
puntúan alto mientras son recientes y decaen en pocas velas. El contexto actual (profundidad en
descuento/premium, pendiente CVD, volumen relativo, delta) modula la puntuación.

Diferencias con el Pine: solo FVG tipo "FVG" en el timeframe del gráfico (sin VI/OG ni MTF), mitigación
y dibujo de cajas omitidos (no afectan a las señales: en el Pine el flag de OB nuevo se activa aunque
el OB luego se oculte por solapamiento).
"""
import numpy as np
import pandas as pd

from ..config import env_b, env_f, env_i
from ..indicators import atr, ema, ramp

NAME = "vob"
CANDLES = 300  # los OB miran desde el último pivote; conviene más historial que los otros bots

OB_LEN = env_i("VOB_OB_LEN", 5)               # lookback de estructura (pivotes)
PD_LEN = env_i("VOB_PD_LEN", 40)              # longitud del rango premium/descuento
VOL_LEN = 20                                  # SMA de volumen
VOL_MULT = env_f("VOB_VOL_MULT", 1.35)        # volumen mínimo (x SMA)
FVG_MIN_ATR = env_f("VOB_FVG_MIN_ATR", 0.18)  # tamaño mínimo del gap (x ATR)
CVD_SMOOTH = env_i("VOB_CVD_SMOOTH", 5)
USE_ZONE = env_b("VOB_ZONE_FILTER", True)
USE_VOL = env_b("VOB_VOL_FILTER", True)
USE_DELTA = env_b("VOB_DELTA_FILTER", True)
USE_CVD = env_b("VOB_CVD_FILTER", True)
MAX_AGE = 5  # velas: a partir de aquí el evento ya no puntúa


def prepare(ex, cfg):
    return {}


def _age(mask):
    idx = np.flatnonzero(mask)
    return None if idx.size == 0 else len(mask) - 1 - int(idx[-1])


def _fresh(age):
    return 0.0 if age is None else 1.0 - ramp(age, 1, MAX_AGE)


def _combine(parts):
    """Mejor disparador + 25% del segundo (confluencia), máx. 1."""
    p = sorted(parts, reverse=True)
    return min(1.0, p[0] + 0.25 * p[1])


def _flt(flag, arr):
    return arr if flag else np.ones(len(arr), dtype=bool)


def _make_ob(bull, i, p, o, h, l, c, v, a14):
    """OB al romper el último pivote p en la vela i: vela de extremo opuesto entre p e i."""
    ix = i
    if i > p:
        if bull:
            seg = l[p:i]
            mn = seg.min()
            if mn < l[i]:
                ix = p + int(np.flatnonzero(seg == mn)[-1])
        else:
            seg = h[p:i]
            mx = seg.max()
            if mx > h[i]:
                ix = p + int(np.flatnonzero(seg == mx)[-1])
    vv, up = v[ix:i + 1], c[ix:i + 1] >= o[ix:i + 1]
    tv = float(vv.sum())
    share = float(vv[up].sum() / tv) if tv > 0 else 0.5
    a = a14[ix] if a14[ix] == a14[ix] else h[ix] - l[ix]
    if bull:   # posicionamiento "Preciso" del Pine
        top = min(h[ix], max(min(max(o[ix], c[ix]), l[ix] + 0.5 * a), l[ix]))
        btm = l[ix]
    else:
        btm = max(l[ix], min(max(min(o[ix], c[ix]), h[ix] - 0.5 * a), h[ix]))
        top = h[ix]
    return {"bar": i, "ob_bar": ix, "top": float(top), "btm": float(btm), "vol": tv, "buy_share": share}


def analyze(df, ctx, sym):
    n = len(df)
    if n < max(80, PD_LEN + 20):
        return None
    o, h, l, c, v = (df[k].to_numpy(float) for k in ("open", "high", "low", "close", "volume"))
    a14 = atr(df, 14).to_numpy(float)
    L = OB_LEN

    with np.errstate(invalid="ignore", divide="ignore"):
        # ---------- Delta / CVD (aproximación body+wicks, igual que el Pine)
        rng = h - l
        safe = np.where(rng > 0, rng, 1.0)
        buy_v = np.where(rng > 0, v * (c - l) / safe, v * 0.5)
        sell_v = np.where(rng > 0, v * (h - c) / safe, v * 0.5)
        delta = buy_v - sell_v
        cvd_s = ema(pd.Series(np.cumsum(delta)), CVD_SMOOTH).to_numpy(float)
        slope = np.full(n, np.nan)
        slope[3:] = cvd_s[3:] - cvd_s[:-3]

        vol_sma = pd.Series(v).rolling(VOL_LEN).mean().to_numpy(float)
        rel_vol = np.where(vol_sma > 0, v / vol_sma, np.nan)
        high_vol = rel_vol >= VOL_MULT

        # ---------- Divergencias CVD vs precio (ventana 8)
        ph8 = pd.Series(h).rolling(8).max().to_numpy(float)
        pl8 = pd.Series(l).rolling(8).min().to_numpy(float)
        cmax8 = pd.Series(cvd_s).rolling(8).max().to_numpy(float)
        cmin8 = pd.Series(cvd_s).rolling(8).min().to_numpy(float)
        bull_div = (l == pl8) & (cvd_s > cmin8) & (slope > 0)
        bear_div = (h == ph8) & (cvd_s < cmax8) & (slope < 0)

        # ---------- Premium / Descuento
        hi_r = pd.Series(h).rolling(PD_LEN).max().to_numpy(float)
        lo_r = pd.Series(l).rolling(PD_LEN).min().to_numpy(float)
        eq = (hi_r + lo_r) / 2
        in_disc, in_prem = c < eq, c > eq

        # ---------- FVG (tipo "FVG", timeframe del gráfico): velas A=i, B=i-1, C=i-2
        hC = np.r_[np.nan, np.nan, h[:-2]]
        lC = np.r_[np.nan, np.nan, l[:-2]]
        oB = np.r_[np.nan, o[:-1]]
        cB = np.r_[np.nan, c[:-1]]
        min_gap = a14 * FVG_MIN_ATR
        bull_g = (l > hC) & ((l - hC) >= min_gap) & (cB > oB) & (cB > hC)
        bear_g = (h < lC) & ((lC - h) >= min_gap) & (cB < oB) & (cB < lC)

    # ---------- Pivotes + Order Blocks (ruptura de estructura)
    ph_val = np.full(n, np.nan)
    pl_val = np.full(n, np.nan)
    for i in range(2 * L, n):
        m = i - L
        if h[m] >= h[m - L:m].max() and h[m] > h[m + 1:i + 1].max():
            ph_val[i] = h[m]
        if l[m] <= l[m - L:m].min() and l[m] < l[m + 1:i + 1].min():
            pl_val[i] = l[m]

    new_bull = np.zeros(n, dtype=bool)
    new_bear = np.zeros(n, dtype=bool)
    last_ph = last_pl = np.nan
    last_phb = last_plb = 0
    ph_live = pl_live = False
    ob_bull = ob_bear = None
    for i in range(n):
        if ph_val[i] == ph_val[i]:
            last_ph, last_phb, ph_live = ph_val[i], i - L, True
        if pl_val[i] == pl_val[i]:
            last_pl, last_plb, pl_live = pl_val[i], i - L, True
        if ph_live and c[i] > last_ph:
            ph_live = False
            new_bull[i] = True
            ob_bull = _make_ob(True, i, last_phb, o, h, l, c, v, a14)
        if pl_live and c[i] < last_pl:
            pl_live = False
            new_bear[i] = True
            ob_bear = _make_ob(False, i, last_plb, o, h, l, c, v, a14)

    # ---------- Señales (mismos filtros que el Pine)
    vol_ok = _flt(USE_VOL, high_vol)
    delta_l, delta_s = _flt(USE_DELTA, delta > 0), _flt(USE_DELTA, delta < 0)
    cvd_l, cvd_sh = _flt(USE_CVD, slope > 0), _flt(USE_CVD, slope < 0)
    zone_l, zone_s = _flt(USE_ZONE, in_disc), _flt(USE_ZONE, in_prem)
    long_sig = new_bull & vol_ok & delta_l & cvd_l & zone_l
    short_sig = new_bear & vol_ok & delta_s & cvd_sh & zone_s
    long_fvg = bull_g & ~new_bull & vol_ok & zone_l
    short_fvg = bear_g & ~new_bear & vol_ok & zone_s

    # ---------- Contexto actual (última vela cerrada)
    price = float(c[-1])
    eq_now, hi_now, lo_now = float(eq[-1]), float(hi_r[-1]), float(lo_r[-1])
    half = (hi_now - lo_now) / 2
    if half != half or half <= 0 or eq_now != eq_now:
        return None
    vs = float(vol_sma[-1])
    slope_n = float(slope[-1]) / max(3 * vs, 1e-12) if vs > 0 else 0.0
    d3 = float(np.mean(delta[-3:] / np.maximum(v[-3:], 1e-12)))
    rv3 = float(np.nanmean(rel_vol[-3:])) if not np.isnan(rel_vol[-3:]).all() else 0.0
    relvol_n = ramp(rv3, 1.0, 2.5)

    ctx_l = (0.30 * ramp((eq_now - price) / half, 0.0, 0.8) + 0.25 * ramp(slope_n, 0.0, 0.4)
             + 0.25 * relvol_n + 0.20 * ramp(d3, 0.0, 0.4))
    ctx_s = (0.30 * ramp((price - eq_now) / half, 0.0, 0.8) + 0.25 * ramp(-slope_n, 0.0, 0.4)
             + 0.25 * relvol_n + 0.20 * ramp(-d3, 0.0, 0.4))

    ages = {"sig_l": _age(long_sig), "sig_s": _age(short_sig), "ob_l": _age(new_bull), "ob_s": _age(new_bear),
            "fvg_l": _age(long_fvg), "fvg_s": _age(short_fvg), "div_l": _age(bull_div), "div_s": _age(bear_div)}
    trig_l = _combine([_fresh(ages["sig_l"]), 0.6 * _fresh(ages["ob_l"]),
                       0.55 * _fresh(ages["fvg_l"]), 0.5 * _fresh(ages["div_l"])])
    trig_s = _combine([_fresh(ages["sig_s"]), 0.6 * _fresh(ages["ob_s"]),
                       0.55 * _fresh(ages["fvg_s"]), 0.5 * _fresh(ages["div_s"])])
    long_score = 100 * trig_l * (0.55 + 0.45 * ctx_l)
    short_score = 100 * trig_s * (0.55 + 0.45 * ctx_s)

    notes = []
    if _fresh(ages["sig_l"]) > 0:
        notes.append(f"VOB LONG: OB alcista confirmado ({ob_bull['buy_share'] * 100:.0f}% compra, hace {ages['sig_l']} velas)")
    elif _fresh(ages["ob_l"]) > 0:
        notes.append("OB alcista (sin pasar todos los filtros)")
    if _fresh(ages["sig_s"]) > 0:
        notes.append(f"VOB SHORT: OB bajista confirmado ({(1 - ob_bear['buy_share']) * 100:.0f}% venta, hace {ages['sig_s']} velas)")
    elif _fresh(ages["ob_s"]) > 0:
        notes.append("OB bajista (sin pasar todos los filtros)")
    if _fresh(ages["fvg_l"]) > 0:
        notes.append("FVG alcista")
    if _fresh(ages["fvg_s"]) > 0:
        notes.append("FVG bajista")
    if _fresh(ages["div_l"]) > 0:
        notes.append("divergencia CVD alcista")
    if _fresh(ages["div_s"]) > 0:
        notes.append("divergencia CVD bajista")

    zone = "PREMIUM" if price > eq_now else "DESCUENTO" if price < eq_now else "EQ"
    return {
        "long": round(long_score, 1), "short": round(short_score, 1),
        "diag": {"zone": zone, "rel_vol": round(rv3, 2), "cvd_slope": round(slope_n, 3),
                 "delta3": round(d3, 3), **{k: a for k, a in ages.items()}},
        "notes": notes,
    }
