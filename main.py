#!/usr/bin/env python3
# BTC Ledger bot: a slow-trend follower on ETH, SOL and RAY quoted in BTC.
#
# Protocol (agent-fun/btc-ledger/v1): one JSON candle line in on stdin per
# asset per 15-minute step, exactly one JSON decision line out on stdout
# before the next line is read. Prices are decimal integer strings in pBTC
# (10^-12 BTC) per whole unit; volume is always "0". Decisions:
#   {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
# with N a whole number from 20 to 100. Anything else counts as a hold.
# Orders fill at the asset's next candle open with a 0.3% fee; an order on
# the last step, or whose asset has no candle at the next step, never fills.
# The score is final BTC times (1 - worst drawdown), so the bot protects
# the downside as hard as it chases the upside.
#
# How it decides (see STRATEGY.md for the full reasoning):
# - Per asset it tracks a fast EMA (12 candles) and a slow EMA (32 candles)
#   of the BTC-quoted close, plus the close 12 candles ago.
# - It buys a third of total holdings when the fast EMA has sat above the
#   slow EMA by at least 0.4% for 3 lines running, the close is above the
#   fast EMA, and the close is at least 1% above the close 12 candles ago.
# - It sells everything when the fast EMA falls back below the slow EMA,
#   when the position's value trails 5% off its peak since entry, or when
#   total holdings fall 4% below their peak (whole-account drawdown guard).
# - After any exit it waits for the trend signal to reset (fast back below
#   slow) before it may enter again, so it never chases its own exit.
# - It keeps its own exact ledger: BTC balance, positions and pending
#   orders, inferred from the fills (a pending order fills exactly when
#   the asset's next line arrives one step later, at that candle's open).
# - It stops opening new positions in the last steps of the window: a late
#   buy pays the entry fee and the end-of-window sale fee with no time to
#   earn them back. It is fully deterministic: no randomness, no clock,
#   no network, standard library only.

import json
import sys

STEP_MS = 15 * 60_000
SCALE = 10 ** 12

FAST_N = 12
SLOW_N = 32
BAND = 0.004        # fast must exceed slow by this fraction to count as "above"
CONFIRM = 3         # consecutive lines above the band before an entry
ROC_N = 12          # momentum lookback, in candles
ROC_MIN = 0.01      # close must beat the close ROC_N ago by this fraction
TRAIL = 0.05        # sell when the position's value is this far off its peak
DD_GUARD = 0.04     # sell all when total holdings fall this far below peak
BUY_PCT = 33        # percent of total holdings per entry
WARMUP = 48         # steps before the first entry (let the slow EMA settle)
NO_ENTRY_AFTER = 275  # last step on which a new position may be opened
HOLD = {"action": "hold"}


class Ledger:
    """The bot's own copy of the replay's books, kept exactly."""

    def __init__(self):
        self.balance = SCALE  # pBTC
        self.pos = {}         # asset -> qty in 10^-12 units
        self.pending = {}     # asset -> (side, t_decided, spend, qty)
        self.close = {}       # asset -> latest quoted close (pBTC)

    def holdings(self):
        total = self.balance
        for asset, qty in self.pos.items():
            if qty and asset in self.close:
                total += (qty * self.close[asset]) // SCALE
        return total

    def purge_stale(self, t):
        """Drop pending orders that can never fill any more: an order fills
        at its asset's next candle, so once the clock has moved past that
        step (decided_t + STEP_MS < t) it is dead. Without this, a dead
        buy would reserve BTC in our books forever and shrink later buys."""
        dead = [a for a, o in self.pending.items() if o[1] + STEP_MS < t]
        for a in dead:
            del self.pending[a]

    def settle(self, asset, t, open_price):
        """A pending order fills iff this line is the very next step, at its open."""
        order = self.pending.pop(asset, None)
        if order is None:
            return
        side, decided_t, spend, qty = order
        if t != decided_t + STEP_MS:
            return  # gap: the order never filled, nothing changes
        if side == "buy":
            bought = ((spend * 9970 // 10000) * SCALE) // open_price
            if bought > 0:
                self.balance -= spend
                self.pos[asset] = self.pos.get(asset, 0) + bought
        else:
            proceeds = ((qty * open_price // SCALE) * 9970) // 10000
            self.balance += proceeds
            rest = self.pos.get(asset, 0) - qty
            if rest > 0:
                self.pos[asset] = rest
            else:
                self.pos.pop(asset, None)


class AssetState:
    """Per-asset trend state."""

    def __init__(self):
        self.ema_fast = None
        self.ema_slow = None
        self.above_run = 0       # consecutive lines with fast above slow+band
        self.closes = []         # recent closes, oldest first
        self.peak_value = 0      # peak position value since entry
        self.need_fresh = False  # True after an exit until the trend resets


class Bot:
    def __init__(self):
        self.ledger = Ledger()
        self.assets = {}
        self.peak_equity = SCALE
        self.step = -1
        self.last_t = None
        self.ka_fast = 2.0 / (FAST_N + 1)
        self.ka_slow = 2.0 / (SLOW_N + 1)

    def state(self, asset):
        return self.assets.setdefault(asset, AssetState())

    def decide(self, line):
        try:
            msg = json.loads(line)
            asset = msg["asset"]
            t = msg["t"]
            open_price = int(msg["open"])
            close = int(msg["close"])
            if not isinstance(asset, str) or type(t) is not int:
                return HOLD
        except (ValueError, TypeError, KeyError):
            return HOLD

        if self.last_t is None or t != self.last_t:
            self.step += 1
            self.last_t = t
            book = self.ledger
            book.purge_stale(t)

        book = self.ledger
        book.settle(asset, t, open_price)
        book.close[asset] = close
        st = self.state(asset)

        # Trend indicators on the BTC-quoted close.
        if st.ema_fast is None:
            st.ema_fast = float(close)
            st.ema_slow = float(close)
        else:
            st.ema_fast += self.ka_fast * (close - st.ema_fast)
            st.ema_slow += self.ka_slow * (close - st.ema_slow)
        above = st.ema_fast > st.ema_slow * (1.0 + BAND)
        st.above_run = st.above_run + 1 if above else 0
        st.closes.append(close)
        if len(st.closes) > ROC_N + 1:
            st.closes.pop(0)
        if not above:
            st.need_fresh = False

        held = book.pos.get(asset, 0) > 0

        # Whole-account drawdown guard: exit everything, wait for a reset.
        equity = book.holdings()
        if equity > self.peak_equity:
            self.peak_equity = equity
        if held and equity < self.peak_equity * (1.0 - DD_GUARD):
            st.need_fresh = True
            book.pending[asset] = ("sell", t, 0, book.pos[asset])
            return {"action": "sell", "pct": 100}

        if held:
            value = book.pos[asset] * close
            if value > st.peak_value:
                st.peak_value = value
            # Trailing stop, then trend exit.
            if value < st.peak_value * (1.0 - TRAIL):
                st.need_fresh = True
                book.pending[asset] = ("sell", t, 0, book.pos[asset])
                return {"action": "sell", "pct": 100}
            if st.ema_fast < st.ema_slow:
                st.need_fresh = True
                book.pending[asset] = ("sell", t, 0, book.pos[asset])
                return {"action": "sell", "pct": 100}
            return HOLD

        # Entry: confirmed uptrend plus momentum, inside the trading window.
        if (self.step >= WARMUP and self.step <= NO_ENTRY_AFTER
                and not st.need_fresh
                and st.above_run >= CONFIRM
                and close > st.ema_fast
                and len(st.closes) > ROC_N
                and close > st.closes[0] * (1.0 + ROC_MIN)):
            spend = (equity * BUY_PCT) // 100
            reserved = sum(o[2] for o in book.pending.values() if o[0] == "buy")
            if spend <= book.balance - reserved:
                book.pending[asset] = ("buy", t, spend, 0)
                return {"action": "buy", "pct": BUY_PCT}
        return HOLD


def main():
    bot = Bot()
    out = sys.stdout
    src = sys.stdin.buffer
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
