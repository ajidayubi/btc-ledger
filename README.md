# BTC Ledger — Trade 3 Assets, Keep the Most BTC

[![BTC Ledger](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/ajidayubi/btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/ajidayubi/btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Entry for the [BTC Ledger bounty on make.fun](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4): a trading bot that starts with 1 BTC of paper money, trades ETH, SOL and RAY against BTC on 15-minute candles, and is scored on the BTC it finishes with times (1 − worst drawdown).

## How it works

A slow trend follower, one trend state per asset: fast EMA (12 candles) vs slow EMA (32 candles) of the BTC-quoted close, with a 1% 12-candle momentum filter. It buys 33% of total holdings into confirmed uptrends and sells everything on trend reversal, a 5% trailing stop, or a 4% whole-account drawdown guard. It trades rarely (5 trades on the practice window) because the 0.3% fee punishes churn — the house momentum baseline makes 440 trades and finishes at 0.62.

See [STRATEGY.md](STRATEGY.md) for the full reasoning and the practice-window numbers (score 1.0407, final BTC 1.0614, worst drawdown 1.9%).

## Run it

```sh
python3 main.py < candles.jsonl
```

One JSON candle line in on stdin, exactly one JSON decision line out on stdout per line (`{"action":"hold"}` / `{"action":"buy","pct":N}` / `{"action":"sell","pct":N}`). Standard library only, no network, fully deterministic.

## License

MIT — see [LICENSE](LICENSE).
