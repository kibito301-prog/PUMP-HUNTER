import numpy as np
import pandas as pd


def ramp(x, lo, hi):
    """Lineal 0..1: 0 si x<=lo, 1 si x>=hi. NaN -> 0."""
    v = (float(x) - lo) / (hi - lo)
    if v != v:
        return 0.0
    return float(min(1.0, max(0.0, v)))


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rsi(close, n=14):
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    out = out.where(dn != 0, 100.0)
    return out.fillna(50.0)


def atr(df, n=14):
    pc = df.close.shift(1)
    tr = pd.concat([df.high - df.low, (df.high - pc).abs(), (df.low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def adx(df, n=14):
    up = df.high.diff()
    dn = -df.low.diff()
    plus = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    minus = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    a = atr(df, n).replace(0, np.nan)
    pdi = 100 * plus.ewm(alpha=1 / n, adjust=False).mean() / a
    mdi = 100 * minus.ewm(alpha=1 / n, adjust=False).mean() / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    adx_ = dx.ewm(alpha=1 / n, adjust=False).mean()
    return adx_.fillna(0.0), pdi.fillna(0.0), mdi.fillna(0.0)


def bollinger(close, n=20, k=2.0):
    basis = close.rolling(n).mean()
    dev = k * close.rolling(n).std(ddof=0)
    return basis, basis + dev, basis - dev


def keltner(df, n=20, mult=1.5):
    mid = ema(df.close, n)
    a = atr(df, n)
    return mid + mult * a, mid - mult * a


def linreg_last(series, n):
    """Valor de la regresión lineal en la última vela de la ventana (como ta.linreg(x, n, 0))."""
    x = np.arange(n, dtype=float)
    xm = x.mean()
    xv = ((x - xm) ** 2).sum()

    def f(y):
        ym = y.mean()
        slope = ((x - xm) * (y - ym)).sum() / xv
        return ym + slope * (n - 1 - xm)

    return series.rolling(n).apply(f, raw=True)


def slope_atr(series, atr_val, n=5):
    """Pendiente por vela de una serie, normalizada por ATR (comparable entre activos)."""
    if atr_val is None or atr_val <= 0 or len(series) <= n:
        return 0.0
    return float((series.iloc[-1] - series.iloc[-1 - n]) / (n * atr_val))


def ut_bot(df, key=2.0, n=10):
    """UT Bot (trailing stop ATR). Devuelve (serie stop, posición 1/-1/0, velas desde el último giro)."""
    nloss = (atr(df, n) * key).values
    close = df.close.values
    stop = np.zeros(len(close))
    pos = 0
    last_flip = None
    prev = 0.0
    for i in range(len(close)):
        c = close[i]
        c1 = close[i - 1] if i > 0 else None
        if c1 is not None and c > prev and c1 > prev:
            s = max(prev, c - nloss[i])
        elif c1 is not None and c < prev and c1 < prev:
            s = min(prev, c + nloss[i])
        else:
            s = c - nloss[i] if c > prev else c + nloss[i]
        if c1 is not None and c1 < prev and c > prev:
            pos, last_flip = 1, i
        elif c1 is not None and c1 > prev and c < prev:
            pos, last_flip = -1, i
        stop[i] = s
        prev = s
    age = (len(close) - 1 - last_flip) if last_flip is not None else 999
    return stop, pos, age


def pivot_idx(values, left, right, high=True):
    v = np.asarray(values, dtype=float)
    out = []
    for i in range(left, len(v) - right):
        w = v[i - left:i + right + 1]
        if high:
            if v[i] == w.max() and (v[i - left:i] <= v[i]).all() and (v[i + 1:i + right + 1] < v[i]).all():
                out.append(i)
        else:
            if v[i] == w.min() and (v[i - left:i] >= v[i]).all() and (v[i + 1:i + right + 1] > v[i]).all():
                out.append(i)
    return out


def vwap_day(df):
    day = (df.ts // 86_400_000)
    tp = (df.high + df.low + df.close) / 3
    pv = (tp * df.volume).groupby(day).cumsum()
    vv = df.volume.groupby(day).cumsum()
    return pv / vv.replace(0, np.nan)
