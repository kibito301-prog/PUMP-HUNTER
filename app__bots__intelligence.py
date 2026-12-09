"""Funding, open interest (si hay soporte) y contexto de mercado (BTC). Si falta un dato, se marca y es neutro."""
import logging
from collections import defaultdict, deque

from ..exchange import fetch_df
from ..indicators import ramp

NAME = "intelligence"
log = logging.getLogger("intelligence")
_oi_hist = defaultdict(lambda: deque(maxlen=20))


def prepare(ex, cfg):
    ctx = {"ex": ex, "btc_1h": None}
    try:
        sym = next((s for s in (f"BTC/{cfg.quote}:{cfg.quote}", f"BTC/{cfg.quote}") if s in ex.markets), None)
        if sym:
            df = fetch_df(ex, sym, cfg.timeframe, 60)
            ctx["btc_1h"] = float(df.close.iloc[-1] / df.close.iloc[-13] - 1) * 100
    except Exception as e:
        log.warning("Contexto BTC no disponible: %s", type(e).__name__)
    return ctx


def analyze(df, ctx, sym):
    ex = ctx["ex"]
    missing, notes = [], []

    funding = None
    try:
        fr = ex.fetch_funding_rate(sym)
        funding = fr.get("fundingRate")
        funding = float(funding) if funding is not None else None
    except Exception:
        pass
    if funding is None:
        missing.append("funding")

    oi_chg = None
    try:
        if ex.has.get("fetchOpenInterest"):
            oi = ex.fetch_open_interest(sym)
            val = oi.get("openInterestValue") or oi.get("openInterestAmount")
            if val:
                hist = _oi_hist[sym]
                hist.append(float(val))
                if len(hist) >= 3 and hist[0] > 0:
                    oi_chg = hist[-1] / hist[0] - 1
    except Exception:
        pass
    if oi_chg is None:
        missing.append("open_interest")

    btc = ctx.get("btc_1h")
    if btc is None:
        missing.append("btc")
    alt_1h = float(df.close.iloc[-1] / df.close.iloc[-13] - 1) * 100 if len(df) >= 14 else None
    rs = None if (btc is None or alt_1h is None) else alt_1h - btc   # fuerza relativa vs BTC (puntos %)

    f_ok = 0.5 if funding is None else (1 - ramp(funding, 0.0003, 0.0015))
    f_crowded = 0.5 if funding is None else ramp(funding, 0.0003, 0.0015)
    oi_up = 0.5 if oi_chg is None else ramp(oi_chg, 0.0, 0.08)
    btc_ok = 0.5 if btc is None else ramp(btc, -1.5, 0.5)
    btc_weak = 0.5 if btc is None else ramp(-btc, 0.0, 2.0)

    rs_ok = 0.5 if rs is None else (ramp(rs, 0.2, 2.0) if (alt_1h or 0) > 0 else 0.0)
    rs_weak = 0.5 if rs is None else ramp(-rs, 0.0, 2.0)

    long_score = 100 * (0.30 * f_ok + 0.20 * oi_up + 0.20 * btc_ok + 0.30 * rs_ok)
    short_score = 100 * (0.45 * f_crowded + 0.15 * oi_up + 0.20 * btc_weak + 0.20 * rs_weak)

    crowded_long = funding is not None and funding >= 0.001
    if crowded_long:
        notes.append(f"funding alto {funding * 100:.3f}%")
    if rs is not None and rs >= 1.0 and (alt_1h or 0) > 0:
        notes.append(f"fuerza relativa +{rs:.1f}% vs BTC")
    if btc is not None and btc <= -1.5:
        notes.append(f"BTC cae {btc:.1f}%/1h")
    return {
        "long": round(long_score, 1), "short": round(short_score, 1),
        "diag": {"funding": funding, "oi_change": None if oi_chg is None else round(oi_chg, 4),
                 "btc_1h": None if btc is None else round(btc, 2),
                 "rel_strength": None if rs is None else round(rs, 2),
                 "funding_extreme_long": bool(crowded_long), "missing": missing},
        "notes": notes,
    }
