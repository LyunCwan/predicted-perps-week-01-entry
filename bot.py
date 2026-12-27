"""Live runner for Lyun Steady Perps (predicted-perps-week-01).

Runs on the entrant's own machine, never in the grading sandbox.
Reads CT_API_KEY and COMMIT8 from the environment (the key is never
committed), tags every race order mf1.<commit8>.<n> with a persisted
monotonic counter, and trades crypto perpetuals only
(BTC/ETH/SOL-PERP.HYPERLIQUID, asset_class "crypto") so the window
held to instrument_type=perp stays pure. The only spot symbol this
project ever touches is the far-below-touch BTC-USD bind order in
bind.py, which never fills.

Prices for sizing come from Kraken's public hourly OHLC (predicted.gg
serves no market data); the venue marks equity and positions itself,
and every exit decision reads venue-marked equity. State (order
counter, per-day tranches/lock/start/peak) is persisted atomically so
a restart resumes instead of reusing a client_order_id or re-entering
a finished tranche. Positions flatten at 23:35 UTC daily and finally
before the 2027-01-02T23:48Z deadline.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strategy import (SYMBOLS, chunks, direction, exit_reason, flip_reason,
                      regime, round_qty, symbol_signal, tranche_due_count,
                      tranche_target_notional)

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
KEY = os.environ["CT_API_KEY"]
COMMIT8 = os.environ["COMMIT8"]
STATE_FILE = os.environ.get("BOT_STATE", "bot-state.json")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "Chrome/131.0 Safari/537.36")
KRAKEN = {"BTC-PERP.HYPERLIQUID": "XBTUSD",
          "ETH-PERP.HYPERLIQUID": "ETHUSD",
          "SOL-PERP.HYPERLIQUID": "SOLUSD"}
RACE_END = datetime(2027, 1, 2, 23, 48, tzinfo=timezone.utc)
FINAL_FLATTEN = datetime(2027, 1, 2, 23, 30, tzinfo=timezone.utc)


def log(*args):
    print(datetime.now(timezone.utc).isoformat(), *args, flush=True)


def http(method, url, body=None, auth=False):
    args = ["curl", "-sS", "-m", "30", "-w", "\n%{http_code}", "-X", method,
            url, "-H", f"User-Agent: {UA}"]
    if auth:
        args += ["-H", f"Authorization: Bearer {KEY}"]
    if body is not None:
        args += ["-H", "Content-Type: application/json", "-d",
                 json.dumps(body)]
    out = subprocess.run(args, capture_output=True, text=True).stdout
    text, _, code = out.rpartition("\n")
    try:
        return int(code), json.loads(text)
    except (ValueError, json.JSONDecodeError):
        return 0, {}


class Bot:
    def __init__(self):
        if os.path.exists(STATE_FILE):
            self.state = json.load(open(STATE_FILE))
        else:
            self.state = {"n": 0, "days": {}}
        self.save()

    def save(self):
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(self.state, fh, indent=2)
        os.replace(tmp, STATE_FILE)

    def account_equity(self):
        _, data = http("GET", f"{API}/v1/account", auth=True)
        try:
            return float(data.get("equity"))
        except (TypeError, ValueError):
            return None

    def positions(self):
        """symbol -> signed qty (shorts are negative)."""
        _, data = http("GET", f"{API}/v1/positions", auth=True)
        out = {}
        for p in data.get("items", []) if isinstance(data, dict) else []:
            try:
                qty = float(p.get("qty") or 0)
            except (TypeError, ValueError):
                continue
            if qty and p.get("symbol"):
                out[p["symbol"]] = qty
        return out

    def hourly_closes(self):
        closes = {}
        for symbol in SYMBOLS:
            _, data = http("GET", "https://api.kraken.com/0/public/OHLC"
                           f"?pair={KRAKEN[symbol]}&interval=60")
            try:
                rows = next(iter(data["result"].values()))
                closes[symbol] = [float(r[4]) for r in rows]
            except Exception as exc:
                log("kraken fail", symbol, type(exc).__name__)
        return closes

    def order(self, symbol, side, qty):
        qty = round_qty(symbol, qty)  # off-step qty is refused by venue
        if qty <= 0:
            log("ORDER SKIPPED zero after step rounding", symbol)
            return {}
        self.state["n"] += 1
        self.save()
        oid = f"mf1.{COMMIT8}.{self.state['n']}"
        body = {"client_order_id": oid, "symbol": symbol,
                "asset_class": "crypto", "side": side,
                "qty": f"{qty:.8f}".rstrip("0").rstrip("."),
                "type": "market", "time_in_force": "gtc"}
        code, data = http("POST", f"{API}/v1/orders", body, auth=True)
        order = data.get("order", data) if isinstance(data, dict) else {}
        log("ORDER", oid, side, symbol, body["qty"], "HTTP", code,
            order.get("status"), "filled", order.get("filled_qty"))
        return order

    def flatten(self, reason, closes):
        pos = self.positions()
        for symbol, qty in sorted(pos.items()):
            price = (closes.get(symbol) or [0])[-1]
            if price <= 0:
                continue
            side = "sell" if qty > 0 else "buy"  # cover shorts, sell longs
            left = abs(qty)
            while left * price >= 25.0:
                take = min(left, 400.0 / price)
                self.order(symbol, side, take)
                left -= take
                time.sleep(2)
        log("FLATTENED", reason, "equity", self.account_equity())

    def enter_tranche(self, closes, signals, gross):
        equity = self.account_equity()
        if not equity:
            return False
        for symbol in SYMBOLS:
            price = (closes.get(symbol) or [0])[-1]
            if price <= 0:
                continue
            side = "buy" if direction(signals.get(symbol, 0.0)) > 0 else "sell"
            notional = tranche_target_notional(symbol, equity, gross)
            for chunk in chunks(notional):
                self.order(symbol, side, chunk / price)
                time.sleep(2)
        return True

    def tick(self, now):
        equity = self.account_equity()
        if not equity:
            log("tick skipped: account unavailable")
            return
        day_key = now.date().isoformat()
        day = self.state["days"].setdefault(
            day_key, {"tranches": 0, "start_equity": equity,
                      "peak_equity": equity, "locked": False})
        day["peak_equity"] = max(day["peak_equity"], equity)
        self.save()
        pos = self.positions()
        closes = self.hourly_closes()
        signals = {s: symbol_signal(closes.get(s, [])) for s in SYMBOLS}
        reg, gross = regime(signals)
        log(f"tick equity={equity:.2f} day_ret="
            f"{equity / day['start_equity'] - 1:+.4%} regime={reg} "
            f"gross={gross:.0%} tranches={day['tranches']} "
            f"locked={day['locked']} pos="
            f"{ {s: round(q, 6) for s, q in pos.items()} } "
            f"signals={ {s: round(v * 100, 3) for s, v in signals.items()} }")

        if pos and now >= FINAL_FLATTEN:
            self.flatten("final flatten before deadline", closes)
            day["locked"] = True
            self.save()
            return
        # Daily flatten 23:35 UTC locks the split before midnight.
        if pos and (now.hour, now.minute) >= (23, 35):
            self.flatten("daily 23:35 flatten", closes)
            day["locked"] = True
            self.save()
            return
        reason = exit_reason(equity, day["start_equity"],
                             day["peak_equity"], bool(pos))
        if reason is None and pos:
            reason = flip_reason(pos, signals)
        if reason:
            self.flatten(reason, closes)
            day["locked"] = True
            self.save()
            return
        if day["locked"]:
            # A lock must mean flat: if a flatten order only partially
            # filled, keep retrying the residual instead of carrying it
            # into the next split.
            if pos:
                self.flatten("locked residual", closes)
            return
        if len(closes) < len(SYMBOLS):
            log("tranche deferred: missing Kraken closes")
            return
        due = tranche_due_count(now.hour, now.minute)
        while day["tranches"] < due:
            log(f"entering tranche {day['tranches'] + 1}/{due} due")
            if not self.enter_tranche(closes, signals, gross):
                break
            day["tranches"] += 1
            self.save()

    def run(self):
        while True:
            now = datetime.now(timezone.utc)
            if now >= RACE_END:
                closes = self.hourly_closes()
                if self.positions():
                    self.flatten("race over", closes)
                log("race window over, equity", self.account_equity())
                return 0
            try:
                self.tick(now)
            except Exception as exc:  # survive API hiccups, keep racing
                log("ERR", type(exc).__name__, exc)
            time.sleep(180)


if __name__ == "__main__":
    sys.exit(Bot().run())
