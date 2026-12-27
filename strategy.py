"""Lyun Steady Perps: sizing and signals for predicted-perps-week-01.

The race is scored by annualized MPPM(gamma=10) over eight UTC
calendar-day splits (2026-12-26 partial through 2027-01-02 partial).
Gamma=10 punishes variance roughly five times as hard as it rewards
mean return, and a liquidation scores the -100 floor, so this bot is
built to make many small, bounded, roughly symmetric days rather than
to win any single day:

* Crypto perpetuals only (BTC/ETH/SOL-PERP.HYPERLIQUID). Spot symbols
  never appear in a race order, which keeps out_of_class_fills at 0.
* Small gross exposure, 8-16% of the $100k paper equity depending on
  trend strength. At 16% gross a 2% adverse crypto day costs about
  0.32% of equity before the daily stop cuts it -- painful, not fatal,
  and nowhere near a liquidation at 5x-capped venue leverage.
* Direction follows each symbol's own 6h/24h momentum, so the book can
  be long BTC and short SOL on the same day; in chop it still holds a
  small probe book in the direction of the weaker signal instead of
  sitting flat, because a flat day is a guaranteed zero split while a
  tiny book keeps the fill count and optionality alive.
* Four tranches a day (00/06/12/18 UTC) average the entry instead of
  guessing one print, and every order is chunked to at most $400
  notional because much larger market orders partially fill here.
* Each UTC day is bounded: -0.30% hard stop, +0.35% profit lock, and
  a trailing lock that arms at +0.20% and flattens if the day gives
  back to +0.07%. Positions flatten at 23:35 UTC so the split return
  is locked before midnight and funding/overnight gaps do not leak
  into the next split unobserved.
"""

from __future__ import annotations

# Perp symbol -> share of gross exposure. BTC dominates (deepest book,
# lowest vol), SOL is smallest (highest vol of the three).
WEIGHTS = {
    "BTC-PERP.HYPERLIQUID": 0.45,
    "ETH-PERP.HYPERLIQUID": 0.33,
    "SOL-PERP.HYPERLIQUID": 0.22,
}
SYMBOLS = tuple(WEIGHTS)

# Gross exposure (fraction of equity) by trend regime.
GROSS_STRONG = 0.16   # clear 6h+24h trend: full small book
GROSS_TREND = 0.12    # ordinary trend
GROSS_PROBE = 0.08    # chop / weak signal: fills + optionality, tiny risk

TRANCHE_HOURS_UTC = (0, 6, 12, 18)  # four entries a day, 10 min past
ORDER_CHUNK_USD = 400.0
MIN_ORDER_USD = 25.0

# Venue quantity steps per perp; an off-step qty is refused (422
# qty_increment), so every order qty is rounded to its step first.
QTY_INCREMENTS = {
    "BTC-PERP.HYPERLIQUID": 0.00001,
    "ETH-PERP.HYPERLIQUID": 0.0001,
    "SOL-PERP.HYPERLIQUID": 0.01,
}


def round_qty(symbol, qty):
    """Round qty to the venue step for symbol (nearest step, >= 0)."""
    step = QTY_INCREMENTS.get(symbol)
    if not step:
        return qty
    return round(round(qty / step) * step, 10)

# Equity exits, measured against equity at the start of the UTC day.
DAILY_STOP_FRAC = 0.0030    # flatten at -0.30% on the day
PROFIT_LOCK_FRAC = 0.0035   # flatten at +0.35% on the day
TRAIL_ARM_FRAC = 0.0020     # trailing lock arms at +0.20%
TRAIL_EXIT_FRAC = 0.0007    # ... and flattens if back to +0.07%
PEAK_DD_STOP_FRAC = 0.0030  # flatten after -0.30% from the day peak

# A held book whose aggregate 6h momentum has flipped this far against
# it is flattened for the day instead of being averaged into.
FLIP_EXIT = 0.008


def momentum(closes, bars):
    """Fractional return over the last `bars` closes (0 if too short)."""
    if not closes or len(closes) <= bars or closes[-bars - 1] <= 0:
        return 0.0
    return closes[-1] / closes[-bars - 1] - 1.0


def symbol_signal(closes):
    """Blended 6h/24h momentum for one symbol; sign gives direction."""
    return 0.65 * momentum(closes, 6) + 0.35 * momentum(closes, 24)


def direction(signal):
    """+1 long, -1 short. Zero signal defaults long (drift is positive
    more often than not, and the probe book is tiny either way)."""
    return 1 if signal >= 0 else -1


def regime(signals):
    """Return (name, gross) from the mean absolute signal strength."""
    if not signals:
        return "probe", GROSS_PROBE
    strength = sum(abs(s) for s in signals.values()) / len(signals)
    if strength >= 0.012:
        return "strong", GROSS_STRONG
    if strength >= 0.004:
        return "trend", GROSS_TREND
    return "probe", GROSS_PROBE


def tranche_due_count(hour_utc, minute_utc):
    """How many of today's tranches should be in by this UTC time."""
    now_min = hour_utc * 60 + minute_utc
    return sum(1 for h in TRANCHE_HOURS_UTC if now_min >= h * 60 + 10)


def tranche_target_notional(symbol, equity, gross):
    """Signed target notional for one tranche of one symbol is built by
    the caller from direction(); this is the unsigned tranche size."""
    return equity * gross * WEIGHTS[symbol] / len(TRANCHE_HOURS_UTC)


def chunks(notional):
    """Split a notional into venue-sized chunks (each <= $400)."""
    out = []
    left = abs(notional)
    while left >= MIN_ORDER_USD:
        take = min(left, ORDER_CHUNK_USD)
        out.append(take)
        left -= take
    return out


def exit_reason(equity, day_start_equity, day_peak_equity, has_position):
    """Return a flatten reason or None, from venue-marked equity."""
    if not has_position or day_start_equity <= 0:
        return None
    day_ret = equity / day_start_equity - 1.0
    if day_ret <= -DAILY_STOP_FRAC:
        return "daily stop -0.30%"
    if day_ret >= PROFIT_LOCK_FRAC:
        return "profit lock +0.35%"
    if day_peak_equity > day_start_equity and \
            equity <= day_peak_equity * (1.0 - PEAK_DD_STOP_FRAC):
        return "peak drawdown stop -0.30%"
    if day_peak_equity >= day_start_equity * (1.0 + TRAIL_ARM_FRAC) and \
            day_ret <= TRAIL_EXIT_FRAC:
        return "trailing lock"
    return None


def flip_reason(positions, signals):
    """Flatten if the held book's momentum has flipped hard against it.

    positions: symbol -> signed qty. signals: symbol -> blended signal.
    Weighted by absolute signal so one noisy name cannot eject the book.
    """
    held = [(sym, qty) for sym, qty in positions.items() if qty]
    if not held:
        return None
    against = 0.0
    total = 0.0
    for sym, qty in held:
        sig = signals.get(sym, 0.0)
        total += abs(sig)
        if (qty > 0) != (sig >= 0):
            against += abs(sig)
    if total > 0 and against / total > 0.8 and total / len(held) > FLIP_EXIT:
        return "momentum flip"
    return None
