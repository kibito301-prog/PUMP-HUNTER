"""Volumen relativo, aceleración y presión compradora/vendedora."""
from ..indicators import ramp

NAME = "volume"


def prepare(ex, cfg):
    return {}


def analyze(df, ctx, sym):
    if len(df) < 60:
        return None
    vol = df.volume
    base = max(float(vol.iloc[-21:-1].mean()), 1e-12)
    rv = float(vol.iloc[-1]) / base
    rv3 = float(vol.iloc[-3:].mean()) / base
    prev3 = max(float(vol.iloc[-6:-3].mean()), 1e-12)
    accel = float(vol.iloc[-3:].mean()) / prev3

    last3 = df.iloc[-3:]
    rng = (last3.high - last3.low).replace(0, float("nan"))
    pressure_up = float(((last3.close - last3.low) / rng).fillna(0.5).mean())
    upper_wick = float(((last3.high - last3[["open", "close"]].max(axis=1)) / rng).fillna(0).mean())
    gain36 = float(df.close.iloc[-1] / df.close.iloc[-37] - 1)
    ext = ramp(gain36, 0.05, 0.20)

    long_score = 100 * (0.45 * ramp(rv3, 1.0, 3.0) + 0.25 * ramp(accel, 1.0, 2.0)
                        + 0.20 * pressure_up + 0.10 * ramp(rv, 1.0, 4.0))
    # un pump ya muy extendido no es entrada long
    long_score *= 1 - 0.5 * ramp(gain36, 0.15, 0.35)

    short_base = (0.35 * ramp(rv3, 1.5, 4.0) + 0.25 * (1 - pressure_up)
                  + 0.25 * ext + 0.15 * ramp(upper_wick, 0.2, 0.6))
    short_score = 100 * short_base * (0.25 + 0.75 * ext)

    notes = []
    if rv3 >= 2:
        notes.append(f"RVOL x{rv3:.1f}")
    return {
        "long": round(long_score, 1), "short": round(short_score, 1),
        "diag": {"rvol": round(rv, 2), "rvol3": round(rv3, 2), "accel": round(accel, 2),
                 "pressure_up": round(pressure_up, 2), "gain36": round(gain36, 4)},
        "notes": notes,
    }
