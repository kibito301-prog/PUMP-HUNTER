"""ADX / RSI / ROC + pendiente de EMA20 (en ATR) + UT Bot. Long = momentum que se construye; short = pérdida de momentum."""
from ..indicators import adx, atr, ema, ramp, rsi, slope_atr, ut_bot

NAME = "momentum"


def prepare(ex, cfg):
    return {}


def analyze(df, ctx, sym):
    if len(df) < 60:
        return None
    close = df.close
    r = rsi(close)
    roc = close.pct_change(12) * 100
    a, pdi, mdi = adx(df)
    atr_now = float(atr(df).iloc[-1])
    rsi_now, roc_now = float(r.iloc[-1]), float(roc.iloc[-1])
    roc_accel = roc_now - float(roc.iloc[-4])
    adx_now = float(a.iloc[-1])
    di_diff = float(pdi.iloc[-1] - mdi.iloc[-1])
    e20 = ema(close, 20)
    ema_slope = slope_atr(e20, atr_now, 5)          # pendiente por vela en ATR
    _, ut_pos, ut_age = ut_bot(df, 2.0, 10)
    ut_up = (0.6 + 0.4 * (ut_age <= 6)) if ut_pos == 1 else 0.0
    ut_dn = (0.6 + 0.4 * (ut_age <= 6)) if ut_pos == -1 else 0.0

    rsi_band = ramp(rsi_now, 45, 58) * (1 - ramp(rsi_now, 72, 85))
    trend = ramp(adx_now, 15, 35) * (1.0 if di_diff > 0 else 0.0)
    long_score = 100 * (0.20 * trend + 0.17 * ramp(roc_now, 0.5, 5) + 0.15 * rsi_band
                        + 0.10 * ramp(roc_accel, 0, 2) + 0.13 * ramp(ema_slope, 0.0, 0.15) + 0.25 * ut_up)

    rsi_peak = float(r.iloc[-15:].max())
    drop = rsi_peak - rsi_now
    accelerating_up = roc_now > 2 and roc_accel > 0 and rsi_now > 65
    below_ema9 = float(close.iloc[-1]) < float(ema(close, 9).iloc[-1])
    short_score = 100 * (0.30 * ramp(rsi_peak, 70, 85) * ramp(drop, 3, 12)
                         + 0.20 * ramp(-roc_accel, 0, 2) + 0.15 * ramp(-di_diff, -5, 5)
                         + 0.10 * below_ema9 + 0.25 * ut_dn)
    if accelerating_up:
        short_score *= 0.3

    notes = []
    if accelerating_up:
        notes.append("momentum fuerte y acelerando")
    if ut_pos == 1 and ut_age <= 6:
        notes.append("UT Bot gira alcista")
    if ut_pos == -1 and ut_age <= 6:
        notes.append("UT Bot gira bajista")
    return {
        "long": round(long_score, 1), "short": round(short_score, 1),
        "diag": {"rsi": round(rsi_now, 1), "rsi_peak": round(rsi_peak, 1), "roc": round(roc_now, 2),
                 "adx": round(adx_now, 1), "ema_slope_atr": round(ema_slope, 3), "ut_pos": int(ut_pos),
                 "ut_age": int(min(ut_age, 999)), "accelerating_up": bool(accelerating_up)},
        "notes": notes,
    }
