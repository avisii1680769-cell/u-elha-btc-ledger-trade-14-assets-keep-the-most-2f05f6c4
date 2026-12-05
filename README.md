# u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/avisii1680769-cell/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/avisii1680769-cell/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A deterministic Python bot for make.fun's paper BTC Ledger competition.
Trades ETH, SOL and RAY using integer EMA confirmation, conservative sizing,
trailing exits and an equity drawdown brake. Standard library only; no API
keys, dependencies, network calls or real-money orders.

## Run it

```sh
python3 -P -s main.py
```

Send one candle JSON per stdin line. The bot immediately flushes exactly one
hold/buy/sell JSON reply. Close stdin to exit. Production target: Python 3.13.
See [STRATEGY.md](STRATEGY.md) for parameters, arithmetic and risk limitations.

## Verify locally

Run from the repository root. Replace the kit path with its local location.
Keep test caches and all reports under `/tmp`:

```sh
export PYTHONPYCACHEPREFIX=/tmp/btc-ledger-pycache
python3 -m unittest -v > /tmp/btc-ledger-tests.log 2>&1
python3 -m tests.verify --kit /path/to/kit --out /tmp/btc-ledger-verification \
  > /tmp/btc-ledger-verification-report.json
node /path/to/kit/cli/makefun.mjs grade-local \
  --kit /path/to/kit --bot . --driver process --worktree \
  --save /tmp/btc-ledger-grade --json \
  > /tmp/btc-ledger-grade.json 2> /tmp/btc-ledger-grade.stderr
python3 -m tests.verify --kit /path/to/kit --out /tmp/btc-ledger-verification \
  --grade-report /tmp/btc-ledger-grade.json > /tmp/btc-ledger-checked.json
```

The independent replay checks practice results against the kit's
momentum-python baseline, deterministic stdout, and five synthetic scenarios.
Unit tests cover streaming, malformed input, fees, missing candles, pending
reservations, ledger synchronization, exits and the scheduled final horizon.
The last command asserts exact equality with official grade-local metrics.

Practice result: **1.014411891267 BTC**, **10,300 ppm** worst drawdown,
**1,003,963,399,369 pBTC** score, **13 fills**, **0 rejections**.
Momentum baseline: 0.787967223127 BTC, 212,032 ppm drawdown,
620,892,344,722 pBTC score, 440 fills. Terminal liquidation is not a fill.

## Ownership and publication

`.makefun/owner.json` names the verified public wallet. No secret is shipped.
The badges now use the real GitHub owner/repo
`avisii1680769-cell/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4`;
no further badge alignment is needed.
This build does not create a remote repository, push, or submit an entry.

MIT licensed; see [LICENSE](LICENSE).
