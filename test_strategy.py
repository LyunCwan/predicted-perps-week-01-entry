"""Offline checks for the Lyun Steady Perps strategy (no network)."""

from strategy import (GROSS_PROBE, GROSS_STRONG, SYMBOLS, WEIGHTS, chunks,
                      direction, exit_reason, flip_reason, momentum, regime,
                      round_qty, symbol_signal, tranche_due_count,
                      tranche_target_notional)


def approx(a, b, tol=1e-9):
    assert abs(a - b) <= tol, (a, b)


def main():
    # Perp purity: every traded symbol is a Hyperliquid perp, weights sum 1.
    assert all(s.endswith("-PERP.HYPERLIQUID") for s in SYMBOLS)
    approx(sum(WEIGHTS.values()), 1.0)

    # Momentum / signal / direction.
    approx(momentum([100.0] * 30, 6), 0.0)
    assert momentum([100.0] * 24 + [110.0], 24) > 0.09
    assert direction(0.01) == 1 and direction(-0.01) == -1
    assert symbol_signal([100.0] * 30) == 0.0

    # Regime gross stays inside the conservative 8-16% band.
    assert regime({}) == ("probe", GROSS_PROBE)
    assert regime({"BTC-PERP.HYPERLIQUID": 0.02})[1] == GROSS_STRONG
    assert 0.08 <= regime({"BTC-PERP.HYPERLIQUID": 0.006})[1] <= 0.16

    # Tranches: none before 00:10 UTC, all four by 18:10 UTC.
    assert tranche_due_count(0, 5) == 0
    assert tranche_due_count(0, 10) == 1
    assert tranche_due_count(13, 0) == 3
    assert tranche_due_count(18, 10) == 4

    # Sizing: one BTC tranche at 12% gross on $100k, chunked <= $400,
    # and a full day of tranches never exceeds the gross cap.
    approx(tranche_target_notional("BTC-PERP.HYPERLIQUID", 100000, 0.12),
           100000 * 0.12 * 0.45 / 4)
    parts = chunks(1350.0)
    assert all(p <= 400.0 for p in parts) and sum(parts) <= 1350.0
    assert chunks(10.0) == []

    # Equity exits.
    assert exit_reason(99600, 100000, 100000, True) is not None  # stop
    assert exit_reason(100400, 100000, 100400, True) is not None  # lock
    assert exit_reason(100050, 100000, 100250, True) is not None  # trail
    assert exit_reason(100100, 100000, 100150, True) is None
    assert exit_reason(99000, 100000, 100000, False) is None

    # Momentum flip only when the whole held book is against the tape.
    pos = {"BTC-PERP.HYPERLIQUID": 0.1, "ETH-PERP.HYPERLIQUID": 1.0}
    assert flip_reason(pos, {"BTC-PERP.HYPERLIQUID": -0.02,
                             "ETH-PERP.HYPERLIQUID": -0.02}) is not None
    assert flip_reason(pos, {"BTC-PERP.HYPERLIQUID": 0.02,
                             "ETH-PERP.HYPERLIQUID": -0.02}) is None
    assert flip_reason({}, {"BTC-PERP.HYPERLIQUID": -0.02}) is None

    # Venue qty steps: BTC 0.00001, ETH 0.0001, SOL 0.01.
    approx(round_qty("BTC-PERP.HYPERLIQUID", 0.008107), 0.00811)
    approx(round_qty("ETH-PERP.HYPERLIQUID", 0.25335056), 0.2534)
    approx(round_qty("SOL-PERP.HYPERLIQUID", 6.67556742), 6.68)

    print("all strategy checks pass")


if __name__ == "__main__":
    main()
