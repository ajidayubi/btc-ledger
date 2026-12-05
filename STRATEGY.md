# STRATEGY.md — BTC Ledger bot

## Goal

Start with 1 BTC of paper money, trade ETH, SOL and RAY against BTC on
15-minute candles, and finish the 72-hour window with the most BTC — while
keeping the worst drawdown shallow, because the score is
`final BTC × (1 − worst drawdown)`. A 5% drawdown costs 5% of the score,
so protecting the downside is worth as much as chasing the upside.

## What the bot does

It is a slow trend follower, one independent trend state per asset:

1. **Trend filter.** Per asset it tracks a fast EMA (12 candles, ~3 hours)
   and a slow EMA (32 candles, ~8 hours) of the BTC-quoted close, plus the
   close 12 candles ago.
2. **Entry.** It buys 33% of total holdings when all of these hold:
   - the fast EMA has sat above the slow EMA by at least 0.4% for 3 lines
     running (a confirmed trend, not one noisy candle);
   - the close is above the fast EMA;
   - the close is at least 1% above the close 12 candles ago (real
     momentum, not a flat EMA cross);
   - at least 48 steps have passed (the slow EMA needs time to settle);
   - it is not inside the last steps of the window.
3. **Exits.** It sells the whole position when any of these fires:
   - the fast EMA falls back below the slow EMA (trend over);
   - the position's value trails 5% off its peak since entry;
   - total holdings fall 4% below their peak (whole-account drawdown
     guard — exits every position).
4. **No chasing.** After any exit the bot waits until the trend signal
   resets (fast back below slow) before it may enter again, so it never
   re-buys the same move it just sold.
5. **Late-window rule.** No new positions after step 275: a late buy pays
   the 0.3% entry fee and the end-of-window sale fee with no time to earn
   them back.

## Why this shape

- The fee is 0.3% per trade and the minimum size is 20% of holdings, so
  every round trip must earn well over 0.6% to pay. The bot therefore
  trades rarely (5 trades on the practice window) and only into confirmed
  moves. The house momentum baseline trades 440 times on the same window
  and finishes at 0.62 — fees eat it alive.
- Buying a third of holdings per asset caps any single asset at a third of
  the account and leaves room to hold all three; selling is always 100%
  of the position, so exits are clean.
- The bot keeps its own exact ledger (BTC balance, positions, pending
  orders). A pending order fills exactly when the asset's next line
  arrives one step later, at that candle's open — the bot infers the fill
  from the lines themselves, so its position and balance estimates match
  the replay exactly and its sizing never over-commits. A pending order
  whose fill step has passed without a line is purged, so a dead order
  never reserves BTC in its books forever.

## Practice-window result (local replay, kit dataset 1–4 Dec 2026)

- Score **1.0407** (final BTC 1.0614, worst drawdown 1.9%, 5 trades).
- House baselines on the same window: hold 1.0000 (0 trades, ineligible
  for a prize), momentum 0.6209 (440 trades).
- Crash check: with the market mirrored (alts falling against BTC exactly
  as much as they rose), the bot scores 0.9591 — it loses some to
  counter-trend entries, but the exits and the drawdown guard keep it
  from riding the fall down.

## Determinism

No randomness, no clock, no network, standard library only. The same
candles always produce the same decisions, so the two grading runs agree.
