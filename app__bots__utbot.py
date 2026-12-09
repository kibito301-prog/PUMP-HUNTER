"""UT Bot + Bollinger (5m). Port del indicador Pine 'UT Bot + Bollinger Combo'.

Señal = giro del trailing stop UT + precio del lado correcto de la media Bollinger.
Salida/consumo = cruce de la banda 2SD o giro contrario del UT.
Es un bot de EVENTOS: puntúa alto cuando el giro es reciente y sigue vivo (no se ha
agotado en 2SD ni se ha girado en contra). Fuera de un giro reciente solo aporta una
puntuación baja de continuación de tendencia.
"""
import numpy as np

from ..config import env_b, env_f, env_i
from ..indicators import atr, ramp

NAME = "utbot"
CANDLES = 200  # historial extra para que el trailing stop converja

UT_KEY = env_f("UT_KEY", 2.0)         # sensibilidad (x ATR)
UT_ATR = env_i("UT_ATR", 10)          # periodo ATR del stop
BB_LEN = env_i("BB_LEN", 20)          # longitud Bollinger
SD1 = env_f("BB_SD1", 2.0)            # banda 1 (salida / extensión)
SD2 = env_f("BB_SD2", 3.0)            # banda 2 (reversión)
USE_REV = env_b("UT_REVERSAL", False)  # entradas de reversión en 3SD (más señales, más falsas)
MAX_AGE = 5                           # velas: a partir de aquí la señal ya no puntúa


def prepare(ex, cfg):
    return {}


def _ut_series(close, nloss):
    """Replica el trailing stop y la posición del Pine, vela a vela."""
    n = len(close)
    stop = np.full(n, np.nan)
    pos = np.zeros(n, dtype=int)
    buy = np.zeros(n, dtype=bool)
    sell = np.zeros(n, dtype=bool)
    prev_stop = 0.0  # nz(stop[1]) en la primera vela
    cur_pos = 0
    for i in range(n):
        c = close[i]
        c1 = close[i - 1] if i > 0 else np.nan
        nl = nloss[i]
        if c > prev_stop and c1 > prev_stop:
            s = max(prev_stop, c - nl)
        elif c < prev_stop and c1 < prev_stop:
            s = min(prev_stop, c + nl)
        else:
            s = c - nl if c > prev_stop else c + nl
        new_pos = cur_pos
        if c1 < prev_stop and c > prev_stop:
            new_pos = 1
        elif c1 > prev_stop and c < prev_stop:
            new_pos = -1
        buy[i] = new_pos == 1 and cur_pos != 1
        sell[i] = new_pos == -1 and cur_pos != -1
        cur_pos = new_pos
        pos[i] = cur_pos
        stop[i] = s
        prev_stop = s
    return stop, pos, buy, sell


def _age(mask):
    """Velas desde el último True (0 = última vela cerrada). None si no hay."""
    idx = np.flatnonzero(mask)
    return None if idx.size == 0 else len(mask) - 1 - int(idx[-1])


def _fresh(age):
    return 0.0 if age is None else 1.0 - ramp(age, 1, MAX_AGE)


def analyze(df, ctx, sym):
    if len(df) < max(60, BB_LEN + 20):
        return None
    close = df.close.to_numpy(float)
    atr_s = atr(df, UT_ATR).to_numpy(float)
    nloss = UT_KEY * atr_s
    stop, pos, ut_buy, ut_sell = _ut_series(close, nloss)

    cs = df.close
    basis = cs.rolling(BB_LEN).mean().to_numpy(float)
    dev = cs.rolling(BB_LEN).std(ddof=0).to_numpy(float)  # ta.stdev de Pine es poblacional
    up1, lo1 = basis + SD1 * dev, basis - SD1 * dev
    up2, lo2 = basis + SD2 * dev, basis - SD2 * dev

    prev = np.r_[np.nan, close[:-1]]
    with np.errstate(invalid="ignore"):
        cross_up = lambda x: (close > x) & (prev <= np.r_[np.nan, x[:-1]])    # noqa: E731
        cross_dn = lambda x: (close < x) & (prev >= np.r_[np.nan, x[:-1]])    # noqa: E731
        long_trend = ut_buy & (close > basis)
        short_trend = ut_sell & (close < basis)
        long_rev = cross_up(lo2) if USE_REV else np.zeros(len(close), bool)
        short_rev = cross_dn(up2) if USE_REV else np.zeros(len(close), bool)
        long_sig = long_trend | long_rev
        short_sig = short_trend | short_rev
        exit_long = cross_up(up1) | ut_sell
        exit_short = cross_dn(lo1) | ut_buy

    price = float(close[-1])
    a_now = float(atr_s[-1])
    b_now, d_now, stop_now = float(basis[-1]), float(dev[-1]), float(stop[-1])
    if not (a_now > 0) or b_now != b_now:
        return None
    z = (price - b_now) / d_now if d_now > 0 else 0.0
    pos_now = int(pos[-1])

    def alive(sig, exit_):
        """Viva = sin salida (2SD o giro contrario) desde la propia vela de la señal en adelante.
        Si la vela del giro ya perfora 2SD, el Pine dibujaría BUY y EXIT a la vez: se considera consumida."""
        idx = np.flatnonzero(sig)
        if idx.size == 0:
            return None, False
        s = int(idx[-1])
        return len(sig) - 1 - s, not exit_[s:].any()

    age_l, alive_l = alive(long_sig, exit_long)
    age_s, alive_s = alive(short_sig, exit_short)

    # --- LONG
    trig_l = _fresh(age_l) if alive_l else 0.0
    cont_l = 1.0 if (pos_now == 1 and price > b_now) else 0.0
    room_l = 1 - ramp(z, 1.2, 2.0) if z > 0 else 0.0
    early_l = 1 - ramp((price - stop_now) / (UT_KEY * a_now), 1.0, 2.5) if stop_now < price else 0.0
    long_score = 100 * (0.60 * trig_l + 0.40 * cont_l * (0.5 * room_l + 0.5 * early_l))

    # --- SHORT (simétrico)
    trig_s = _fresh(age_s) if alive_s else 0.0
    cont_s = 1.0 if (pos_now == -1 and price < b_now) else 0.0
    room_s = 1 - ramp(-z, 1.2, 2.0) if z < 0 else 0.0
    early_s = 1 - ramp((stop_now - price) / (UT_KEY * a_now), 1.0, 2.5) if stop_now > price else 0.0
    short_score = 100 * (0.60 * trig_s + 0.40 * cont_s * (0.5 * room_s + 0.5 * early_s))

    notes = []
    if trig_l > 0:
        notes.append(f"UT BUY hace {age_l} velas")
    if trig_s > 0:
        notes.append(f"UT SELL hace {age_s} velas")
    return {
        "long": round(long_score, 1), "short": round(short_score, 1),
        "diag": {"ut_pos": pos_now, "stop": round(stop_now, 8), "z": round(z, 2),
                 "buy_age": age_l, "sell_age": age_s,
                 "exit_long": bool(exit_long[-1]), "exit_short": bool(exit_short[-1])},
        "notes": notes,
    }
